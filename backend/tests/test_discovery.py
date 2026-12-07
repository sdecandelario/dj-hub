import io
import json
from urllib.parse import parse_qs, quote, unquote, urlsplit

import pytest

from app.core import discovery as d
from app.integrations import deezer
from app.integrations.deezer import Deezer
from app.db import session_scope
from app.models import File
from app.services import discovery as service


def local(artist, title):
    return {"artist": artist, "title": title, "filename_artist": "", "filename_title": "",
            "relative_path": f"{artist} - {title}.mp3", "path": f"/x/{artist} - {title}.mp3"}


def test_artist_reached_from_two_seeds_beats_one_seed():
    seeds = {"A": 1, "B": 1}
    similar = {"A": [("X", 0.9), ("Y", 0.9)], "B": [("X", 0.5)]}
    ranked = d.score_artists(seeds, similar)
    assert [r["artist"] for r in ranked] == ["X", "Y"]
    assert ranked[0]["because"] == ["A", "B"]


def test_seed_weight_counts_and_seeds_are_excluded():
    seeds = {"A": 25, "B": 1}
    similar = {"A": [("B", 1.0), ("X", 0.2)], "B": [("Y", 0.9)]}
    ranked = d.score_artists(seeds, similar)
    assert [r["artist"] for r in ranked] == ["X", "Y"]  # B is a seed; sqrt(25)*0.2 > 1*0.9


def test_one_heavy_seed_does_not_beat_several_agreeing_seeds():
    seeds = {"Heavy": 17, "B": 4, "C": 4, "D": 2}
    similar = {"Heavy": [("Offshoot", 1.0), ("Broad", 0.8)],
               "B": [("Broad", 0.8)], "C": [("Broad", 0.8)], "D": [("Broad", 0.8)]}
    ranked = d.score_artists(seeds, similar)
    assert [r["artist"] for r in ranked] == ["Broad", "Offshoot"]


def test_owned_tracks_and_dismissed_are_dropped_and_other_versions_flagged():
    artists = [{"artist": "X", "score": 1.0, "because": ["A"]}]
    tops = {"X": ["Owned Song", "New Song", "Dismissed", "Song (Club Remix)"]}
    library = [local("X", "Owned Song"), local("X", "Song")]
    out = d.candidate_tracks(artists, tops, library, dismissed={("x", "dismissed")})
    assert [c["title"] for c in out] == ["New Song", "Song (Club Remix)"]
    assert out[1]["check"] is not None and out[0]["check"] is None


def fake_deezer(related, tops):
    """A Deezer `fetch` over {artist: [related names]} and {artist: [titles]}; every name is also its id."""
    def fetch(request):
        url = urlsplit(request)
        if url.path == "search/artist":
            name = parse_qs(url.query)["q"][0]
            return {"data": [{"id": quote(name), "name": name}] if name in related or name in tops else []}
        _, artist, what = url.path.split("/")
        if what == "related":
            return {"data": [{"id": quote(n), "name": n} for n in related.get(unquote(artist), [])]}
        return {"data": [{"title": t} for t in tops.get(unquote(artist), [])]}
    return fetch


fake_fetch = fake_deezer({"Seed Band": ["Newcomer"]}, {"Newcomer": ["Fresh", "Known"]})


def test_service_end_to_end_with_fake_deezer_data(env):
    with session_scope() as s:
        for title in ("One", "Two"):
            s.add(File(path=f"/lib/Genres/EBM & Industrial/{title}.mp3", area="library", kind="genre",
                       folder="EBM & Industrial", rel_path=f"Genres/EBM & Industrial/{title}.mp3",
                       artist="Seed Band", title=title))
        s.add(File(path="/lib/Genres/Synth-Pop & New Wave/Known.mp3", area="library", kind="genre",
                   folder="Synth-Pop & New Wave", rel_path="Genres/Synth-Pop & New Wave/Known.mp3",
                   artist="Newcomer", title="Known"))
    with session_scope() as s:
        result = service.discover(s, "Genres/EBM & Industrial", client=Deezer(fetch=fake_fetch))
    assert result["seeds"] == {"Seed Band": 2}
    assert [(c["artist"], c["title"]) for c in result["candidates"]] == [("Newcomer", "Fresh")]
    with session_scope() as s, pytest.raises(service.UnknownFolder):
        service.discover(s, "Genres/Nope", client=Deezer(fetch=fake_fetch))


def test_split_artists_handles_collaboration_tags():
    assert d.split_artists("Nine Inch Nails & Boyz Noise") == ["Nine Inch Nails", "Boyz Noise"]
    assert d.split_artists("A feat. B, C") == ["A", "B", "C"]
    assert d.split_artists("Nitzer Ebb") == ["Nitzer Ebb"]


def test_acronym_artist_is_recognised_as_owned():
    library = [local("D.A.F.", "Der Mussolini")]
    artists = [{"artist": "Deutsch Amerikanische Freundschaft", "score": 1.0, "because": ["A"]}]
    out = d.candidate_tracks(artists, {artists[0]["artist"]: ["Alle Gegen Alle"]}, library)
    assert out[0]["you_own"] == 1


def test_unknown_collaboration_seed_is_split_first_artist_gets_full_weight(env):
    client = Deezer(fetch=fake_deezer({"Nine Inch Nails": ["Skinny Puppy"]}, {}))
    similar, used = service._similar_for(client, {"Nine Inch Nails & Boyz Noise": 12, "Nine Inch Nails": 5})
    assert used == {"Nine Inch Nails": 17, "Boyz Noise": 3}  # first artist full weight, others 25%
    assert similar["Nine Inch Nails"] and similar["Boyz Noise"] == []


def test_same_song_under_an_artist_alias_counts_as_owned():
    library = [local("D.A.F.", "Der Mussolini")]
    name = "Deutsch Amerikanische Freundschaft"
    artists = [{"artist": name, "score": 1.0, "because": ["A"]}]
    out = d.candidate_tracks(artists, {name: ["Der Mussolini", "Alle Gegen Alle"]}, library)
    assert [c["title"] for c in out] == ["Alle Gegen Alle"]


def _seed_library(s):
    for title in ("One", "Two"):
        s.add(File(path=f"/lib/Genres/EBM & Industrial/{title}.mp3", area="library", kind="genre",
                   folder="EBM & Industrial", rel_path=f"Genres/EBM & Industrial/{title}.mp3",
                   artist="Seed Band", title=title))


def _run(s):
    result = service.discover(s, "Genres/EBM & Industrial", client=Deezer(fetch=fake_fetch))
    return service.save(s, result)


def test_save_keeps_status_and_dismissed_never_return(env):
    with session_scope() as s:
        _seed_library(s)
        rows = _run(s)
        assert [(r.artist, r.title, r.status) for r in rows] == [("Newcomer", "Fresh", "new"),
                                                                 ("Newcomer", "Known", "new")]
    with session_scope() as s:
        ids = {r["title"]: r["id"] for r in service.list_candidates(s)}
        service.set_status(s, [ids["Fresh"]], "wanted")
        service.set_status(s, [ids["Known"]], "dismissed")
    with session_scope() as s:
        rows = _run(s)  # a second run: wanted stays wanted, dismissed is not suggested again
        assert [(r.title, r.status) for r in rows] == [("Fresh", "wanted")]
        assert [r["title"] for r in service.list_candidates(s, status="dismissed")] == ["Known"]
    with session_scope() as s, pytest.raises(KeyError):
        service.set_status(s, [9999], "wanted")
    with session_scope() as s, pytest.raises(ValueError):
        service.set_status(s, [ids["Fresh"]], "maybe")


def test_wanted_song_in_a_genre_folder_becomes_in_library(env):
    with session_scope() as s:
        _seed_library(s)
        _run(s)
        ids = {r["title"]: r["id"] for r in service.list_candidates(s)}
        service.set_status(s, [ids["Fresh"]], "wanted")
        assert service.complete_wanted(s) == 0   # not in the library yet
        s.add(File(path="/lib/Genres/EBM & Industrial/Newcomer - Fresh.mp3", area="library", kind="genre",
                   folder="EBM & Industrial", rel_path="Genres/EBM & Industrial/Newcomer - Fresh.mp3",
                   artist="Newcomer", title="Fresh"))
        s.flush()
        assert service.complete_wanted(s) == 1
        assert [r["title"] for r in service.list_candidates(s, status="in_library")] == ["Fresh"]


def test_candidates_show_playlists_that_already_have_the_song(env):
    from app.models import Playlist, PlaylistTrack
    with session_scope() as s:
        _seed_library(s)
        s.add(Playlist(id="p" * 22, name="Dark mix", project="Solo"))
        s.flush()
        s.add(PlaylistTrack(playlist_id="p" * 22, position=0, spotify_id="s" * 22,
                            title="Fresh - 2011 Remaster", artists=["Newcomer"]))
        _run(s)
        rows = {r["title"]: r for r in service.list_candidates(s)}
        assert rows["Fresh"]["in_playlists"] == [{"playlist": "Dark mix", "project": "Solo"}]
        assert rows["Known"]["in_playlists"] == []


def test_candidates_api(client, env):
    with session_scope() as s:
        _seed_library(s)
        _run(s)
    rows = client.get("/api/candidates").json()
    assert [r["title"] for r in rows] == ["Fresh", "Known"]
    assert client.put("/api/candidates/status", json={"ids": [rows[0]["id"]], "status": "wanted"}).json() == {"changed": 1}
    assert [r["title"] for r in client.get("/api/candidates", params={"status": "wanted"}).json()] == ["Fresh"]
    assert client.put("/api/candidates/status", json={"ids": [rows[0]["id"]], "status": "x"}).status_code == 400
    assert client.put("/api/candidates/status", json={"ids": [999], "status": "wanted"}).status_code == 404


def test_discover_job_stores_candidates_and_reports_errors(env, monkeypatch):
    from app.jobs import runner
    from app.models import Job
    monkeypatch.setattr(deezer, "http_fetch", fake_fetch)
    with session_scope() as s:
        _seed_library(s)
    job_id = runner.run_sync("discover", {"folder": "Genres/EBM & Industrial"}, echo=None)
    with session_scope() as s:
        job = s.get(Job, job_id)
        assert (job.status, job.summary["candidates"], job.summary["new"]) == ("done", 2, 2)
        assert len(service.list_candidates(s)) == 2
    bad = runner.run_sync("discover", {"folder": "Genres/Nope"}, echo=None)
    with session_scope() as s:
        job = s.get(Job, bad)
        assert job.status == "failed" and "No songs in folder" in job.message


def _seed_session(s, *artists):
    for artist in artists:
        s.add(File(path=f"/lib/Sessions/Party/{artist}.mp3", area="library", kind="session", folder="Party",
                   rel_path=f"Sessions/Party/{artist}.mp3", artist=artist, title="Song"))


def test_folders_endpoint_lists_genres_and_sessions(client, env):
    with session_scope() as s:
        _seed_library(s)
        _seed_session(s, "Seed Band")
    assert client.get("/api/candidates/folders").json() == ["Genres/EBM & Industrial", "Sessions/Party"]


def test_a_song_found_by_a_genre_and_a_session_is_listed_in_both(env):
    fetch = fake_deezer({"Seed Band": ["Newcomer"], "Guest": ["Newcomer"]}, {"Newcomer": ["Fresh"]})
    with session_scope() as s:
        _seed_library(s)
        _seed_session(s, "Guest")
        for folder in ("Genres/EBM & Industrial", "Sessions/Party"):
            service.save(s, service.discover(s, folder, client=Deezer(fetch=fetch)))
    with session_scope() as s:
        [genre] = service.list_candidates(s, folder="Genres/EBM & Industrial")
        [party] = service.list_candidates(s, folder="Sessions/Party")
        assert genre["id"] == party["id"] and len(service.list_candidates(s)) == 1
        assert (genre["because"], party["because"]) == (["Seed Band"], ["Guest"])
        assert genre["score"] > party["score"]


def test_a_session_uses_more_seed_artists_than_a_genre_folder(env):
    with session_scope() as s:
        _seed_session(s, *(f"Artist {n:02}" for n in range(50)))
        result = service.discover(s, "Sessions/Party", client=Deezer(fetch=fake_deezer({}, {})))
    assert len(result["seeds"]) == 40


def test_deezer_answers_are_cached_for_a_day(env):
    import datetime as dt

    from app.models import DeezerCache, now
    from app.services.discovery import cached_fetch

    calls = []
    cached = cached_fetch(lambda request: calls.append(request) or {"data": []})
    assert cached("search/artist?q=DAF") == cached("search/artist?q=DAF") == {"data": []}
    assert len(calls) == 1
    with session_scope() as s:
        s.query(DeezerCache).one().fetched_at = now() - dt.timedelta(days=2)   # a stale answer is fetched again
    cached("search/artist?q=DAF")
    assert len(calls) == 2


def test_only_the_artist_with_the_same_name_is_used():
    asked = []

    def fetch(request):
        asked.append(request)
        if request.startswith("search/"):
            return {"data": [{"id": 1, "name": "DAF Tribute", "nb_fan": 900}, {"id": 2, "name": "D.A.F.", "nb_fan": 5},
                             {"id": 3, "name": "DAF", "nb_fan": 50}]}
        if "/related" in request:
            return {"data": [{"id": 4, "name": "A"}, {"id": 5, "name": "B"}]}
        return {"data": []}

    client = Deezer(fetch=fetch)
    assert client.similar_artists("DAF") == [("A", 1.0), ("B", 0.5)]
    assert asked[1].startswith("artist/3/related")
    client.top_tracks("B")
    assert asked[2].startswith("artist/5/top")   # the related artist's id, with no second search
    assert client.similar_artists("Nobody") == [] and len(asked) == 4


@pytest.mark.parametrize("body, calls_made", [({"code": 4, "message": "Quota limit exceeded"}, deezer.RETRIES + 1),
                                              ({"code": 800, "message": "no data"}, 1)])
def test_http_fetch_retries_only_throttling_and_reports_the_message(monkeypatch, body, calls_made):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append(1)
        return io.BytesIO(json.dumps({"error": body}).encode())
    monkeypatch.setattr(deezer.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(deezer.time, "sleep", lambda s: None)
    with pytest.raises(deezer.DeezerError, match=body["message"]):
        deezer.http_fetch("search/artist?q=x")
    assert len(calls) == calls_made
