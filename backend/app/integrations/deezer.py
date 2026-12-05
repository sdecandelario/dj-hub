"""Deezer client: related artists and top tracks (the candidate source for discovery).

Deezer's public catalogue needs no key or login. `fetch` is injectable so tests never touch the network.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from ..core.discovery import artist_keys

API_URL = "https://api.deezer.com/"
USER_AGENT = "DJHub/1.0"
QUOTA_CODE = 4            # "Quota limit exceeded", sent with HTTP 200 (the quota is about 50 requests in 5 seconds)
BUSY_CODE = 700           # "Service busy"
RETRY_STATUSES = (429, 500, 502, 503, 504)
RETRIES = 3


class DeezerError(RuntimeError):
    pass


def http_fetch(request):
    """The JSON answer to a request such as 'artist/27/related?limit=30'."""
    for attempt in range(RETRIES + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(API_URL + request,
                                                               headers={"User-Agent": USER_AGENT}), timeout=20) as response:
                data = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in RETRY_STATUSES or attempt == RETRIES:
                raise DeezerError(f"Deezer request failed (HTTP {error.code})") from error
        except (OSError, ValueError) as error:
            raise DeezerError(f"Deezer request failed ({type(error).__name__})") from error
        else:
            error = data.get("error")
            if not error:
                return data
            if error.get("code") not in (QUOTA_CODE, BUSY_CODE) or attempt == RETRIES:
                raise DeezerError(f"Deezer request failed: {error.get('message', error.get('code'))}")
        time.sleep(2 ** attempt)


class Deezer:
    def __init__(self, fetch=None):
        self.fetch = fetch or http_fetch
        self._ids = {}

    def _data(self, path, **params):
        return self.fetch(f"{path}?{urllib.parse.urlencode(params)}").get("data", [])

    def _artist_id(self, name):
        """The id of the artist with this name, or None. The search also returns other artists, so only the
        same name counts; of several artists sharing it, the one with most fans."""
        if name not in self._ids:
            wanted = artist_keys(name)
            same = [a for a in self._data("search/artist", q=name, limit=10) if wanted & artist_keys(a["name"])]
            self._ids[name] = max(same, key=lambda a: a.get("nb_fan", 0))["id"] if same else None
        return self._ids[name]

    def similar_artists(self, artist, limit=30):
        """[(name, match 0..1)] for artists related to `artist`. Deezer gives no score, only an order, so the
        match falls evenly from 1 for the first."""
        artist_id = self._artist_id(artist)
        if artist_id is None:
            return []
        rows = self._data(f"artist/{artist_id}/related", limit=limit)
        for row in rows:
            self._ids.setdefault(row["name"], row["id"])   # top_tracks then asks for this very artist
        return [(row["name"], 1 - i / len(rows)) for i, row in enumerate(rows)]

    def top_tracks(self, artist, limit=10):
        """[title] for the artist's most played tracks."""
        artist_id = self._artist_id(artist)
        if artist_id is None:
            return []
        return [t["title"] for t in self._data(f"artist/{artist_id}/top", limit=limit)]
