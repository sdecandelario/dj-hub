"""Adding a playlist saves it only after Spotify has been read."""
import urllib.error

from app.integrations import spotify

PLAYLIST_ID = "A" * 22


def test_a_failed_read_saves_nothing(client, monkeypatch):
    def down(playlist_id, token):
        raise urllib.error.HTTPError("url", 503, "Service Unavailable", {}, None)

    monkeypatch.setattr(spotify, "spotify_token", lambda interactive=None: "T")
    monkeypatch.setattr(spotify, "fetch_playlist", down)
    response = client.post("/api/playlists", json={"value": PLAYLIST_ID})
    assert response.status_code == 502 and "503" in response.json()["detail"]
    assert client.get("/api/playlists").json() == []


def test_a_read_playlist_is_saved_with_its_tracks(client, monkeypatch):
    data = {"name": "Warm up", "owner": "Me", "cover": None,
            "tracks": [{"spotify_id": "t1", "title": "One", "artists": ["A"]}]}
    monkeypatch.setattr(spotify, "spotify_token", lambda interactive=None: "T")
    monkeypatch.setattr(spotify, "fetch_playlist", lambda playlist_id, token: data)
    assert client.post("/api/playlists", json={"value": PLAYLIST_ID, "project": "Perry Boys"}).status_code == 200
    [saved] = client.get("/api/playlists").json()
    assert (saved["name"], saved["project"], saved["counts"]["total"]) == ("Warm up", "Perry Boys", 1)
