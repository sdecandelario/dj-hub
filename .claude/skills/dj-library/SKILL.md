---
name: dj-library
description: Organize the user's DJ music library into genre and session folders. Use when the user wants to review new downloads (Nicotine or ~/Downloads) and pick the best version, sort new tracks, add or remove songs from a session, change a song's genre, find where a song is, check for duplicates, or undo a library change. Rekordbox playlists are later created from these folders.
---

# DJ library

The library lives in `DJ_TRACKS_ROOT` (default `~/Documents/DJ Tracks`; `djhub status` prints the folder in use). All file work goes through the DJ Hub app (this project), whose `djhub` command does all the library work:

```sh
uv run --project backend djhub <command>
```

Applied changes are stored as batches in the DJ Hub database, so they also show (and can be undone) on the app's History page. The user can do the same work in the web app (`make start` in the project folder, then http://127.0.0.1:8000). To find new songs for a genre folder, use the `dj-discover` skill.

## Layout and rules

```
DJ Tracks/
  00 Inbox/                      chosen downloads, waiting for a genre
  00 Rejected/<Artist - Title>/  download versions not chosen, kept for a final check
  Genres/<genre>/                every song lives in exactly ONE genre folder
  Sessions/<session>/            a session (copies), e.g. "Sessions/New Year Party 2026"
```

Download folders (`SOURCES`): `~/.local/share/nicotine/downloads` and `~/Downloads`.

- A song's genre copy is its safe copy. Session copies are extras.
- Into a genre: **move** from `00 Inbox`. Use **copy** when the source is a session folder, so the session stays complete.
- Into a session: **copy**, normally from the song's genre folder. The plan target is `Sessions/<name>` (`"to": "Sessions/New Year Party 2026"`); a new name creates a new session folder inside `Sessions/`. A bare name is refused.
- Any other top-level folder, or a file directly in `Sessions/`, shows as **Unsorted** in `status`: move it into the right place.
- Changing genre: **move** from the old genre folder to the new one.
- `00 Rejected` is not part of the library: `status`, `scan` and `dupes` ignore it.
- The script refuses anything that would leave a song with no genre or with two genres, and never deletes: `remove` and `undo` send files to the Trash.
- Never edit audio. Tags and names change only in the batches below (always previewed first, and undo restores the old values): `intake` writes artist and title tags (and fills an empty album or year), `fix-tags` fills missing artist and title tags from the file name (with `--genre`, also sets the genre tag to the genre folder name), `rename-files` (or the app's "Rename to tags" and name edits) renames songs to `Artist - Title.mp3` from their tags, every copy alike, and `retag` corrects the artist or title tag and renames every copy to match. Moving a song out of `00 Inbox` also names it from its tags. Do not rename or retag any other way, except renaming a genre folder itself when the user asks (rename the directory, then rescan). Genre folders are by music genre, never by language (exceptions are in `PROFILES.md`). Rekordbox finds tracks by file path, so after Rekordbox has imported a file, moving or renaming it makes it show as missing. Mention this when the user changes the genre of, or removes, a single song they may have already imported; not when they ask to reorganize or rename folders, because they know.
- Read the library notes in `PROFILES.md`, if the file exists.

## Genres

The genre list is the folders under `Genres/` (run `status` to see them). Do not invent a new genre folder without asking.

`scan` gives each song a `suggested_genre` (`{"folder", "reason"}` or null) when the library is sure: the folder where the artist's other songs are, the folder Discover found the song for, where most songs of the Spotify playlist that wants it are, or where its Deezer related artists are (only answers already fetched; the app's Inbox button asks Deezer). Start from it and check it against the track; when it is null, choose yourself.

Choose by artist and track, using your music knowledge, the `genre_tag` (often generic or wrong, so only a hint) and the project profiles in `PROFILES.md` (if it exists). When a song fits two genres, pick the one where the user would look for it first. Put uncertain picks in a separate "please check" list instead of guessing quietly.

## Commands

| Command | What it does |
| --- | --- |
| `status` | Count per folder, songs with no genre, songs in two genres |
| `scan [FOLDER]` | JSON of songs to sort: by default every song with no genre; with FOLDER (e.g. `"00 Inbox"`), the songs in that folder; each with a `suggested_genre` |
| `find WORDS...` | Every copy of songs matching artist/title/filename words |
| `apply PLAN.json [--apply]` | Run a plan of copies, moves and session removals |
| `remove PATH... [--apply]` | Send copies to the Trash (files or folders, relative to the library) |
| `retag PLAN.json [--apply]` | Correct artist/title tags: `[{"source": "Genres/X/a.mp3", "artist": "...", "title": "..."}]`, a missing key keeps that tag; every copy of the song is edited and renamed to `Artist - Title.mp3` |
| `rename-files [PATH...] [--apply]` | Rename songs to `Artist - Title.mp3` from their tags, every copy alike (files or folders; default: all of Genres and Sessions). A song whose name is taken by another file is skipped and listed |
| `intake PICKS.json [--apply]` | Move reviewed downloads: the kept version to `00 Inbox`, the others to `00 Rejected/<song>` (format below) |
| `fix-tags [--genre] [--apply]` | Fill missing artist/title tags from file names; with `--genre`, also set the genre tag to the genre folder (rewrites most files) |
| `intake-decided [--apply]` | Same, for the songs the user decided on the app's Downloads page |
| `review` | Measure and group the downloads (read-only); results show on the Downloads page |
| `history` | Recent batches with their IDs |
| `undo [--batch ID] [--apply]` | Revert the last applied change, or a given batch (its number from `history`) |
| `dupes` | Same file under two names, and same artist+title in different files |
| `analyze PATH...` | Loudness analysis of files or folders (read-only); results show on the Analysis page |
| `refresh-playlists` | Read the Spotify playlists and match them against the library (calls Spotify: ask first) |
| `scan-library` | Update the app's view of the library after files changed outside the app |

Plan file format (write it to the session scratchpad, not the library):

```json
[
  {"source": "00 Inbox/Boy Harsher - Pain.mp3", "to": "Genres/Post-Punk", "action": "move"},
  {"source": "00 Inbox/Boy Harsher - Pain.mp3", "to": "Sessions/New Year Party 2026", "action": "copy"}
]
```

To swap songs in a session in one batch (one undo), add `{"source": "Sessions/<name>/<file>", "action": "remove"}` items, listed before the copies. They send that session copy to the Trash; a song's only copy is refused.

`source` is always the song's path when the plan starts; the script follows a move made earlier in the same plan.

For an Inbox song already in the library, a move item can carry `"replace": true` (the old genre copy goes to the Trash and the Inbox file takes its place in that genre folder; session copies can follow in the same plan) or `"discard": true` (the Inbox file goes to `00 Rejected/<Artist - Title>`; give it no genre or session items).

Picks file format for `intake` (`djhub intake-decided` builds this from the Downloads page, so write it by hand only when asked):

```json
[
  {"song": "Boy Harsher - Pain", "keep": "/abs/path/in/downloads.mp3", "reject": ["/abs/other/version.mp3"],
   "artist": "Boy Harsher", "title": "Pain"}
]
```

`keep` is `null` to reject every version. Paths must be inside a download folder. `artist` and `title` (optional) rename the kept file and write its tags. A song with any problem is skipped as a whole.

## Workflow

Every change has two steps:

1. Run without `--apply` (a dry run) and show the user a short summary: songs per target folder, any skips, and any PROBLEM lines explained in plain words. For long plans, group by folder instead of listing every file.
2. Run again with `--apply` only after the user approves. Report the batch ID and that `undo` can revert it.

Typical tasks:

- **Review downloads:**
  1. Run `djhub review` (read-only; new files are measured, earlier ones come from the cache). Report files, songs, identical copies, likely transcodes, songs already in the library and songs wanted by a playlist.
  2. The user opens the Downloads page in DJ Hub, listens, and picks Keep / Reject all / Later per song. They can apply the move there themselves.
  3. If they ask you to do it: run `intake-decided` as a dry run and summarize: songs to the Inbox, versions to Rejected, NOTE lines (already in the library or a possible upgrade) and PROBLEM lines. Apply after approval.
  4. Then sort the Inbox (below). For a "possible upgrade", ask whether to replace the old genre copy (`"replace": true`) or discard the new file (`"discard": true`); remember that Rekordbox will lose the old path.
  5. Final check: when the user is happy, `remove "00 Rejected"` (or one song folder) sends the rejected versions to the Trash.
- **Sort the inbox:** `scan "00 Inbox"`, propose a genre per song (table: artist, title, proposed genre, unsure marker), let the user adjust, write the plan, dry run, apply.
- **Add to a session:** `find` the songs, then a plan that copies each song from its genre folder into the session folder. If a song has no genre yet, sort it first.
- **Remove from a session:** `remove "Sessions/<session>/<file>"`, or `remove` items in a plan when songs are added too. The user can also do both on the app's Sessions page.
- **Where is a song:** `find`.
- **Fix file names:** `rename-files` as a dry run; check the new names for bad tags (junk text, wrong spelling, artist repeated in the title), fix those first with `retag` (Spotify spelling), then dry-run `rename-files` again and apply after approval.
- **Library check:** `status` and `dupes`. Duplicates are only reported; ask the user which copy to keep, then use `remove`.

After applying, remind the user once how to update Rekordbox: drag the folder from Finder onto **Playlists** to create a playlist named after it, or drag the new files into the existing playlist.

## Testing

To try commands without touching the real library or database, set `DJ_TRACKS_ROOT`, `DJ_TRASH`, `DJ_SOURCES` and `DJ_HUB_DB` to paths in the scratchpad.
