from collections import Counter

from app.core import genres as g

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
    playlists = {"Perry Boys": Counter({"Rumba & Spanish Party": 5})}
    hit = g.suggest("New Artist", INDEX, GENRES, candidate="Post-Punk", playlists=playlists)
    assert hit["reason"] == "Found by Discover for Post-Punk"


def test_playlist_majority_and_unknown_folders_are_ignored():
    playlists = {"Perry Boys": Counter({"Rumba & Spanish Party": 5, "Gone Folder": 20})}
    assert g.suggest("New Artist", INDEX, GENRES, playlists=playlists)["folder"] == "Rumba & Spanish Party"
    mixed = {"Perry Boys": Counter({"Rumba & Spanish Party": 5, "Post-Punk": 5})}
    assert g.suggest("New Artist", INDEX, GENRES, playlists=mixed) is None
    assert g.suggest("New Artist", INDEX, GENRES, candidate="Gone Folder") is None


def test_similar_artists_need_two_owned_in_the_folder():
    hit = g.suggest("Las Grecas", INDEX, GENRES, similar=[("Peret", 0.9), ("Los Chichos", 0.8), ("Nobody", 1.0)])
    assert hit == {"folder": "Rumba & Spanish Party", "reason": "Similar artists in Rumba & Spanish Party: Peret, Los Chichos"}
    assert g.suggest("Las Grecas", INDEX, GENRES, similar=[("Peret", 0.9)]) is None


def test_nothing_known_gives_no_suggestion():
    assert g.suggest("Nobody", INDEX, GENRES) is None
