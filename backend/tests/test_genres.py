from collections import Counter

from app.core import genres as g
from app.db import session_scope
from app.integrations import deezer
from app.jobs import runner
from app.models import Candidate
from app.services import library
from app.services.genres import _found_genre

from .conftest import fake_audio

GENRES = {"Post-Punk", "Dark Electro", "Synth-Pop & New Wave", "Rumba & Spanish Party"}
INDEX = g.artist_index([
    ("Boy Harsher", "Post-Punk"), ("Boy Harsher", "Post-Punk"), ("Boy Harsher", "Dark Electro"),
    ("D.A.F.", "Dark Electro"), ("Depeche Mode", "Synth-Pop & New Wave"), ("Depeche Mode", "Post-Punk"),
    ("Peret", "Rumba & Spanish Party"), ("Los Chichos", "Rumba & Spanish Party"),
])


def test_artist_majority_folder_wins_with_reason():
    hit = g.suggest("Boy Harsher", INDEX, GENRES)
    assert hit == {"folder": "Post-Punk", "reason": "2 songs by Boy Harsher in Post-Punk"}


def test_split_artist_is_not_confident():
    assert g.suggest("Depeche Mode", INDEX, GENRES) is None


def test_acronym_and_collaboration_find_the_artist():
    assert g.suggest("DAF", INDEX, GENRES)["folder"] == "Dark Electro"
    assert g.suggest("Peret & Unknown Guest", INDEX, GENRES)["folder"] == "Rumba & Spanish Party"


def test_artist_beats_discover_and_discover_beats_playlists():
    assert g.suggest("Boy Harsher", INDEX, GENRES, candidate="Dark Electro")["folder"] == "Post-Punk"
    playlists = {"Party": Counter({"Rumba & Spanish Party": 5})}
    hit = g.suggest("New Artist", INDEX, GENRES, candidate="Post-Punk", playlists=playlists)
    assert hit["reason"] == "Found by Discover for Post-Punk"


def test_playlist_majority_and_unknown_folders_are_ignored():
    playlists = {"Party": Counter({"Rumba & Spanish Party": 5, "Gone Folder": 20})}
    assert g.suggest("New Artist", INDEX, GENRES, playlists=playlists)["folder"] == "Rumba & Spanish Party"
    mixed = {"Party": Counter({"Rumba & Spanish Party": 5, "Post-Punk": 5})}
    assert g.suggest("New Artist", INDEX, GENRES, playlists=mixed) is None
    assert g.suggest("New Artist", INDEX, GENRES, candidate="Gone Folder") is None


def test_similar_artists_need_two_owned_in_the_folder():
    hit = g.suggest("Las Grecas", INDEX, GENRES, similar=[("Peret", 0.9), ("Los Chichos", 0.8), ("Nobody", 1.0)])
    assert hit == {"folder": "Rumba & Spanish Party", "reason": "Similar artists in Rumba & Spanish Party: Peret, Los Chichos"}
    assert g.suggest("Las Grecas", INDEX, GENRES, similar=[("Peret", 0.9)]) is None


def test_nothing_known_gives_no_suggestion():
    assert g.suggest("Nobody", INDEX, GENRES) is None


def _library(env):
    for i, title in enumerate(("Kebab", "Verschwende")):
        fake_audio(env.root / "Genres" / "EBM & Industrial" / f"DAF - {title}.mp3", content=bytes([i]))
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "Nitzer Ebb - Join In The Chant.mp3", content=b"j")
    fake_audio(env.root / "Genres" / "Synth-Pop & New Wave" / "Yazoo - Situation.mp3", content=b"y")
    fake_audio(env.root / "00 Inbox" / "DAF - Brothers.mp3", content=b"b")
    fake_audio(env.root / "00 Inbox" / "Newcomer - Song.mp3", content=b"n")
    with session_scope() as s:
        library.sync_library(s)


def similar_fetch(request):
    if request.startswith("search/artist"):
        return {"data": [{"id": 1, "name": "Newcomer"}]}
    return {"data": [{"id": i, "name": name} for i, name in enumerate(("DAF", "Nitzer Ebb", "Yazoo"), 2)]}


def test_inbox_listing_suggests_from_the_artist_and_asks_deezer_only_on_request(env, client, monkeypatch):
    _library(env)
    rows = {r["name"]: r for r in client.get("/api/library/files", params={"kind": "inbox"}).json()}
    assert rows["DAF - Brothers.mp3"]["suggested_genre"]["folder"] == "EBM & Industrial"
    assert rows["DAF - Brothers.mp3"]["ask_deezer"] is False
    assert rows["Newcomer - Song.mp3"]["suggested_genre"] is None and rows["Newcomer - Song.mp3"]["ask_deezer"]

    asked = []
    monkeypatch.setattr(deezer, "http_fetch", lambda r: asked.append(r.split("?")[0]) or similar_fetch(r))
    runner.run_sync("suggest_genres", {}, echo=None)
    assert asked == ["search/artist", "artist/1/related"]
    rows = {r["name"]: r for r in client.get("/api/library/files", params={"kind": "inbox"}).json()}
    hit = rows["Newcomer - Song.mp3"]["suggested_genre"]
    assert hit["folder"] == "EBM & Industrial" and hit["reason"].startswith("Similar artists in EBM & Industrial")
    assert rows["Newcomer - Song.mp3"]["ask_deezer"] is False


def test_discover_genre_ignores_sessions():
    only_session = Candidate(found_in={"Sessions/Party": {"score": 9.0}})
    both = Candidate(found_in={"Sessions/Party": {"score": 9.0}, "Genres/Post-Punk": {"score": 1.0},
                               "Genres/Dark Electro": {"score": 2.0}})
    assert _found_genre(only_session) is None
    assert _found_genre(both) == "Dark Electro"
