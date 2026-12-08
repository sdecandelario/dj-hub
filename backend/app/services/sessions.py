"""Session folders: totals, songs, what could be added and how each one changed. Read-only: a session is
changed through the batches in `services/library.py`."""
from pathlib import Path

from sqlalchemy import select

from ..config import get_config
from ..core import library as lib
from ..models import Batch, File, FileOp
from . import settings

TARGETS = "session_targets"   # {session name: target length in minutes}


def names():
    """The session folders on disk, empty ones included."""
    folder = get_config().root / lib.SESSIONS
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if p.is_dir() and not p.name.startswith("."))


def song_key(row):
    """The same for every copy of a song: artist and title, or the audio when there is no title."""
    if row.title:
        return "name:" + "|".join(lib.match_key(row.artist, row.title))
    return f"audio:{row.quick_fp or row.path}"


def _files(session, *where):
    rows = session.scalars(select(File).where(File.area == "library", File.present.is_(True), *where)
                           .order_by(File.rel_path)).all()
    # A file removed outside the app must not count until the next scan.
    return [r for r in rows if Path(r.path).is_file()]


def _tracks(session, rows):
    """Rows as session songs, each with the genre folder of its song (same audio, else same artist and title)."""
    by_audio, by_song = {}, {}
    for g in _files(session, File.kind == "genre"):
        if g.quick_fp:
            by_audio.setdefault(g.quick_fp, g.folder)
        by_song.setdefault(song_key(g), g.folder)
    return [{"id": r.id, "rel_path": r.rel_path, "name": Path(r.path).name, "artist": r.artist, "title": r.title,
             "duration_seconds": r.duration_seconds, "song": song_key(r),
             "genre": by_audio.get(r.quick_fp) or by_song.get(song_key(r), "")} for r in rows]


def _in_session(session, name):
    return _files(session, File.kind == "session", File.folder == name)


def _seconds(rows):
    return sum(r.duration_seconds or 0 for r in rows)


def overview(session):
    targets = settings.get(session, TARGETS, {})
    out = []
    for name in names():
        rows = _in_session(session, name)
        out.append({"name": name, "songs": len(rows), "seconds": _seconds(rows), "target_minutes": targets.get(name)})
    return out


def detail(session, name):
    """A session that has no folder yet (a new one, or one emptied) has no songs but may have a history."""
    rows = _in_session(session, name)
    return {"name": name, "target_minutes": settings.get(session, TARGETS, {}).get(name),
            "tracks": _tracks(session, rows), "history": history(session, name, _seconds(rows))}


def set_target(session, name, minutes):
    targets = {k: v for k, v in settings.get(session, TARGETS, {}).items() if k != name}
    if minutes:
        targets[name] = minutes
    settings.put(session, TARGETS, targets)


def candidates(session, name, source="", q=""):
    """Songs that could go into the session, from `source` ('Genres/<g>', 'Sessions/<s>' or every genre)."""
    top, _, folder = source.partition("/")
    where = [File.kind == ("session" if top == lib.SESSIONS else "genre")]
    if folder:
        where.append(File.folder == folder)
    rows = _files(session, *where)
    words = lib.normalize(q).split()
    if words:
        rows = [r for r in rows if all(w in lib.normalize(f"{r.artist} {r.title} {r.rel_path}") for w in words)]
    there = _in_session(session, name)
    songs, audio = {song_key(r) for r in there}, {r.quick_fp for r in there if r.quick_fp}
    return [t | {"in_session": t["song"] in songs or r.quick_fp in audio}
            for r, t in zip(rows, _tracks(session, rows))]


def history(session, name, total_seconds):
    """Applied batches that put songs into the folder or took them out, newest first. Past totals are worked
    back from today's, so changes made outside the app are not listed."""
    folder = get_config().root / lib.SESSIONS / name
    inside = lambda path: Path(path).is_relative_to(folder)
    found = session.execute(
        select(Batch, FileOp).join(FileOp, FileOp.batch_id == Batch.id)
        .where(Batch.status.in_(["applied", "partial", "undone"]), FileOp.action.in_(["copy", "move"]))
        .order_by(Batch.applied_at.desc(), Batch.id.desc(), FileOp.seq)).all()
    changes = [(batch, op) for batch, op in found if inside(op.source) != inside(op.dest)]
    paths = {p for _, op in changes for p in (op.source, op.dest)}
    # A removed file's row follows it to the Trash (and back on undo), so either end of a step may know it.
    lengths = dict(session.execute(select(File.path, File.duration_seconds).where(File.path.in_(paths))).all())
    entries = {}
    for batch, op in changes:
        entry = entries.setdefault(batch.id, {"batch_id": batch.id, "at": batch.applied_at, "added": [],
                                              "removed": [], "seconds_delta": 0})
        added = inside(op.dest)
        entry["added" if added else "removed"].append(Path(op.dest if added else op.source).stem)
        seconds = lengths.get(op.dest) or lengths.get(op.source) or 0
        entry["seconds_delta"] += seconds if added else -seconds
    for entry in entries.values():
        entry["total_seconds"] = max(total_seconds, 0)
        total_seconds -= entry["seconds_delta"]
    return list(entries.values())
