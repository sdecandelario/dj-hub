"""Spotify playlists vs the library, and which waiting downloads fill the gaps."""
from sqlalchemy import delete, func, select

from ..core import matching
from ..integrations import spotify
from ..db import session_scope
from ..jobs import handler
from ..models import File, Match, Playlist, PlaylistTrack, Review, now


def add_playlist(session, value, project=""):
    """Read a playlist from Spotify, then save it. Nothing is saved if the read fails."""
    playlist_id = spotify.parse_playlist_id(value)
    data = spotify.fetch_playlist(playlist_id, spotify.spotify_token(interactive=False))
    row = _save_playlist(session, playlist_id, data)
    row.tracked = True
    if project:
        row.project = project
    session.flush()
    return row


def _save_playlist(session, playlist_id, data):
    """Store what Spotify returned, replacing the playlist's tracks. A new playlist goes last."""
    row = session.get(Playlist, playlist_id)
    if row is None:
        last = session.scalar(select(func.max(Playlist.position)))
        row = Playlist(id=playlist_id, position=0 if last is None else last + 1)
        session.add(row)
    row.name, row.owner, row.cover = data["name"], data["owner"], data["cover"]
    row.refreshed_at = now()
    session.execute(delete(PlaylistTrack).where(PlaylistTrack.playlist_id == playlist_id))
    for position, track in enumerate(data["tracks"]):
        session.add(PlaylistTrack(playlist_id=playlist_id, position=position, spotify_id=track["spotify_id"],
                                  title=track["title"], artists=track["artists"],
                                  duration_ms=track.get("duration_ms")))
    return row


@handler("spotify_refresh")
def run_refresh(ctx):
    """params: {"ids": [...]} (default: every tracked playlist). Then matches again."""
    with session_scope() as s:
        ids = ctx.params.get("ids") or [p.id for p in s.scalars(
            select(Playlist).where(Playlist.tracked.is_(True)).order_by(Playlist.position)).all()]
        names = {p.id: p.name for p in s.scalars(select(Playlist)).all() if p.name}
    if not ids:
        raise ValueError("No playlists configured. Add one in Settings.")
    token = spotify.spotify_token(interactive=False)
    failed = []
    for i, playlist_id in enumerate(ids, 1):
        ctx.check()
        ctx.progress(i - 1, len(ids), f"Reading {names.get(playlist_id, playlist_id)}")
        try:
            data = spotify.fetch_playlist(playlist_id, token)
        except (OSError, RuntimeError, KeyError, ValueError) as error:   # OSError covers URLError and timeouts
            ctx.log(f"{playlist_id}: failed ({error})")
            failed.append(playlist_id)
            continue
        with session_scope() as s:
            _save_playlist(s, playlist_id, data)
        ctx.log(f"{data['name']}: {len(data['tracks'])} tracks")
    ctx.progress(len(ids), len(ids), "Matching against the library")
    with session_scope() as s:
        counts = match_all(s)
    message = f"{counts['have']} in library, {counts['maybe']} to check, {counts['missing']} missing"
    if failed:
        message += f"; {len(failed)} playlist(s) failed"
    return {"message": message, **counts, "failed": failed}


@handler("match_playlists")
def run_match(ctx):
    with session_scope() as s:
        counts = match_all(s)
    return {"message": f"{counts['have']} in library, {counts['maybe']} to check, {counts['missing']} missing",
            **counts}


def library_entries(session):
    rows = session.scalars(select(File).where(File.area == "library", File.present.is_(True),
                                              File.kind != "rejected")).all()
    return [matching.local_entry(r.path, r.rel_path, artist=r.artist, title=r.title) for r in rows]


def _download_entries(session):
    review = session.scalar(select(Review).order_by(Review.id.desc()).limit(1))
    entries = []
    for song in (review.payload["songs"] if review else []):
        for version in song["versions"]:
            entry = matching.local_entry(version["path"], version["name"],
                                         artist=song["artist"], title=version.get("tag_title") or song["title"])
            entry["song_key"] = song["id"]
            entries.append(entry)
    return entries


def _unique_tracks(session):
    tracks = {}
    for t in session.scalars(select(PlaylistTrack)).all():
        tracks.setdefault(t.spotify_id, {"spotify_id": t.spotify_id, "title": t.title, "artists": t.artists})
    return tracks


def match_all(session):
    """Match every playlist track against the library, then the gaps against the downloads."""
    library = library_entries(session)
    index = matching.build_index(library)
    tracks = _unique_tracks(session)
    old = {m.spotify_id: m for m in session.scalars(select(Match)).all()}
    counts = {"have": 0, "maybe": 0, "missing": 0}
    for spotify_id, track in tracks.items():
        result = matching.match_track(track, index)
        row = old.pop(spotify_id, None) or Match(spotify_id=spotify_id)
        session.add(row)
        match = result["match"] or {}
        row.status, row.path, row.relative_path = result["status"], match.get("path"), match.get("relative_path")
        row.matched_title, row.matched_artist, row.note = match.get("title", ""), match.get("artist", ""), \
            match.get("note", "")
        if row.status != "maybe":
            row.verdict = ""
        elif row.verdict:   # the user already judged this one
            row.status = "have" if row.verdict == "same" else "missing"
        counts[row.status] += 1
    for row in old.values():
        session.delete(row)
    session.flush()
    link_downloads(session, tracks)
    return counts


def set_verdict(session, spotify_id, verdict):
    """The user's call on a track that is only a likely match: same song, different song, or '' to undo."""
    row = session.get(Match, spotify_id)
    if row is None or not (row.verdict or row.status == "maybe"):
        raise ValueError("Only tracks marked Check can be judged")
    row.verdict = verdict
    row.status = {"same": "have", "different": "missing", "": "maybe"}[verdict]
    session.flush()
    link_downloads(session)


def link_downloads(session, tracks=None):
    """For tracks not in the library, find a waiting download of the same song."""
    tracks = tracks or _unique_tracks(session)
    entries = _download_entries(session)
    index = matching.build_index(entries)
    for row in session.scalars(select(Match)).all():
        row.download_song_key, row.download_status = None, ""
        if row.status == "have" or not entries or row.spotify_id not in tracks:
            continue
        result = matching.match_track(tracks[row.spotify_id], index)
        if result["status"] != "missing":
            entry = next(e for e in entries if e["path"] == result["match"]["path"])
            row.download_song_key, row.download_status = entry["song_key"], result["status"]
    session.flush()


def wanted_by_song(session):
    """song_key -> [{"spotify_id", "title", "artists", "playlists", "status"}] for the review page."""
    names = {p.id: p.name for p in session.scalars(select(Playlist)).all()}
    in_playlists = {}
    meta = {}
    for t in session.scalars(select(PlaylistTrack)).all():
        in_playlists.setdefault(t.spotify_id, set()).add(names.get(t.playlist_id, t.playlist_id))
        meta.setdefault(t.spotify_id, t)
    out = {}
    for m in session.scalars(select(Match).where(Match.download_song_key.is_not(None))).all():
        t = meta.get(m.spotify_id)
        if t is None:
            continue
        out.setdefault(m.download_song_key, []).append({
            "spotify_id": m.spotify_id, "title": t.title, "artists": t.artists,
            "playlists": sorted(in_playlists.get(m.spotify_id, ())), "status": m.download_status})
    return out


def overview(session):
    """Playlists with counts per status, for tabs and summary cards."""
    playlists = session.scalars(select(Playlist).order_by(Playlist.position)).all()
    matches = {m.spotify_id: m for m in session.scalars(select(Match)).all()}
    out = []
    for p in playlists:
        tracks = session.scalars(select(PlaylistTrack).where(PlaylistTrack.playlist_id == p.id)).all()
        counts = {"have": 0, "maybe": 0, "missing": 0, "waiting": 0, "total": len(tracks)}
        for t in tracks:
            m = matches.get(t.spotify_id)
            status = m.status if m else "missing"
            counts[status] += 1
            if status != "have" and m and m.download_song_key:
                counts["waiting"] += 1
        out.append({"id": p.id, "name": p.name, "owner": p.owner, "cover": p.cover, "project": p.project, "tracked": p.tracked,
                    "refreshed_at": p.refreshed_at, "counts": counts})
    return out


def tracks(session, playlist_id=None):
    """Tracks of one playlist, or of all playlists with duplicates merged."""
    playlists = {p.id: p for p in session.scalars(select(Playlist)).all()}
    query = select(PlaylistTrack).order_by(PlaylistTrack.playlist_id, PlaylistTrack.position)
    rows = session.scalars(query).all()
    matches = {m.spotify_id: m for m in session.scalars(select(Match)).all()}
    in_lists = {}
    for t in rows:
        in_lists.setdefault(t.spotify_id, []).append(t.playlist_id)
    out, seen = [], set()
    if playlist_id:
        rows = [t for t in rows if t.playlist_id == playlist_id]
    for t in rows:
        if t.spotify_id in seen:
            continue
        seen.add(t.spotify_id)
        m = matches.get(t.spotify_id)
        lists = sorted(set(in_lists[t.spotify_id]), key=lambda i: playlists[i].position if i in playlists else 0)
        out.append({
            "spotify_id": t.spotify_id, "title": t.title, "artists": t.artists, "duration_ms": t.duration_ms,
            "position": t.position, "status": m.status if m else "missing", "verdict": m.verdict if m else "",
            "match": None if not m or not m.path else {
                "path": m.path, "relative_path": m.relative_path, "title": m.matched_title,
                "artist": m.matched_artist, "note": m.note},
            "download": None if not m or not m.download_song_key else {
                "song_key": m.download_song_key, "status": m.download_status},
            "playlists": [playlists[i].name if i in playlists else i for i in lists],
            "projects": sorted({playlists[i].project for i in lists if i in playlists and playlists[i].project}),
        })
    return out


def playlists_for_path(session, path):
    """Playlists whose tracks matched this library file."""
    names = {p.id: p.name for p in session.scalars(select(Playlist)).all()}
    out = []
    for m in session.scalars(select(Match).where(Match.path == path)).all():
        for t in session.scalars(select(PlaylistTrack).where(PlaylistTrack.spotify_id == m.spotify_id)).all():
            out.append({"playlist": names.get(t.playlist_id, t.playlist_id), "title": t.title,
                        "artists": t.artists, "status": m.status})
    return out
