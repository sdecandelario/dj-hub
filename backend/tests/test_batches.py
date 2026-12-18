"""File changes: the library rules, dry runs, apply, undo, and refusing stale previews."""
from pathlib import Path

import pytest

from app.db import session_scope
from app.models import Batch, FileOp, Measurement
from app.services import library

from .conftest import fake_audio


def preview(kind, payload):
    with session_scope() as s:
        return library.preview(s, kind, payload).id


def plan(kind, payload):
    with session_scope() as s:
        return library.make_plan(s, kind, payload)


def test_move_from_inbox_to_genre_then_undo(env):
    song = fake_audio(env.root / "00 Inbox" / "Soft Cell - Tainted Love.mp3")
    batch = preview("apply", {"items": [{"source": "00 Inbox/Soft Cell - Tainted Love.mp3",
                                         "to": "Genres/Synth-Pop & New Wave", "action": "move"}]})
    assert song.exists()  # a preview changes nothing
    result = library.apply(session_scope, batch)
    target = env.root / "Genres" / "Synth-Pop & New Wave" / song.name
    assert result["status"] == "applied" and target.exists() and not song.exists()

    undo = preview("undo", {"batch_id": batch})
    library.apply(session_scope, undo)
    assert song.exists() and not target.exists()
    with session_scope() as s:
        assert s.get(Batch, batch).status == "undone"


def test_a_song_keeps_one_genre(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Der Mussolini.mp3")
    p = plan("apply", {"items": [{"source": "Genres/EBM & Industrial/DAF - Der Mussolini.mp3",
                                  "to": "Genres/Synth-Pop & New Wave", "action": "copy"}]})
    assert not p.runnable() and "one genre" in p.problems[0]
    p = plan("apply", {"items": [{"source": "Genres/EBM & Industrial/DAF - Der Mussolini.mp3",
                                  "to": "Sessions/Party", "action": "move"}]})
    assert not p.runnable() and "without a genre" in p.problems[0]
    p = plan("apply", {"items": [{"source": "Genres/EBM & Industrial/DAF - Der Mussolini.mp3",
                                  "to": "Party", "action": "copy"}]})
    assert "Sessions/Party" in p.problems[0]


def test_copy_to_session_and_skip_when_already_there(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3")
    item = {"source": "Genres/EBM & Industrial/DAF - Kebab.mp3", "to": "Sessions/Party", "action": "copy"}
    library.apply(session_scope, preview("apply", {"items": [item]}))
    assert (env.root / "Sessions" / "Party" / "DAF - Kebab.mp3").exists()
    assert plan("apply", {"items": [item]}).steps[0].action == "skip"


def test_remove_goes_to_trash_and_protects_the_only_genre_copy(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "Front 242 - Headhunter.mp3")
    fake_audio(env.root / "Sessions" / "Party" / "Front 242 - Headhunter.mp3")
    p = plan("remove", {"paths": ["Genres/EBM & Industrial/Front 242 - Headhunter.mp3"]})
    assert not p.runnable() and "only genre copy" in p.problems[0]
    batch = preview("remove", {"paths": ["Sessions/Party"]})
    library.apply(session_scope, batch)
    assert not (env.root / "Sessions" / "Party" / "Front 242 - Headhunter.mp3").exists()
    assert list(env.trash.rglob("Front 242 - Headhunter.mp3"))
    library.apply(session_scope, preview("undo", {"batch_id": batch}))
    assert (env.root / "Sessions" / "Party" / "Front 242 - Headhunter.mp3").exists()


def test_delete_everywhere_sends_every_copy_to_the_trash_and_tables_the_song(env):
    genre = fake_audio(env.root / "Genres" / "EBM & Industrial" / "Front 242 - Headhunter.mp3")
    party = fake_audio(env.root / "Sessions" / "Party" / "Front 242 - Headhunter.mp3")
    other = fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3", b"other")
    with session_scope() as s:
        library.sync_library(s)
    p = plan("remove", {"paths": ["Genres/EBM & Industrial/Front 242 - Headhunter.mp3"], "everywhere": True})
    assert not p.problems and len(p.runnable()) == 2
    batch = preview("remove", {"paths": ["Genres/EBM & Industrial/Front 242 - Headhunter.mp3"], "everywhere": True})
    with session_scope() as s:
        songs = library.batch_dict(s, s.get(Batch, batch))["songs"]
    assert [(x["title"], x["genres"], x["sessions"]) for x in songs] == [("Headhunter", ["EBM & Industrial"], ["Party"])]
    assert sorted(songs[0]["paths"]) == sorted([str(genre), str(party)])
    library.apply(session_scope, batch)
    assert not genre.exists() and not party.exists() and other.exists()
    library.apply(session_scope, preview("undo", {"batch_id": batch}))
    assert genre.exists() and party.exists()


def test_apply_fails_before_touching_anything_when_a_file_vanished(env):
    song = fake_audio(env.root / "00 Inbox" / "Yazoo - Situation.mp3")
    batch = preview("apply", {"items": [{"source": "00 Inbox/Yazoo - Situation.mp3",
                                         "to": "Genres/Synth-Pop & New Wave", "action": "move"}]})
    song.unlink()
    with pytest.raises(library.BatchError, match="missing"):
        library.apply(session_scope, batch)
    with session_scope() as s:
        assert s.get(Batch, batch).status == "failed"
        assert s.query(FileOp).filter_by(batch_id=batch).count() == 0


def test_intake_moves_keep_to_inbox_and_others_to_rejected(env):
    keep = fake_audio(env.downloads / "a" / "Boy Harsher - Pain.mp3", b"a")
    other = fake_audio(env.downloads / "b" / "Boy Harsher - Pain.mp3", b"b")
    stat = keep.stat()
    picks = [{"song": "Boy Harsher - Pain", "keep": str(keep), "reject": [str(other)],
              "signatures": {str(keep): [stat.st_size, str(stat.st_mtime_ns)]}}]
    library.apply(session_scope, preview("intake", {"picks": picks}))
    assert (env.root / "00 Inbox" / "Boy Harsher - Pain.mp3").exists()
    assert (env.root / "00 Rejected" / "Boy Harsher - Pain" / "Boy Harsher - Pain.mp3").exists()
    assert not keep.exists() and not other.exists()


def test_intake_keeps_the_loudness_measured_in_downloads(env):
    keep = fake_audio(env.downloads / "Boy Harsher - Pain.mp3", b"a")
    with session_scope() as s:
        s.add(Measurement(path=str(keep), status="OK", integrated_lufs=-9.4, true_peak_dbtp=-0.8, codec="mp3"))
    picks = [{"song": "Boy Harsher - Pain", "keep": str(keep), "reject": [], "artist": "Boy Harsher", "title": "Pain"}]
    library.apply(session_scope, preview("intake", {"picks": picks}))
    inbox = env.root / "00 Inbox" / "Boy Harsher - Pain.mp3"
    with session_scope() as s:
        found = s.query(Measurement).filter_by(path=str(inbox)).one()
        assert (found.integrated_lufs, found.true_peak_dbtp, found.origin) == (-9.4, -0.8, "reused")


def test_intake_renames_kept_file_to_artist_title(env):
    keep = fake_audio(env.downloads / "03-boy_harsher-pain_(club_mix)-a1b2c3d4.MP3", b"a")
    other = fake_audio(env.downloads / "b" / "pain 320.mp3", b"b")
    picks = [{"song": "Boy Harsher - Pain", "keep": str(keep), "reject": [str(other)],
              "artist": "Boy Harsher", "title": "Pain (Club Mix)"}]
    library.apply(session_scope, preview("intake", {"picks": picks}))
    assert (env.root / "00 Inbox" / "Boy Harsher - Pain (Club Mix).mp3").exists()
    assert (env.root / "00 Rejected" / "Boy Harsher - Pain" / "pain 320.mp3").exists()   # rejects keep their names


def test_intake_rename_refuses_existing_name(env):
    fake_audio(env.root / "00 Inbox" / "Boy Harsher - Pain.mp3", b"old")
    keep = fake_audio(env.downloads / "boy harsher pain.mp3", b"a")
    picks = [{"song": "Boy Harsher - Pain", "keep": str(keep), "reject": [],
              "artist": "Boy Harsher", "title": "Pain"}]
    p = plan("intake", {"picks": picks})
    assert not p.steps and any("already in 00 Inbox" in x for x in p.problems)


def test_intake_refuses_non_mp3_in_inbox_but_rejects_it(env):
    flac = fake_audio(env.downloads / "Boy Harsher - Pain.flac", b"f")
    p = plan("intake", {"picks": [{"song": "Boy Harsher - Pain", "keep": str(flac), "reject": []}]})
    assert not p.steps and any("only MP3 files go to 00 Inbox" in x for x in p.problems)
    p = plan("intake", {"picks": [{"song": "Boy Harsher - Pain", "keep": None, "reject": [str(flac)]}]})
    assert p.runnable() and p.steps[0].dest.endswith("00 Rejected/Boy Harsher - Pain/Boy Harsher - Pain.flac")


def test_intake_refuses_files_outside_downloads_and_changed_files(env):
    outside = fake_audio(env.tmp / "elsewhere" / "x.mp3")
    keep = fake_audio(env.downloads / "y.mp3")
    picks = [{"song": "X", "keep": str(outside), "reject": []},
             {"song": "Y", "keep": str(keep), "reject": [], "signatures": {str(keep): [1, "1"]}}]
    p = plan("intake", {"picks": picks})
    assert not p.runnable()
    assert any("not inside a download folder" in x for x in p.problems)
    assert any("changed since the review" in x for x in p.problems)


def test_intake_writes_tags_fills_album_and_undo_restores(env):
    from app.core.tags import read_tags
    from .conftest import real_audio
    from mutagen.id3 import ID3

    keep = real_audio(env.downloads / "02 El que.mp3", title="el que", artist="DAF")
    picks = [{"song": "DAF - El Que", "keep": str(keep), "reject": [], "artist": "Deutsch Amerikanische Freundschaft",
              "title": "El Que", "album": "Gold und Liebe", "year": "1981"}]
    result = library.apply(session_scope, preview("intake", {"picks": picks}))
    assert result["warnings"] == []
    moved = env.root / "00 Inbox" / "Deutsch Amerikanische Freundschaft - El Que.mp3"
    assert read_tags(moved) == {"artist": "Deutsch Amerikanische Freundschaft", "title": "El Que"}
    frames = ID3(moved)
    assert str(frames["TALB"]) == "Gold und Liebe" and str(frames["TDRC"]) == "1981"
    library.apply(session_scope, preview("undo", {"batch_id": result["id"]}))
    assert read_tags(keep) == {"artist": "DAF", "title": "el que"}
    assert "TALB" not in ID3(keep)


def test_fix_tags_from_filename_and_genre_folder_then_undo(env):
    from app.core.tags import read_tags

    from .conftest import real_audio

    genre = real_audio(env.root / "Genres" / "Electro & Nu Rave" / "Crystal Castles - Not In Love.mp3")
    session_copy = env.root / "Sessions" / "Party" / genre.name
    session_copy.parent.mkdir(parents=True, exist_ok=True)
    session_copy.write_bytes(genre.read_bytes())
    good = real_audio(env.root / "Genres" / "Electro & Nu Rave" / "Vitalic - Poison Lips.mp3",
                      title="Poison Lips", artist="Vitalic", frequency=500)
    from app.core.tags import write_tags
    write_tags(good, {"genre": "Electro & Nu Rave"})

    assert plan("tags", {"genre": False}).runnable()[0].tags == {"artist": "Crystal Castles", "title": "Not In Love"}
    p = plan("tags", {"genre": True})
    assert sorted(Path(s.source).name for s in p.runnable()) == [genre.name, genre.name]

    batch = preview("tags", {"genre": True})
    result = library.apply(session_scope, batch)
    assert result["status"] == "applied" and not result["warnings"]
    for path in (genre, session_copy):
        assert read_tags(path) == {"artist": "Crystal Castles", "title": "Not In Love",
                                   "genre": "Electro & Nu Rave"}
    assert plan("tags", {"genre": True}).runnable() == []  # nothing left to fix, and both copies still match

    library.apply(session_scope, preview("undo", {"batch_id": batch}))
    assert read_tags(genre).get("artist") is None and read_tags(genre).get("genre") is None


def test_retag_renames_every_copy_then_undo(env):
    from app.core.tags import read_tags

    from .conftest import real_audio

    genre = real_audio(env.root / "Genres" / "Synth-Pop & New Wave" / "Yazzoo - Situation.mp3",
                       title="Situation", artist="Yazzoo")
    session_copy = env.root / "Sessions" / "Party" / genre.name
    session_copy.parent.mkdir(parents=True, exist_ok=True)
    session_copy.write_bytes(genre.read_bytes())
    real_audio(env.root / "Hello.mp3", title="B", artist="A", frequency=500)

    item = {"source": "Genres/Synth-Pop & New Wave/Yazzoo - Situation.mp3", "artist": "Yazoo"}
    p = plan("rename", {"items": [item, {"source": "Hello.mp3", "artist": "C"},
                                  {"source": "Sessions/Party/Yazzoo - Situation.mp3", "title": ""}]})
    assert len(p.problems) == 2 and len(p.runnable()) == 2   # unsorted refused; the same song twice

    batch = preview("rename", {"items": [item]})
    assert library.apply(session_scope, batch)["status"] == "applied"
    new_genre = genre.with_name("Yazoo - Situation.mp3")
    new_session = session_copy.with_name("Yazoo - Situation.mp3")
    for path in (new_genre, new_session):
        assert read_tags(path) == {"artist": "Yazoo", "title": "Situation"}
    assert not genre.exists() and not session_copy.exists()
    assert plan("rename", {"items": [item | {"source": "Genres/Synth-Pop & New Wave/Yazoo - Situation.mp3"}]}).runnable() == []

    library.apply(session_scope, preview("undo", {"batch_id": batch}))
    assert read_tags(genre)["artist"] == "Yazzoo" and read_tags(session_copy)["artist"] == "Yazzoo"


def test_rename_files_names_sorted_songs_from_their_tags(env):
    import unicodedata

    from .conftest import real_audio

    genre = env.root / "Genres" / "Post-Punk"
    numbered = real_audio(genre / "03 Bullet.mp3", title="Bullet", artist="Covenant", frequency=300)
    session_copy = env.root / "Sessions" / "Party" / numbered.name
    session_copy.parent.mkdir(parents=True, exist_ok=True)
    session_copy.write_bytes(numbered.read_bytes())
    # The same name stored decomposed (as macOS often does) counts as already right.
    real_audio(genre / unicodedata.normalize("NFD", "Röyksopp - Eple.mp3"), title="Eple", artist="Röyksopp",
               frequency=400)
    real_audio(genre / "Wardance remaster.mp3", title="Wardance - 2005 Digital Remaster", artist="Killing Joke",
               frequency=500)
    # Two files that would get one name: the second song is skipped and listed.
    real_audio(genre / "08 Firestarter.mp3", title="Firestarter", artist="The Prodigy", frequency=600)
    real_audio(genre / "The Prodigy - Firestarter.mp3", title="Firestarter", artist="The Prodigy", frequency=700)
    real_audio(genre / "no title.mp3", artist="Somebody", frequency=800)

    p = plan("rename", {"paths": []})
    moves = sorted((Path(s.source).parent.name, Path(s.source).name, Path(s.dest).name) for s in p.runnable())
    assert moves == [("Party", "03 Bullet.mp3", "Covenant - Bullet.mp3"),
                     ("Post-Punk", "03 Bullet.mp3", "Covenant - Bullet.mp3"),
                     ("Post-Punk", "Wardance remaster.mp3", "Killing Joke - Wardance.mp3")]
    assert sorted(p.problems) == ["Genres/Post-Punk/08 Firestarter.mp3: a different file named "
                                  "'The Prodigy - Firestarter.mp3' is already in Post-Punk; song skipped",
                                  "Genres/Post-Punk/no title.mp3: no title tag to name the file from"]
    assert len(plan("rename", {"paths": ["Sessions/Party"]}).runnable()) == 2   # a folder renames every copy
    # A plan may spell an accented path composed while the disk keeps it decomposed.
    p = plan("rename", {"items": [{"source": "Genres/Post-Punk/Röyksopp - Eple.mp3", "title": "Eple!"}]})
    assert not p.problems and len(p.runnable()) == 1

    library.apply(session_scope, preview("rename", {"paths": []}))
    assert (genre / "Covenant - Bullet.mp3").exists() and (session_copy.parent / "Covenant - Bullet.mp3").exists()
    assert not plan("rename", {"paths": []}).runnable()


def test_move_out_of_the_inbox_names_the_file_from_its_tags(env):
    from .conftest import real_audio

    fake_audio(env.root / "Genres" / "Post-Punk" / "Bauhaus - Dark Entries.mp3")
    real_audio(env.root / "00 Inbox" / "01 Dark Entries.mp3", title="Dark Entries", artist="Bauhaus")
    real_audio(env.root / "00 Inbox" / "02 Bela.mp3", title="Bela Lugosi's Dead", artist="Bauhaus", frequency=500)
    fake_audio(env.root / "00 Inbox" / "untagged.mp3", content=b"u")
    p = plan("apply", {"items": [
        {"source": "00 Inbox/02 Bela.mp3", "to": "Genres/Post-Punk", "action": "move"},
        {"source": "00 Inbox/02 Bela.mp3", "to": "Sessions/Party", "action": "copy"},
        {"source": "00 Inbox/untagged.mp3", "to": "Genres/Post-Punk", "action": "move"},
        {"source": "00 Inbox/01 Dark Entries.mp3", "to": "Genres/Post-Punk", "action": "move"}]})
    assert [Path(s.dest).name for s in p.runnable()] == ["Bauhaus - Bela Lugosi's Dead.mp3"] * 2 + ["untagged.mp3"]
    assert "tick Replace" in p.problems[0]


def test_rename_inbox_file_changes_name_and_tags_then_undo(env):
    from app.core.tags import read_tags

    from .conftest import real_audio

    song = real_audio(env.root / "00 Inbox" / "Somos La Herencia - Hombres Libres.mp3",
                      title="Hombres Libres", artist="Somos La Herencia")
    item = {"source": "00 Inbox/Somos La Herencia - Hombres Libres.mp3", "artist": "Dolo", "title": "Hombres Libres"}
    batch = preview("rename", {"items": [item]})
    result = library.apply(session_scope, batch)
    new = env.root / "00 Inbox" / "Dolo - Hombres Libres.mp3"
    assert result["status"] == "applied" and new.exists() and not song.exists()
    assert read_tags(new)["artist"] == "Dolo"

    library.apply(session_scope, preview("undo", {"batch_id": batch}))
    assert song.exists() and read_tags(song)["artist"] == "Somos La Herencia"

    p = plan("rename", {"items": [{"source": "Genres/X/a.mp3", "artist": "A", "title": "B"}]})
    assert "only songs in 00 Inbox, Genres or Sessions" in p.problems[0]


def test_move_from_inbox_applies_name_edits(env):
    from app.core.tags import read_tags

    from .conftest import real_audio

    real_audio(env.root / "00 Inbox" / "VVV - Invierno nuclear.mp3", title="Invierno nuclear", artist="VVV")
    item = {"source": "00 Inbox/VVV - Invierno nuclear.mp3", "to": "Genres/Post-Punk",
            "action": "move", "artist": "VVV [Trippin'you]", "title": "Invierno nuclear"}
    batch = preview("apply", {"items": [item]})
    library.apply(session_scope, batch)
    new = env.root / "Genres" / "Post-Punk" / "VVV [Trippin'you] - Invierno nuclear.mp3"
    assert new.exists() and read_tags(new)["artist"] == "VVV [Trippin'you]"
    library.apply(session_scope, preview("undo", {"batch_id": batch}))
    old = env.root / "00 Inbox" / "VVV - Invierno nuclear.mp3"
    assert old.exists() and read_tags(old)["artist"] == "VVV"


def test_move_from_inbox_rejects_empty_title(env):
    from .conftest import real_audio

    real_audio(env.root / "00 Inbox" / "A - B.mp3", title="B", artist="A")
    item = {"source": "00 Inbox/A - B.mp3", "to": "Genres/X", "action": "move", "artist": "A2", "title": " "}
    p = plan("apply", {"items": [item]})
    assert "title cannot be empty" in p.problems[0]


def test_move_from_inbox_notes_a_song_already_in_a_genre_folder(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3", content=b"a")
    fake_audio(env.root / "00 Inbox" / "DAF - Kebab.mp3", content=b"b")   # other audio, same artist and title
    p = plan("apply", {"items": [{"source": "00 Inbox/DAF - Kebab.mp3", "to": "Genres/Synth-Pop & New Wave", "action": "move"}]})
    assert p.runnable() and not p.problems
    assert any("already in the library" in n and "Genres/EBM & Industrial/DAF - Kebab.mp3" in n for n in p.notes)


def test_inbox_listing_flags_songs_already_in_the_library(env, client):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3", content=b"a")
    fake_audio(env.root / "00 Inbox" / "DAF - Kebab.mp3", content=b"b")
    fake_audio(env.root / "00 Inbox" / "Yazoo - Situation.mp3", content=b"c")
    with session_scope() as s:
        library.sync_library(s)
    rows = {r["name"]: r for r in client.get("/api/library/files", params={"kind": "inbox"}).json()}
    assert rows["DAF - Kebab.mp3"]["in_library"][0]["rel_path"] == "Genres/EBM & Industrial/DAF - Kebab.mp3"
    assert rows["Yazoo - Situation.mp3"]["in_library"] == []


def test_an_extra_artist_credit_is_still_the_same_song(env, client):
    from .conftest import real_audio

    old = env.root / "Genres" / "House" / "Stardust - Music (Radio Edit).mp3"
    real_audio(old, title="Music (Radio Edit)", artist="Stardust")
    new = env.root / "00 Inbox" / "Stardust, Benjamin Diamond - Music.mp3"
    real_audio(new, title="Music", artist="Stardust, Benjamin Diamond")
    with session_scope() as s:
        library.sync_library(s)
    rows = client.get("/api/library/files", params={"kind": "inbox"}).json()
    assert rows[0]["in_library"][0]["rel_path"] == str(old.relative_to(env.root))
    item = {"source": str(new.relative_to(env.root)), "to": "Genres/House", "action": "move", "replace": True}
    p = plan("apply", {"items": [item]})
    assert p.runnable() and not p.problems
    assert any("replaced by" in n for n in p.notes)


def test_replace_sends_the_old_genre_copy_to_the_trash_and_undo_restores_it(env):
    old = fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3", content=b"a")
    new = fake_audio(env.root / "00 Inbox" / "DAF - Kebab.mp3", content=b"b")
    item = {"source": "00 Inbox/DAF - Kebab.mp3", "to": "Genres/Other", "action": "move", "replace": True}
    p = plan("apply", {"items": [item]})
    assert not p.problems and [s.label for s in p.runnable()] == ["trash", ""]   # the target genre is the old one
    batch = preview("apply", {"items": [item]})
    assert old.exists() and new.exists()                                           # a preview changes nothing
    result = library.apply(session_scope, batch)
    assert result["status"] == "applied" and result["replaced"] == [str(old)]   # these get measured right away
    assert old.read_bytes().endswith(b"b" * 10) and not new.exists()               # the new file took its place
    assert any(env.trash.rglob("DAF - Kebab.mp3"))

    library.apply(session_scope, preview("undo", {"batch_id": batch}))
    assert old.read_bytes().endswith(b"a" * 10) and new.read_bytes().endswith(b"b" * 10)


def test_replace_accepts_a_name_that_differs_only_in_case(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Da Kebab.mp3", content=b"a")
    fake_audio(env.root / "00 Inbox" / "DAF - Da kebab.mp3", content=b"b")
    item = {"source": "00 Inbox/DAF - Da kebab.mp3", "to": "Genres/EBM & Industrial", "action": "move",
            "replace": True}
    p = plan("apply", {"items": [item]})
    assert not p.problems and [s.label for s in p.runnable()] == ["trash", ""]


def test_replace_needs_something_to_replace(env):
    fake_audio(env.root / "00 Inbox" / "Yazoo - Situation.mp3")
    p = plan("apply", {"items": [{"source": "00 Inbox/Yazoo - Situation.mp3", "to": "Genres/X",
                                  "action": "move", "replace": True}]})
    assert not p.runnable() and "no copy in a genre folder" in p.problems[0]


def test_a_remaster_title_is_found_as_the_same_song_in_the_library(env):
    from .conftest import real_audio

    real_audio(env.root / "Genres" / "Post-Punk & Dark Wave" / "Killing Joke - Wardance (album).mp3",
               title="Wardance", artist="Killing Joke", frequency=300)
    real_audio(env.root / "00 Inbox" / "Killing Joke - Wardance - 2005 Digital Remaster.mp3",
               title="Wardance - 2005 Digital Remaster", artist="Killing Joke", frequency=500)
    p = plan("apply", {"items": [{"source": "00 Inbox/Killing Joke - Wardance - 2005 Digital Remaster.mp3",
                                  "to": "Genres/Post-Punk & Dark Wave", "action": "move"}]})
    assert any("already in the library" in n for n in p.notes)
    assert p.steps[0].dest.endswith("/Killing Joke - Wardance.mp3")   # named from the tags, remaster left out


def test_replace_works_for_a_similar_spelling_too(env):
    from .conftest import real_audio

    old = real_audio(env.root / "Genres" / "EBM & Industrial" / "09 Liason Dangereuse - Los Niños en el Parque.mp3",
                     title="Los Niños en el Parque", artist="Liason Dangereuse", frequency=300)
    real_audio(env.root / "00 Inbox" / "Liaisons Dangereuses - Los Niños Del Parque.mp3",
               title="Los Niños Del Parque", artist="Liaisons Dangereuses", frequency=500)
    p = plan("apply", {"items": [{"source": "00 Inbox/Liaisons Dangereuses - Los Niños Del Parque.mp3",
                                  "to": "Genres/EBM & Industrial", "action": "move", "replace": True}]})
    assert not p.problems and [s.label for s in p.runnable()] == ["trash", ""]
    assert p.runnable()[0].source == str(old)


def test_a_file_removed_outside_the_app_is_not_listed_any_more(env, client):
    gone = fake_audio(env.root / "00 Inbox" / "A - B.mp3")
    with session_scope() as s:
        library.sync_library(s)
    assert len(client.get("/api/library/files", params={"kind": "inbox"}).json()) == 1
    gone.unlink()
    assert client.get("/api/library/files", params={"kind": "inbox"}).json() == []


def test_discard_moves_an_inbox_file_to_rejected_and_undo_brings_it_back(env):
    song = fake_audio(env.root / "00 Inbox" / "DAF - Kebab.mp3")
    item = {"source": "00 Inbox/DAF - Kebab.mp3", "to": "", "action": "move", "discard": True}
    batch = preview("apply", {"items": [item]})
    assert library.apply(session_scope, batch)["status"] == "applied"
    kept = env.root / "00 Rejected" / "DAF - Kebab" / "DAF - Kebab.mp3"
    assert kept.exists() and not song.exists()
    library.apply(session_scope, preview("undo", {"batch_id": batch}))
    assert song.exists() and not kept.exists()


def test_intake_refuses_two_rejects_with_the_same_name(env):
    a = fake_audio(env.downloads / "a" / "Boy Harsher - Pain.mp3", b"a")
    b = fake_audio(env.downloads / "b" / "Boy Harsher - Pain.mp3", b"b")
    p = plan("intake", {"picks": [{"song": "Boy Harsher - Pain", "keep": None, "reject": [str(a), str(b)]}]})
    assert not p.steps and any("already in" in x for x in p.problems)
    p = plan("intake", {"picks": [{"song": "Boy Harsher - Pain", "keep": None, "reject": [str(a), str(a)]}]})
    assert not p.steps and p.problems


def test_remove_lists_each_file_once_and_keeps_one_genre_copy(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3")
    fake_audio(env.root / "Sessions" / "Party" / "DAF - Kebab.mp3")
    p = plan("remove", {"paths": ["Sessions/Party/DAF - Kebab.mp3", "Sessions/Party"]})
    assert len(p.steps) == 1
    # Two genre copies of one song: both listed, only one may go.
    one = env.root / "Genres" / "EBM & Industrial" / "Front 242 - Headhunter.mp3"
    two = env.root / "Genres" / "Synth-Pop & New Wave" / "Front 242 - Headhunter.mp3"
    fake_audio(one, b"h")
    two.write_bytes(one.read_bytes())
    p = plan("remove", {"paths": [str(one.relative_to(env.root)), str(two.relative_to(env.root))]})
    assert len(p.steps) == 1 and "only genre copy" in p.problems[0]


def test_execute_checks_everything_before_moving_anything(env):
    from app.core import library as core

    first = fake_audio(env.root / "00 Inbox" / "A - One.mp3", b"1")
    second = fake_audio(env.root / "00 Inbox" / "B - Two.mp3", b"2")
    taken = fake_audio(env.root / "Genres" / "EBM & Industrial" / "B - Two.mp3", b"3")
    plan_ = core.Plan("apply", steps=[
        core.Step("move", str(first), str(env.root / "Genres" / "EBM & Industrial" / first.name)),
        core.Step("move", str(second), str(taken))])
    with pytest.raises(FileExistsError):
        core.execute(env.root, plan_)
    assert first.exists() and second.exists()   # the first step did not run either


def test_stuck_running_batch_is_recovered(env):
    with session_scope() as s:
        s.add(Batch(kind="apply", status="running", label="x", request={}, plan={"steps": []}))
    with session_scope() as s:
        assert library.recover_batches(s) == 1
        assert s.query(Batch).one().status == "failed"


def test_undo_with_problems_is_partial(env):
    song = fake_audio(env.root / "00 Inbox" / "A - One.mp3")
    other = fake_audio(env.root / "00 Inbox" / "B - Two.mp3")
    items = [{"source": f"00 Inbox/{n}", "to": "Genres/EBM & Industrial", "action": "move"}
             for n in (song.name, other.name)]
    batch = preview("apply", {"items": items})
    library.apply(session_scope, batch)
    (env.root / "Genres" / "EBM & Industrial" / song.name).unlink()
    undo = preview("undo", {"batch_id": batch})
    result = library.apply(session_scope, undo)
    assert result["status"] == "partial"
    with session_scope() as s:
        assert s.get(Batch, batch).status == "applied"   # not marked undone


def test_rename_edge_cases(env):
    from .conftest import real_audio
    from app.core.tags import read_tags

    real_audio(env.root / "00 Inbox" / "Some Band - Song.mp3", title="Song", artist="Some Band")
    src = "00 Inbox/Some Band - Song.mp3"
    p = plan("rename", {"items": [{"source": src, "artist": "Some Band", "title": "..."}]})
    assert not p.problems   # a title that cleans to nothing keeps the file name instead of crashing
    # No artist key: the artist tag is left alone.
    batch = preview("rename", {"items": [{"source": src, "title": "New Song"}]})
    library.apply(session_scope, batch)
    new = next((env.root / "00 Inbox").glob("*New Song*"))
    assert read_tags(new) == {"artist": "Some Band", "title": "New Song"}
    # A case-only rename works.
    batch = preview("rename", {"items": [{"source": "00 Inbox/" + new.name, "artist": "SOME BAND", "title": "New Song"}]})
    library.apply(session_scope, batch)
    assert read_tags(next((env.root / "00 Inbox").glob("*New Song*")))["artist"] == "SOME BAND"


def test_write_tags_keeps_id3v24(env):
    from mutagen.id3 import ID3, TIT2
    from app.core.tags import write_tags
    from .conftest import real_audio

    path = real_audio(env.tmp / "x.mp3", title="x", artist="y")
    tag = ID3(path)
    tag.add(TIT2(encoding=3, text=["x"]))
    tag.save(path, v2_version=4)
    write_tags(path, {"title": "z"})
    assert ID3(path).version[:2] == (2, 4)


def test_scan_sync_clears_hash_when_file_changes(env):
    from app.models import File
    from sqlalchemy import select

    song = fake_audio(env.root / "00 Inbox" / "A - One.mp3")
    with session_scope() as s:
        library.sync_library(s)
        row = s.scalar(select(File).where(File.path == str(song)))
        row.sha256 = "abc"
    song.write_bytes(song.read_bytes()[:-1] + b"y")   # same size, different mtime
    import os
    os.utime(song, ns=(1, 1))
    with session_scope() as s:
        library.sync_library(s)
        assert s.scalar(select(File).where(File.path == str(song))).sha256 is None


def test_intent_is_logged_before_a_move_and_dropped_when_it_fails(env, monkeypatch):
    from app.core import library as core

    a = fake_audio(env.root / "00 Inbox" / "A - One.mp3", b"1")
    b = fake_audio(env.root / "00 Inbox" / "B - Two.mp3", b"2")
    items = [{"source": f"00 Inbox/{p.name}", "to": "Genres/EBM & Industrial", "action": "move"} for p in (a, b)]
    batch = preview("apply", {"items": items})
    real_move = core.shutil.move
    seen = []

    def flaky(source, dest):
        with session_scope() as s:   # the intent is already in the database when the file moves
            seen.append(s.query(FileOp).filter_by(batch_id=batch).count())
        if "B - Two" in str(source):
            raise OSError("disk went away")
        return real_move(source, dest)
    monkeypatch.setattr(core.shutil, "move", flaky)
    result = library.apply(session_scope, batch)
    assert seen == [1, 2] and result["status"] == "partial"
    with session_scope() as s:
        ops = s.query(FileOp).filter_by(batch_id=batch).all()
        assert [Path(o.source).name for o in ops] == ["A - One.mp3"]   # the failed move left no row
    assert b.exists() and not a.exists()


def test_recovery_keeps_moves_that_happened_and_drops_those_that_did_not(env):
    done = fake_audio(env.root / "Genres" / "EBM & Industrial" / "A - One.mp3")
    with session_scope() as s:
        batch = Batch(kind="apply", status="running", label="x", request={}, plan={"steps": []})
        s.add(batch)
        s.flush()
        s.add(FileOp(batch_id=batch.id, seq=1, action="move", source=str(env.root / "00 Inbox" / "A - One.mp3"),
                     dest=str(done)))
        s.add(FileOp(batch_id=batch.id, seq=2, action="move", source=str(env.root / "00 Inbox" / "B - Two.mp3"),
                     dest=str(env.root / "Genres" / "EBM & Industrial" / "B - Two.mp3")))
    with session_scope() as s:
        assert library.recover_batches(s) == 1
    with session_scope() as s:
        assert s.query(Batch).one().status == "partial"
        assert s.query(FileOp).count() == 1


def test_intake_notes_the_same_audio_even_when_the_library_copy_was_retagged(env):
    import shutil

    from app.core.tags import write_tags
    from .conftest import real_audio

    download = real_audio(env.downloads / "Boy Harsher - Pain.mp3", frequency=300)
    library_copy = env.root / "Genres" / "EBM & Industrial" / "Boy Harsher - Pain.mp3"
    library_copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(download, library_copy)
    write_tags(library_copy, {"artist": "Boy Harsher", "title": "Pain", "album": "Careful"})   # new tag bytes
    other = real_audio(env.root / "Genres" / "EBM & Industrial" / "Other - Pain.mp3", frequency=900)
    write_tags(other, {"artist": "Boy Harsher", "title": "Pain"})
    p = plan("intake", {"picks": [{"song": "Boy Harsher - Pain", "keep": str(download), "reject": []}]})
    assert any("same audio is already in the library" in n and library_copy.name in n and "Other" not in n.split(":", 1)[1].split("possible")[0]
               for n in p.notes), p.notes
    assert any("possible upgrade" in n and other.name in n for n in p.notes)


def test_spotify_login_states_expire_and_are_bounded(client, monkeypatch):
    from app.api import playlists as api
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "id")
    monkeypatch.setenv("SPOTIFY_CLIENT_SECRET", "secret")
    api._login_states.clear()
    api._login_states["old"] = -10_000.0
    assert client.get("/api/spotify/callback?state=old&code=x").status_code == 404   # expired
    for _ in range(api.MAX_LOGIN_STATES + 5):
        assert client.get("/api/spotify/login", follow_redirects=False).status_code in (302, 307)
    assert len(api._login_states) == api.MAX_LOGIN_STATES
    api._login_states.clear()


def test_apply_plan_edge_cases(env):
    one = fake_audio(env.root / "00 Inbox" / "A - One.mp3", b"1")
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "A - One.mp3", b"2")   # another song, same file name
    two = fake_audio(env.root / "00 Inbox" / "B - Two.mp3", b"3")
    move = lambda src, to, **extra: {"source": src, "to": to, "action": "move", **extra}   # noqa: E731
    p = plan("apply", {"items": [move("00 Inbox/B - Two.mp3", "Genres/EBM & Industrial"),
                                 move("00 Inbox/B - Two.mp3", "Genres/Synth-Pop & New Wave")]})
    assert len(p.steps) == 1 and "moved twice" in p.problems[0]
    p = plan("apply", {"items": [move(f"00 Inbox/{one.name}", "Genres/EBM & Industrial")]})
    assert not p.steps and "a different file named" in p.problems[0]
    p = plan("apply", {"items": [{"source": "nope.mp3", "to": "Genres/X", "action": "move"},
                                 {"source": two.name, "to": "Genres/X", "action": "fly"},
                                 {"source": "00 Inbox/B - Two.mp3", "to": "Elsewhere/X", "action": "move"}]})
    assert len(p.problems) == 3 and not p.steps


def test_new_genre_and_sessions_in_one_plan(env):
    fake_audio(env.root / "00 Inbox" / "Soft Cell - Tainted Love.mp3")
    fake_audio(env.root / "00 Inbox" / "Yazoo - Situation.mp3", b"y")
    items = [{"source": "00 Inbox/Soft Cell - Tainted Love.mp3", "to": "Genres/Brand New", "action": "move"},
             {"source": "00 Inbox/Soft Cell - Tainted Love.mp3", "to": "Sessions/Party A", "action": "copy"},
             {"source": "00 Inbox/Soft Cell - Tainted Love.mp3", "to": "Sessions/Party B", "action": "copy"},
             # no genre yet: a session copy is refused
             {"source": "00 Inbox/Yazoo - Situation.mp3", "to": "Sessions/Party A", "action": "copy"}]
    p = plan("apply", {"items": items})
    assert [s.action for s in p.steps] == ["move", "copy", "copy"]
    assert "New genre folder: Brand New" in p.notes
    assert len(p.problems) == 1 and "genre before" in p.problems[0]


def test_new_genre_name_cannot_differ_only_by_case(env):
    (env.root / "Genres" / "Post-Punk").mkdir(parents=True, exist_ok=True)
    fake_audio(env.root / "00 Inbox" / "Yazoo - Situation.mp3")
    p = plan("apply", {"items": [{"source": "00 Inbox/Yazoo - Situation.mp3", "to": "Genres/post-punk",
                                  "action": "move"}]})
    assert not p.steps and "looks like" in p.problems[0]


def test_a_replacement_can_get_session_copies_but_a_discarded_file_cannot(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3", content=b"a")
    fake_audio(env.root / "00 Inbox" / "DAF - Kebab.mp3", content=b"b")
    fake_audio(env.root / "00 Inbox" / "Yazoo - Situation.mp3", content=b"c")
    p = plan("apply", {"items": [
        {"source": "00 Inbox/DAF - Kebab.mp3", "to": "Genres/EBM & Industrial", "action": "move", "replace": True},
        {"source": "00 Inbox/DAF - Kebab.mp3", "to": "Sessions/Party", "action": "copy"},
        {"source": "00 Inbox/Yazoo - Situation.mp3", "to": "", "action": "move", "discard": True},
        {"source": "00 Inbox/Yazoo - Situation.mp3", "to": "Sessions/Party", "action": "copy"},
    ]})
    assert [(s.label, s.dest.split("/DJ Tracks/")[-1]) for s in p.runnable()][1:] == [
        ("", "Genres/EBM & Industrial/DAF - Kebab.mp3"), ("", "Sessions/Party/DAF - Kebab.mp3"),
        ("", "00 Rejected/Yazoo - Situation/Yazoo - Situation.mp3")]
    assert len(p.problems) == 1 and "give the song a genre" in p.problems[0]


def test_songs_view_groups_copies_by_song(env, client):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "Front 242 - Headhunter.mp3")
    fake_audio(env.root / "Sessions" / "Party" / "Front 242 - Headhunter.mp3")
    fake_audio(env.root / "Genres" / "Synth-Pop & New Wave" / "Yazoo - Situation.mp3", b"y")
    with session_scope() as s:
        library.sync_library(s)
    rows = client.get("/api/library/songs").json()
    assert [(r["title"], r["genres"], r["sessions"]) for r in rows] == [
        ("Headhunter", ["EBM & Industrial"], ["Party"]), ("Situation", ["Synth-Pop & New Wave"], [])]


def test_unticked_songs_are_dropped_from_the_preview(env):
    one = fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3", b"1")
    two = fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Verlier.mp3", b"2")
    batch = preview("remove", {"paths": [str(p.relative_to(env.root)) for p in (one, two)], "everywhere": True})
    with session_scope() as s:
        library.drop_steps(s, batch, [str(two)])
    library.apply(session_scope, batch)
    assert not one.exists() and two.exists()


def test_a_replacement_swaps_the_old_copy_in_the_sessions_it_is_added_to(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3", content=b"a")
    fake_audio(env.root / "Sessions" / "Party" / "DAF - Kebab.mp3", content=b"a")
    fake_audio(env.root / "Sessions" / "Other" / "DAF - Kebab.mp3", content=b"a")
    fake_audio(env.root / "00 Inbox" / "DAF - KEBAB.mp3", content=b"b")
    p = plan("apply", {"items": [
        {"source": "00 Inbox/DAF - KEBAB.mp3", "to": "Genres/EBM & Industrial", "action": "move", "replace": True},
        {"source": "00 Inbox/DAF - KEBAB.mp3", "to": "Sessions/Party", "action": "copy"},
    ]})
    assert not p.problems
    trashed = sorted(s.source.split("/DJ Tracks/")[-1] for s in p.runnable() if s.label == "trash")
    assert trashed == ["Genres/EBM & Industrial/DAF - Kebab.mp3", "Sessions/Party/DAF - Kebab.mp3"]
    assert "Sessions/Party/DAF - KEBAB.mp3" in [s.dest.split("/DJ Tracks/")[-1] for s in p.runnable()]


def test_a_replacement_with_the_same_name_can_be_copied_to_a_session(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3", content=b"a")
    fake_audio(env.root / "Sessions" / "Party" / "DAF - Kebab.mp3", content=b"a")
    fake_audio(env.root / "00 Inbox" / "DAF - Kebab.mp3", content=b"b")
    batch = preview("apply", {"items": [
        {"source": "00 Inbox/DAF - Kebab.mp3", "to": "Genres/EBM & Industrial", "action": "move", "replace": True},
        {"source": "00 Inbox/DAF - Kebab.mp3", "to": "Sessions/Party", "action": "copy"},
    ]})
    assert library.apply(session_scope, batch)["status"] == "applied"
    for folder in ("Genres/EBM & Industrial", "Sessions/Party"):
        assert (env.root / folder / "DAF - Kebab.mp3").read_bytes().endswith(b"b")


def test_a_replacement_whose_name_differs_only_in_case_can_be_copied_to_a_session(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3", content=b"a")
    fake_audio(env.root / "Sessions" / "Party" / "DAF - Kebab.mp3", content=b"a")
    fake_audio(env.root / "00 Inbox" / "DAF - KEBAB.mp3", content=b"b")
    batch = preview("apply", {"items": [
        {"source": "00 Inbox/DAF - KEBAB.mp3", "to": "Genres/EBM & Industrial", "action": "move", "replace": True},
        {"source": "00 Inbox/DAF - KEBAB.mp3", "to": "Sessions/Party", "action": "copy"},
    ]})
    assert library.apply(session_scope, batch)["status"] == "applied"
    for folder in ("Genres/EBM & Industrial", "Sessions/Party"):
        assert [p.name for p in (env.root / folder).iterdir()] == ["DAF - KEBAB.mp3"]


def test_swap_session_songs_in_one_batch_and_undo(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3")
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "Front 242 - Headhunter.mp3", b"other")
    old = fake_audio(env.root / "Sessions" / "Party" / "DAF - Kebab.mp3")
    new = env.root / "Sessions" / "Party" / "Front 242 - Headhunter.mp3"
    batch = preview("apply", {"items": [
        {"source": "Sessions/Party/DAF - Kebab.mp3", "action": "remove"},
        {"source": "Genres/EBM & Industrial/Front 242 - Headhunter.mp3", "to": "Sessions/Party", "action": "copy"}]})
    assert library.apply(session_scope, batch)["status"] == "applied"
    assert new.exists() and not old.exists() and list(env.trash.rglob("DAF - Kebab.mp3"))
    library.apply(session_scope, preview("undo", {"batch_id": batch}))
    assert old.exists() and not new.exists()


def test_session_removal_never_takes_a_genre_file_or_a_last_copy(env):
    fake_audio(env.root / "Genres" / "EBM & Industrial" / "DAF - Kebab.mp3")
    fake_audio(env.root / "Sessions" / "Party" / "Lost - Only Here.mp3", b"only")
    p = plan("apply", {"items": [{"source": "Genres/EBM & Industrial/DAF - Kebab.mp3", "action": "remove"},
                                 {"source": "Sessions/Party/Lost - Only Here.mp3", "action": "remove"}]})
    assert not p.runnable()
    assert "only a session copy" in p.problems[0] and "only copy" in p.problems[1]
