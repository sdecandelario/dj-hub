# DJ Hub

One local app for the DJ library (by default `~/Documents/DJ Tracks`, set `DJ_TRACKS_ROOT` for another folder): Spotify playlists against the library, downloads review, new-song discovery, loudness analysis and every file change (always previewed, undoable).

- **Playlists**: which tracks of your Spotify playlists are missing, need a check (other version, similar title), or are already in the library. Each track shows the DJ project you tagged its playlist with, and whether a matching download is waiting.
- **Downloads**: measures new files in the Nicotine and `~/Downloads` folders, groups the versions of each song, flags transcodes, decode errors, other edits, compilations and copies turned far down (4 LU or more quieter than another version), and suggests the best one. You listen, pick, and move: the kept version goes to `00 Inbox`, the others to `00 Rejected/<song>`.
- **Discover**: new songs for a genre folder. Last.fm finds artists similar to the ones you already have there, ranks them by how many of your artists point to them, and lists their top tracks you do not own. Mark each one Want or Dismiss (dismissed songs never come back). Songs already in one of your Spotify playlists are flagged. Nothing here changes your files.
- **Library**: browse Inbox, Rejected, genres and sessions; select a song to play it, see its copies, playlists and loudness history; set its genre, add it to a session, send it to the Trash. Sort the whole Inbox in one go: each song's genre comes pre-filled when the library is sure (the folder of the artist's other songs, the folder Discover found it for, where most of the Spotify playlist that wants it lives, or, after "Suggest with Last.fm", where its similar artists are); check it, change it, then Sort (an Inbox song already in the library is flagged: replace the old genre copy, or discard the new file to `00 Rejected`), fix missing tags, rename Inbox files (artist and title), and rename selected songs to `Artist - Title` from their tags.
- **Analysis**: loudness runs (LUFS, true peak, LRA), compared with a reference run. Start a run from the Library (selected songs, a folder or the whole library); the Analysis page shows the runs and results. Every run is kept.
- **Rekordbox**: the tracks Rekordbox's export logs say are missing, and where each file is now (moved by a batch, replaced, or found by name). Read only.
- **History**: every job and every file change. Applied changes can be undone.

It runs natively on the Mac (no Docker): it needs direct access to the music folders, the Trash and Finder.

This is a personal tool, published so others can read, fork and adapt it. It is built for one DJ's workflow: **macOS only**, one user, MP3-oriented, with a fixed library layout. There is no support promise, and anything (including the database schema) may change without a migration path.

## Setup

You need [Homebrew](https://brew.sh), `uv` (it installs Python 3.12 or newer), Node (tested with 26) and `ffmpeg`.

```sh
brew install uv node ffmpeg
mkdir -p ~/Documents/"DJ Tracks"/{"00 Inbox",Genres,Sessions}
make setup
make start              # http://127.0.0.1:8000
```

The library folder (`DJ_TRACKS_ROOT`) must exist, with this layout:

```
DJ Tracks/
  00 Inbox/              chosen downloads, waiting for a genre
  00 Rejected/           download versions not chosen (created when needed)
  Genres/<genre>/        every song lives in exactly one genre folder; create the genres you want
  Sessions/<session>/    copies of songs for a session
```

Try it on a copy of your music first: it moves and renames files (always previewed, and undoable). Spotify, Last.fm and Soulseek are each optional and set up below.

`make dev` runs the API with auto-reload and the Vite dev server (http://127.0.0.1:5173).

## Spotify

Playlists are read through the Spotify Web API, which needs a login:

1. Create an app at https://developer.spotify.com/dashboard and add the redirect URI `http://127.0.0.1:8000/api/spotify/callback`. To also log in from the terminal (`djhub refresh-playlists` without a saved login), add `http://127.0.0.1:8888/callback`.
2. Copy `.env.dist` to `.env` (git-ignored) and fill in `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET`.
3. Settings → **Connect Spotify**. The login is saved in `data/spotify_token.json` (git-ignored, readable only by you).

## Last.fm

Discover needs a free Last.fm API key (https://www.last.fm/api/account/create; the callback URL can stay empty). Put it in `.env` as `LASTFM_API_KEY`. The key is never printed.

## Soulseek

Optional. Put `SOULSEEK_USERNAME` and `SOULSEEK_PASSWORD` in `.env` (logging in with a new username creates the account).

**While a download runs, your whole `Genres` folder is shared (read-only) with other Soulseek users.** You are responsible for what you download and share: follow the copyright law where you live and the Soulseek rules.

## Safety

- Audio data and Rekordbox are never modified, and measuring only reads. Tags and names change only in previewed batches (all undoable): moving a kept download to `00 Inbox` writes its artist and title tags, "Fix tags" fills missing artist/title tags (and, if you ask, the genre tag), songs are named `Artist - Title.mp3` from their tags (`rename-files`, every copy alike, and on every move out of `00 Inbox`), and `retag` corrects the artist or title tag and renames every copy to match.
- Every file change is planned first and shown for confirmation. Nothing is deleted: removals go to the Trash. Each applied change is a batch you can undo from History.
- A song keeps exactly one genre folder; sessions hold copies.
- If files change between the preview and Apply, nothing is done and you are asked to preview again.
- Files a running Soulseek download is still writing are left out of the download review until they finish.
- Rekordbox finds tracks by path: after moving a song Rekordbox already imported, re-link it there.

## Command line

From the project folder:

```sh
uv run --project backend djhub status
uv run --project backend djhub apply plan.json            # dry run
uv run --project backend djhub apply plan.json --apply
uv run --project backend djhub undo --apply
```

The skills in `.claude/skills/` (`dj-library`, `dj-discover`) let [Claude Code](https://claude.com/claude-code) use the same commands. They are optional: the web app and `djhub` work without them. Copy `PROFILES.example.md` to `PROFILES.md` (git-ignored) to tell the skills about your DJ projects.

- **Soulseek**: the Download button on a Discover or Playlists row, or "Download selected" for several ticked songs (or `djhub soulseek "Artist Title" ...`), searches Soulseek in one session for MP3 files of 320 kbps or better and downloads up to 10 versions of each song into the `Soulseek` folder inside the first download folder, so the Downloads page can pick the best one. It connects only while it runs, and shares `Genres` (read-only) meanwhile. Minimum bitrate and versions per song are in Settings.

Other commands: `scan`, `find`, `remove`, `fix-tags`, `retag`, `rename-files`, `intake`, `intake-decided`, `dupes`, `history`, `review`, `analyze`, `refresh-playlists`, `scan-library`, and for new music `discover`, `candidates`, `mark`, `soulseek`.

## Configuration

Secrets live in `.env` (copy `.env.dist`); the app and `djhub` read it at start, and a variable set in the shell wins. The other variables are optional and can go in `.env` too:

| Variable | Default |
| --- | --- |
| `DJ_TRACKS_ROOT` | `~/Documents/DJ Tracks` |
| `DJ_TRASH` | `~/.Trash` |
| `DJ_SOURCES` | Nicotine downloads and `~/Downloads` (or set them in Settings) |
| `DJ_REKORDBOX_DIR` | `~/Documents/rekordbox` (Rekordbox export logs, read only) |
| `DJ_HUB_DB` | `data/dj-hub.db` in the project (git-ignored) |
| `DJ_HUB_FRONTEND` | Where the app sends you after the Spotify login (set by `make dev` to the Vite server) |

## Development

```sh
make test               # backend tests (temporary folders, real ffmpeg) + frontend type check and build
make lint               # ruff (backend), oxlint and knip (frontend: unused files, exports, dependencies)
make migration m="..."  # after changing backend/app/models.py
```

- `backend/app/core`: tags, names, audio, library rules, download ranking and matching (no database or web code).
- `backend/app/integrations`: the Spotify, Last.fm and Soulseek clients (network, login file, env vars).
- `backend/app/services`: use cases (library batches, analysis, downloads review, playlists).
- `backend/app/api`: HTTP routes under `/api`. `backend/app/jobs.py`: background jobs with progress.
- `frontend/src/pages`: one file per page.

## License

[GPL-3.0-or-later](LICENSE). Copyright (C) 2026 sdecandelario. The Soulseek client (`aioslsk`) and the tag library (`mutagen`) it builds on are GPL too.
