"""Discovery use case: new songs for one genre or session folder (read-only, never touches files)."""
import datetime as dt
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from ..core import discovery, matching
from ..core.library import GENRES, SESSIONS
from ..integrations import deezer
from ..db import session_scope
from ..jobs import handler
from ..models import Candidate, File, DeezerCache, Playlist, PlaylistTrack, now
from .playlists import library_entries


class UnknownFolder(ValueError):
    pass


# A session has about one song per artist, so it needs more seed artists than a genre folder to be
# represented: with few, the ties are cut alphabetically.
KINDS = {"genre": (GENRES, 15), "session": (SESSIONS, 40)}   # kind: (top folder, seed artists)


def _library_files(*where):
    return select(File).where(File.area == "library", File.present.is_(True), *where)


def folder_names(session):
    """Every folder discovery can start from, as 'Genres/<name>' or 'Sessions/<name>'."""
    rows = session.execute(_library_files(File.kind.in_(KINDS))
                           .with_only_columns(File.kind, File.folder).distinct()).all()
    return sorted(f"{KINDS[kind][0]}/{name}" for kind, name in rows)


def seeds_for(session, folder):
    """({artist: track count}, seed artists to use) for the songs in a genre or session folder."""
    top, _, name = folder.partition("/")
    kind = next((k for k, (t, _) in KINDS.items() if t == top), None)
    artists = session.scalars(_library_files(File.kind == kind, File.folder == name)
                              .with_only_columns(File.artist)).all()
    weights = discovery.seed_weights(artists)
    if not weights:
        names = ", ".join(folder_names(session)) or f"none found under {GENRES}/ or {SESSIONS}/"
        raise UnknownFolder(f"No songs in folder '{folder}'. Folders: {names}")
    return weights, KINDS[kind][1]


COLLAB_SHARE = 0.25
DEEZER_PARALLEL = 5   # a handful of requests at a time: much faster than one by one, and within Deezer's quota


def _map(fn, items):
    """fn over items, a few at a time, results in the same order. The first error is raised."""
    items = list(items)
    if len(items) < 2:
        return [fn(i) for i in items]
    with ThreadPoolExecutor(max_workers=DEEZER_PARALLEL) as pool:
        return list(pool.map(fn, items))


def _similar_for(client, seeds):
    """Similar artists per seed. A collaboration tag Deezer does not know ('A & B') is split:
    the first artist, usually the main one, gets the full weight and each other artist a
    quarter of it (COLLAB_SHARE), so a remixer or guest does not take over the folder."""
    similar, used = {}, {}
    first = dict(zip(seeds, _map(client.similar_artists, seeds)))
    for seed, weight in seeds.items():
        rows = first[seed]
        parts = discovery.split_artists(seed)
        if rows or len(parts) < 2:
            similar[seed], used[seed] = rows, used.get(seed, 0) + weight
            continue
        for i, part in enumerate(parts):
            if part not in similar:
                similar[part] = client.similar_artists(part)
            used[part] = used.get(part, 0) + (weight if i == 0 else weight * COLLAB_SHARE)
    return similar, used


CACHE_DAYS = 1


def stored_fetch(session):
    """A Deezer `fetch(request)` that only reads answers already stored, of any age (never the network).
    Raises LookupError for a request never answered."""
    def fetch(request):
        row = session.get(DeezerCache, request)
        if row is None:
            raise LookupError(request)
        return row.payload
    return fetch


def cached_fetch(fetch=None, days=CACHE_DAYS):
    """Wrap a Deezer `fetch(request)` so an answer is reused for `days`. A failed request raises, so only
    good answers are kept."""
    fetch = fetch or deezer.http_fetch

    def cached(request):
        fresh_after = now() - dt.timedelta(days=days)
        with session_scope() as s:
            row = s.get(DeezerCache, request)
            if row is not None and row.fetched_at >= fresh_after:
                return row.payload
        data = fetch(request)
        with session_scope() as s:
            row = s.get(DeezerCache, request)
            if row is None:
                s.add(DeezerCache(key=request, payload=data, fetched_at=now()))
            else:
                row.payload, row.fetched_at = data, now()
        return data
    return cached


def discover(session, folder, client=None, artist_limit=20, tracks_per_artist=2):
    """Ranked candidates for a genre or session folder.

    Uses the heaviest artists of the folder as seeds (how many depends on its kind), scores their similar
    artists, and returns the top tracks of the best `artist_limit` artists that are not
    owned anywhere in the library.
    """
    client = client or deezer.Deezer(fetch=cached_fetch())
    seeds, seed_limit = seeds_for(session, folder)
    top_seeds = dict(sorted(seeds.items(), key=lambda kv: (-kv[1], kv[0]))[:seed_limit])
    similar, top_seeds = _similar_for(client, top_seeds)
    artists = discovery.score_artists(top_seeds, similar)[:artist_limit]
    names = [a["artist"] for a in artists]
    tracks = dict(zip(names, _map(lambda name: client.top_tracks(name, limit=tracks_per_artist), names)))
    candidates = discovery.candidate_tracks(artists, tracks, library_entries(session),
                                            dismissed=dismissed_keys(session))
    return {"folder": folder, "seeds": top_seeds, "candidates": candidates}


STATUSES = ("new", "wanted", "dismissed")


def key_for(artist, title):
    return f"{matching.normalize(artist)}|{matching.normalize(title)}"


def dismissed_keys(session):
    """{(artist, title)} normalized, for every dismissed candidate."""
    rows = session.scalars(select(Candidate).where(Candidate.status == "dismissed")).all()
    return {(matching.normalize(c.artist), matching.normalize(c.title)) for c in rows}


def save(session, result):
    """Store a discover() result. New songs start as 'new'; songs already stored keep their
    status (wanted stays wanted). Each folder that finds a song keeps its own score and reasons.
    Returns the rows."""
    rows = []
    for c in result["candidates"]:
        key = key_for(c["artist"], c["title"])
        row = session.scalar(select(Candidate).where(Candidate.key == key))
        if row is None:
            row = Candidate(key=key, found_in={}, artist=c["artist"], title=c["title"])
            session.add(row)
        row.found_in = {**row.found_in, result["folder"]: {"score": c["score"], "because": c["because"]}}
        row.you_own, row.check = c["you_own"], c["check"]
        rows.append(row)
    session.flush()
    return rows


def complete_wanted(session):
    """Wanted songs that are now in a genre folder become 'in_library' (set by scans, never by hand).
    Returns how many changed."""
    wanted = session.scalars(select(Candidate).where(Candidate.status == "wanted")).all()
    if not wanted:
        return 0
    rows = session.scalars(select(File).where(File.area == "library", File.kind == "genre",
                                              File.present.is_(True))).all()
    index = matching.build_index([matching.local_entry(r.path, r.rel_path, artist=r.artist, title=r.title)
                                  for r in rows])
    done = [c for c in wanted
            if matching.match_track({"title": c.title, "artists": [c.artist]}, index)["status"] == "have"]
    for c in done:
        c.status = "in_library"
    return len(done)


def set_status(session, ids, status):
    """Mark candidates wanted, dismissed or back to new. Returns the rows changed."""
    if status not in STATUSES:
        raise ValueError(f"Status must be one of: {', '.join(STATUSES)}")
    rows = session.scalars(select(Candidate).where(Candidate.id.in_(ids))).all()
    missing = set(ids) - {r.id for r in rows}
    if missing:
        raise KeyError(f"Candidate(s) not found: {', '.join(map(str, sorted(missing)))}")
    for row in rows:
        row.status = status
    return rows


class _PlaylistIndex:
    """Playlist tracks by title, to tell which playlists already contain a song (no double buying)."""
    def __init__(self, session):
        names = {p.id: p for p in session.scalars(select(Playlist)).all()}
        self.by_core = {}
        for t in session.scalars(select(PlaylistTrack)).all():
            core, _ = matching.split_title(t.title)
            playlist = names.get(t.playlist_id)
            self.by_core.setdefault(core, []).append((
                matching.artist_tokens(", ".join(t.artists)),
                {"playlist": playlist.name if playlist else t.playlist_id,
                 "project": playlist.project if playlist else ""}))

    def lookup(self, artist, title):
        core, _ = matching.split_title(title)
        wanted = matching.artist_tokens(artist)
        found = []
        for tokens, info in self.by_core.get(core, []):
            if wanted & tokens and info not in found:
                found.append(info)
        return found


def list_candidates(session, status=None, folder=None):
    """Stored candidates, best first, each with the playlists that already have the song. `score` and
    `because` are those of `folder`, or without one those of the folder that scores it highest."""
    query = select(Candidate)
    if status:
        query = query.where(Candidate.status == status)
    index = _PlaylistIndex(session)
    out = []
    for c in session.scalars(query.order_by(Candidate.id)).all():
        if folder and folder not in c.found_in:
            continue
        found = c.found_in[folder] if folder else max(c.found_in.values(), key=lambda f: f["score"])
        out.append({
            "id": c.id, "artist": c.artist, "title": c.title, "status": c.status, "found_in": c.found_in,
            "score": found["score"], "because": found["because"], "you_own": c.you_own, "check": c.check,
            "in_playlists": index.lookup(c.artist, c.title),
        })
    return sorted(out, key=lambda r: -r["score"])


@handler("discover")
def run_discover(ctx):
    """params: {"folder": "Genres/<name>" or "Sessions/<name>"}. Asks Deezer, stores the candidates
    (no files change)."""
    folder = ctx.params.get("folder")
    if not folder:
        raise ValueError("Pick a genre or session folder")
    ctx.progress(message=f"Reading the artists in {folder} and asking Deezer (under a minute)")
    try:
        with session_scope() as s:
            result = discover(s, folder)
            ctx.check()
            rows = save(s, result)
            new = sum(1 for r in rows if r.status == "new")
    except (UnknownFolder, deezer.DeezerError) as exc:
        raise ValueError(str(exc))
    return {"message": f"{len(rows)} candidate(s) for {folder}, {new} still new", "folder": folder,
            "candidates": len(rows), "new": new}
