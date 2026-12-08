"""The Sessions page: totals, genres, candidates, targets and history."""
from app.db import session_scope
from app.services import library

from .conftest import real_audio

KEBAB = "Genres/EBM & Industrial/DAF - Kebab.mp3"


def apply(kind, payload):
    with session_scope() as s:
        batch = library.preview(s, kind, payload).id
    library.apply(session_scope, batch)
    return batch


def test_session_totals_genre_candidates_and_history(env, client):
    real_audio(env.root / KEBAB, seconds=3, artist="DAF", title="Kebab")
    with session_scope() as s:
        library.sync_library(s)
    assert client.get("/api/sessions").json() == [{"name": "Party", "songs": 0, "seconds": 0, "target_minutes": None}]
    assert not client.get("/api/sessions/Party/candidates").json()[0]["in_session"]

    added = apply("apply", {"items": [{"source": KEBAB, "to": "Sessions/Party", "action": "copy"}]})
    detail = client.get("/api/sessions/Party").json()
    assert [t["genre"] for t in detail["tracks"]] == ["EBM & Industrial"]
    seconds = detail["tracks"][0]["duration_seconds"]
    assert seconds > 2 and client.get("/api/sessions").json()[0]["seconds"] == seconds
    assert client.get("/api/sessions/Party/candidates", params={"q": "kebab"}).json()[0]["in_session"]

    apply("apply", {"items": [{"source": "Sessions/Party/DAF - Kebab.mp3", "action": "remove"}]})
    history = client.get("/api/sessions/Party").json()["history"]
    assert [(h["added"], h["removed"], h["total_seconds"]) for h in history] == [
        ([], ["DAF - Kebab"], 0), (["DAF - Kebab"], [], seconds)]
    assert [h["seconds_delta"] for h in history] == [-seconds, seconds] and history[1]["batch_id"] == added

    client.put("/api/sessions/Party/target", json={"minutes": 90})
    assert client.get("/api/sessions/Party").json()["target_minutes"] == 90
    client.put("/api/sessions/Party/target", json={"minutes": None})
    assert client.get("/api/sessions/Party").json()["target_minutes"] is None
