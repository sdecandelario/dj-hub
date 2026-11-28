"""Suggest a genre folder for a song from what the library already holds (pure logic: no database, no web).

Each signal votes {folder: weight}. The first signal that is confident wins, in this order: the artist's own
songs, the folder Discover found the song for, the folders of the playlist that wants it, and the folders of
Last.fm's similar artists. No confident signal means no suggestion: a wrong guess is easy to sort by mistake.
"""
from collections import Counter, defaultdict

from .discovery import artist_keys, split_artists

MIN_SHARE = 0.6        # the top folder must hold this share of a signal's votes
MIN_SIMILAR = 2        # Last.fm: owned similar artists needed in the top folder


def _keys(name):
    return set().union(*(artist_keys(p) for p in [name] + split_artists(name)))


def artist_index(genre_tracks):
    """{artist key: Counter(folder: songs)} from (artist tag, genre folder) pairs."""
    index = defaultdict(Counter)
    for artist, folder in genre_tracks:
        for key in _keys(artist):
            index[key][folder] += 1
    return index


def artist_votes(artist, index):
    """Folders holding this artist's songs. The whole name counts first; a collaboration nobody owns as such
    ('A & B') falls back to its single artists."""
    whole = artist_keys(artist)
    votes = Counter()
    for key in whole:
        votes |= index.get(key, Counter())
    if not votes:
        for part in split_artists(artist):
            for key in artist_keys(part) - whole:
                votes.update(index.get(key, Counter()))
    return votes


def similar_votes(similar, index):
    """{folder: (score, [artists])} from Last.fm's [(artist, match 0..1)]: each owned similar artist adds its
    match, shared out over the folders its songs are in."""
    out = {}
    for name, match in similar:
        folders = artist_votes(name, index)
        total = sum(folders.values())
        for folder, n in folders.items():
            score, names = out.get(folder, (0.0, []))
            out[folder] = (score + match * n / total, names + [name])
    return out


def confident(votes):
    """The folder holding at least MIN_SHARE of the votes, or None."""
    total = sum(votes.values())
    if not total:
        return None
    folder, top = max(votes.items(), key=lambda kv: (kv[1], kv[0]))
    return folder if top / total >= MIN_SHARE else None


def suggest(artist, index, genres, candidate=None, playlists=None, similar=None):
    """{"folder", "reason"} or None.

    genres: the existing genre folders (nothing else is suggested); candidate: the folder a Discover candidate
    for this song was found for; playlists: {playlist name: Counter(folder: songs)} for the playlists that want
    the song; similar: Last.fm [(artist, match)] for the artist, when known."""
    def only(votes):
        return Counter({f: v for f, v in votes.items() if f in genres})

    votes = only(artist_votes(artist, index))
    folder = confident(votes)
    if folder:
        n = votes[folder]
        return {"folder": folder, "reason": f"{n} song{'s' if n > 1 else ''} by {artist} in {folder}"}
    if candidate in genres:
        return {"folder": candidate, "reason": f"Found by Discover for {candidate}"}
    if playlists:
        votes = only(sum(playlists.values(), Counter()))
        folder = confident(votes)
        if folder:
            names = ", ".join(sorted(playlists))
            return {"folder": folder, "reason": f"Most songs of {names} are in {folder}"}
    if similar:
        scored = {f: v for f, v in similar_votes(similar, index).items() if f in genres}
        folder = confident(Counter({f: score for f, (score, _) in scored.items()}))
        if folder and len(scored[folder][1]) >= MIN_SIMILAR:
            names = ", ".join(scored[folder][1][:3])
            return {"folder": folder, "reason": f"Similar artists in {folder}: {names}"}
    return None
