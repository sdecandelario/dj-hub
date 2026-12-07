"""Genre folder suggestions for the songs in 00 Inbox (read-only: never touches files)."""
from collections import Counter, defaultdict

from sqlalchemy import select

from ..config import get_config
from ..core import genres
from ..core.discovery import split_artists
from ..core.library import GENRES, INBOX
from ..integrations import deezer
from ..jobs import handler
from ..db import session_scope
from ..models import Candidate, File, Match, Playlist, PlaylistTrack
from . import discovery


def genre_folders():
    """The folders under Genres/ on disk, empty ones included."""
    folder = get_config().root / GENRES
    return sorted(p.name for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")) \
        if folder.is_dir() else []


def _similar(client, artist):
    """Deezer's similar artists, or None when Deezer was never asked (stored-only client). A collaboration
    Deezer does not know falls back to its first, usually main, artist."""
    names = [artist] + split_artists(artist)[:1]
    for name in dict.fromkeys(names):
        try:
            rows = client.similar_artists(name)
        except LookupError:
            return None
        if rows:
            return rows
    return []


def _playlist_folders(session):
    """{spotify_id: {playlist name: Counter(genre folder: songs)}} for the playlists each track is in."""
    names = {p.id: p.name for p in session.scalars(select(Playlist)).all()}
    folder_of = {m.spotify_id: m.relative_path.split("/")[1] for m in session.scalars(select(Match)).all()
                 if (m.relative_path or "").startswith(GENRES + "/") and m.relative_path.count("/") >= 2}
    by_playlist = defaultdict(Counter)
    tracks = session.scalars(select(PlaylistTrack)).all()
    for t in tracks:
        if t.spotify_id in folder_of:
            by_playlist[t.playlist_id][folder_of[t.spotify_id]] += 1
    out = defaultdict(dict)
    for t in tracks:
        out[t.spotify_id][names.get(t.playlist_id, t.playlist_id)] = by_playlist[t.playlist_id]
    return out


def _found_genre(candidate):
    """The genre folder Discover scored a candidate highest for, or None when only sessions found it."""
    scores = {folder.removeprefix(f"{GENRES}/"): found["score"]
              for folder, found in candidate.found_in.items() if folder.startswith(f"{GENRES}/")}
    return max(scores, key=scores.get) if scores else None


def suggestions(session, rows):
    """{path: {"suggested_genre": {"folder", "reason"} | None, "ask_deezer": bool}} for Inbox File rows.
    Deezer answers are only read from the store; `ask_deezer` marks a song with no suggestion whose artist
    Deezer was never asked about."""
    folders = set(genre_folders())
    index = genres.artist_index((r.artist, r.folder) for r in session.scalars(select(File).where(
        File.area == "library", File.kind == "genre", File.present.is_(True))).all())
    found_for = {c.key: _found_genre(c) for c in session.scalars(select(Candidate)).all()}
    wanted = defaultdict(list)
    for m in session.scalars(select(Match).where(Match.path.in_([r.path for r in rows]))).all():
        wanted[m.path].append(m.spotify_id)
    in_playlists = _playlist_folders(session) if wanted else {}
    stored = deezer.Deezer(fetch=discovery.stored_fetch(session))
    out = {}
    for r in rows:
        playlists = {}
        for spotify_id in wanted.get(r.path, []):
            playlists.update(in_playlists.get(spotify_id, {}))
        similar = _similar(stored, r.artist) if r.artist else []
        hit = genres.suggest(r.artist, index, folders, candidate=found_for.get(discovery.key_for(r.artist, r.title)),
                             playlists=playlists, similar=similar)
        out[r.path] = {"suggested_genre": hit, "ask_deezer": hit is None and similar is None}
    return out


def inbox_rows(session):
    return session.scalars(select(File).where(File.area == "library", File.kind == "inbox",
                                              File.present.is_(True))).all()


@handler("suggest_genres")
def run_suggest(ctx):
    """Ask Deezer for the similar artists of the Inbox artists with no suggestion yet (no files change)."""
    with session_scope() as s:
        rows = inbox_rows(s)
        found = suggestions(s, rows)
        artists = sorted({r.artist for r in rows if found[r.path]["ask_deezer"]})
    try:
        client = deezer.Deezer(fetch=discovery.cached_fetch())
        for i, artist in enumerate(artists):
            ctx.check()
            ctx.progress(i, len(artists), artist)
            _similar(client, artist)
    except deezer.DeezerError as exc:
        raise ValueError(str(exc))
    with session_scope() as s:
        rows = inbox_rows(s)
        found = suggestions(s, rows)
        suggested = sum(1 for r in rows if found[r.path]["suggested_genre"])
    return {"message": f"Asked Deezer about {len(artists)} artist(s); {suggested} of {len(rows)} "
                       f"{INBOX} song(s) have a suggestion", "artists": len(artists), "suggested": suggested}
