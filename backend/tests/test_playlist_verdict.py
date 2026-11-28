import pytest

from app import db
from app.core import matching
from app.models import Match, Playlist, PlaylistTrack
from app.services import playlists


def test_verdict_on_a_check_track_survives_rematching(env, monkeypatch):
    monkeypatch.setattr(matching, "match_track", lambda track, index: {
        "status": "maybe", "match": {"path": "/a.mp3", "relative_path": "a.mp3", "title": "Face To Face",
                                      "artist": "Daft Punk", "note": "Same title, different artist"}})
    with db.session_scope() as s:
        s.add(Playlist(id="P", name="P"))
        s.add(PlaylistTrack(playlist_id="P", position=0, spotify_id="t1", title="Face To Face", artists=["The Twins"]))
        s.flush()
        assert playlists.match_all(s)["maybe"] == 1

        playlists.set_verdict(s, "t1", "different")
        assert s.get(Match, "t1").status == "missing"
        playlists.match_all(s)
        assert s.get(Match, "t1").status == "missing"

        playlists.set_verdict(s, "t1", "same")
        playlists.match_all(s)
        assert s.get(Match, "t1").status == "have"

        playlists.set_verdict(s, "t1", "")
        assert s.get(Match, "t1").status == "maybe"


def test_only_check_tracks_can_be_judged(env):
    with db.session_scope() as s:
        s.add(Match(spotify_id="t1", status="missing"))
        s.flush()
        with pytest.raises(ValueError):
            playlists.set_verdict(s, "t1", "same")
