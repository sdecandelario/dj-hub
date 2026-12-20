"""Names: comparison keys, artist/title from filenames, version labels.

`normalize` is the key used for library and download songs. Spotify matching
uses its own, looser rules in `matching.py`.
"""
import difflib
import re
import unicodedata

VERSION_WORDS = re.compile(
    r'remaster(ed)?|album|single|radio|edit|version|extended|original|mix|12|7|bonus|live|demo|'
    r'mono|stereo|re-?recorded|explicit|clean|instrumental|vocal|club|dub|reprise', re.I)
REMIX_WORDS = re.compile(r'\b(re-?mix|rmx|remake|rework|bootleg|dub)\b', re.I)
# A "mix" or "edit" made only of these words is the song itself; any other word names who made it.
MIX_WORD = re.compile(r'\b(mix|edit)\b', re.I)
PLAIN_MIX_WORDS = frozenset(
    'mix edit version original extended radio single album lp ep video club dance disco vocal instrumental main '
    'full length short long dirty clean explicit mono stereo digital remaster remastered bonus promo maxi vinyl '
    'inch 7inch 12inch new the a'.split())
COPY_SUFFIX = re.compile(r'\s*\(\d{1,2}\)$')


def normalize(text):
    """Comparison key: ASCII, lower case, no apostrophes, no leading 'the'."""
    text = re.sub("['’‘`\x92´]", '', text or '')
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
    text = re.sub(r'[^a-z0-9]+', ' ', text.replace('&', ' and ')).strip()
    return re.sub(r'^the ', '', text)


def match_key(artist, title):
    """Key for 'is this the same song?': normalized artist and base title. Version labels such as
    '- 2005 Digital Remaster' or '(Radio Edit)' are dropped; remixes and named mixes keep their name."""
    return normalize(artist), normalize(split_version(title or '')[0] or title)


ARTIST_SEPARATOR = re.compile(r'\s*(?:[,;&+]|\s(?:and|x)\s|\b(?:feat|ft|vs)\b\.?|\bfeaturing\b)\s*', re.I)


def artist_names(artist):
    """The artists credited in an artist string: 'A, B feat. C' -> {a, b, c}."""
    return frozenset(filter(None, map(normalize, ARTIST_SEPARATOR.split(artist or ''))))


SIMILAR_RATIO = 0.85


def remix_labels(title):
    """The remix and named-mix labels of a title, normalized: two titles that differ here are different songs."""
    parts = re.findall(r'[(\[]([^()\[\]]*)[)\]]', title or '') + re.findall(r'\s-\s+([^-()\[\]]+)$', title or '')
    return frozenset(normalize(p) for p in parts if is_remix_label(p))


def is_similar(key, other):
    """Two match keys that differ only by small spelling slips ('Liason Dangereuse' / 'Liaisons Dangereuses',
    'en el Parque' / 'Del Parque'). Both artist and title must be close, so different songs by one artist stay apart."""
    if not key[1] or not other[1] or key == other:
        return False
    return all(difflib.SequenceMatcher(None, a, b).ratio() >= SIMILAR_RATIO for a, b in zip(key, other))


class SongIndex:
    """Library copies looked up by song. The same song has the same base title and one artist credit holds
    the other ('Stardust' / 'Stardust, Benjamin Diamond'), so a featured singer does not make it a new one."""

    def __init__(self):
        self.by_key = {}   # match key -> [(credited artists, value)]

    def add(self, artist, title, value):
        self.by_key.setdefault(match_key(artist, title), []).append((artist_names(artist), title, value))

    def find(self, artist, title):
        wanted, names = match_key(artist, title)[1], artist_names(artist)
        if not wanted:
            return []
        return [value for (_, other), values in self.by_key.items() if other == wanted
                for credits, _, value in values
                if credits == names or (credits and names and (credits <= names or names <= credits))]

    def similar(self, artist, title):
        """Songs with a slightly different spelling, for when `find` has nothing."""
        key, labels = match_key(artist, title), remix_labels(title)
        return [value for other, values in self.by_key.items() if is_similar(key, other)
                for _, other_title, value in values if remix_labels(other_title) == labels]


# A title tail or bracket that only says "remaster": no information for a DJ, so it is left out of Inbox names.
REMASTER_ONLY = (r'(?:\d{4}\s+)?(?:digital(?:ly)?\s+)?re-?master(?:ed)?(?:\s+(?:version|edition))?(?:\s+\d{4})?'
                 r'|\d{4}\s+(?:re-?master(?:ed)?|digital\s+re-?master(?:ed)?)')
REMASTER_TAIL = re.compile(r'\s+-\s+(?:' + REMASTER_ONLY + r')\s*$', re.I)
REMASTER_BRACKET = re.compile(r'\s*[(\[]\s*(?:' + REMASTER_ONLY + r')\s*[)\]]', re.I)


def strip_remaster(title):
    """'Wardance - 2005 Digital Remaster' -> 'Wardance'. Other labels (remix, extended, live) stay."""
    cleaned = REMASTER_BRACKET.sub('', REMASTER_TAIL.sub('', title or '')).strip()
    return cleaned or (title or '')


def strip_artist_prefix(artist, title):
    """'Los Chunguitos - Me Sabe A Humo' -> 'Me Sabe A Humo' when the artist is Los Chunguitos: some download
    tags repeat the artist in the title. Any other 'X - Y' title stays as it is."""
    head, sep, rest = (title or '').partition(' - ')
    if sep and rest.strip() and normalize(artist) and normalize(head) == normalize(artist):
        return rest.strip()
    return title or ''


def guess_from_filename(stem):
    """Artist/title from library names like '01 - Artist - Title'."""
    stem = re.sub(r"^\s*\(?\d{1,3}\)?\s*[-.\s_]\s*", "", stem)
    parts = [p.strip() for p in re.split(r"\s+-\s+", stem) if p.strip()]
    if len(parts) >= 2:
        return {"artist": parts[0], "title": parts[-1]}
    return {"title": stem.strip()}


def parse_download_filename(stem):
    """Best-effort (artist, title) from a download filename (Soulseek, stores, scene names)."""
    stem = COPY_SUFFIX.sub('', stem).strip()
    stem = re.sub(r'-[0-9a-f]{8}$', '', stem)                 # store hash suffixes
    scene = '_' in stem and ' ' not in stem                   # e.g. 03-artist_name-title
    stem = stem.replace('_', ' ')
    separator = r'-' if scene else r'\s+-\s+|\s+-(?=\S)|(?<=\S)-\s+'
    parts = [p.strip() for p in re.split(separator, stem) if p.strip()]
    parts = [p for p in parts if not re.fullmatch(r'\d{1,4}\.?', p)]   # bare track numbers
    if parts:
        parts[0] = re.sub(r'^\(?\d{1,4}\)?(?:[-.]\d{1,3})?[.)\-\s]+', '', parts[0]).strip() or parts[0]
        parts[-1] = re.sub(r'^\d{1,3}[.\s]+', '', parts[-1]).strip() or parts[-1]
    if len(parts) >= 2:
        return parts[0], parts[-1]
    return '', parts[0] if parts else stem


def is_remix_label(label):
    """'Boy Harsher Remix', 'Jane Doe Extended Mix' or 'Curses Edit', but not 'Extended Mix' or '2025 Mix'."""
    if REMIX_WORDS.search(label):
        return True
    return bool(MIX_WORD.search(label)) and any(
        word not in PLAIN_MIX_WORDS and not word.isdigit() for word in normalize(label).split())


def split_version(title):
    """(base title, version label, is_remix) from a title like 'Song (Remastered 2009)'."""
    labels = []
    remix = False

    def take(match):
        nonlocal remix
        inner = match.group(1).strip()
        if re.match(r'(feat|ft)\b\.?', inner, re.I):
            return ' '
        if is_remix_label(inner):
            remix = True
            return match.group(0)
        if VERSION_WORDS.search(inner):
            labels.append(inner)
            return ' '
        return match.group(0)

    base = re.sub(r'[(\[]([^()\[\]]*)[)\]]', take, title or '')
    base = re.sub(r'\s+(feat|ft)\.?\s.*$', '', base, flags=re.I)
    tail = re.search(r'\s+-\s+([^-]+)$', base)
    if tail:
        if is_remix_label(tail.group(1)):
            remix = True
        elif VERSION_WORDS.search(tail.group(1)):
            labels.append(tail.group(1).strip())
            base = base[:tail.start()]
    return re.sub(r'\s+', ' ', base).strip(), ', '.join(labels), remix


def track_file_name(artist, title, suffix):
    """'Artist - Title.ext', the name of every song in the library. A plain remaster label is left out
    (the tag keeps it). Empty when the title is unknown."""
    def clean(text):
        text = re.sub(r'\s*:\s+', ' - ', unicodedata.normalize('NFC', text or ''))   # 'Cap. IV: La Bomba'
        return re.sub(r'\s+', ' ', re.sub(r'[/:\x00-\x1f]+', '-', text)).strip().lstrip('.').strip()
    artist, title = clean(artist), clean(strip_remaster(title))
    if not title:
        return ''
    name = f'{artist} - {title}' if artist else title
    return name[:180].rstrip() + suffix.lower()


def song_folder_name(song):
    """Folder name for a song's rejected versions (a new folder, never a renamed file)."""
    name = re.sub(r'[/:\x00-\x1f]+', "-", song or "").strip().lstrip(".").strip()
    return name[:120].rstrip() or "Unknown song"
