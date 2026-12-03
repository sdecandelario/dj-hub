# AGENTS.md

Instructions for coding agents working in this repository. "The user" is the maintainer, who runs the app on their own Mac.

## The project

DJ Hub is a local macOS app that manages a DJ library: Spotify playlists, downloads review, new-song discovery, loudness analysis and previewed, undoable file changes. `README.md` describes what it does and how to set it up. It is public and open source (GPL-3.0-or-later), built for one user, never deployed, with no support promise.

What follows from that:

- **The code is free to change.** Prefer the simplest, cleanest design, and refactor, rename and restructure when it makes the code better. No compatibility shims, deprecated paths, old formats or "just in case" options. Delete dead code and unused features.
- **The app database is disposable.** Schema changes may be breaking, migrations may be squashed, and the database may be deleted and rebuilt (scan the library and refresh the playlists). It needs no backups.
- **The music is not.** The library folder (`DJ_TRACKS_ROOT`, default `~/Documents/DJ Tracks`) is irreplaceable. The rules under "The music library" always apply.
- **The repository is public.** Never put secrets, personal data, library content or anything from `PROFILES.md` in tracked files, commits or pull requests.

Write all documentation, identifiers, comments, filenames, schema fields, CLI messages and UI text in English. Preserve original track titles, artist names, source paths and historical provenance verbatim.

## The music library

### Changing files

- Change library files only through batches (`backend/app/services/library.py`): plan, show the user every change, apply after they approve. Every applied batch can be undone.
- The one exception is renaming a genre folder when the user asks: rename the directory, then run `djhub scan-library`. Run it too after the user changes the library in Finder.
- Analysis only reads. Never modify audio data.

### Tags and file names

Only these batches change tags or names. Undo restores the old values.

1. **Intake** (a kept download moves to `00 Inbox`): writes the artist and title ID3 tags, names the file from them, and fills an empty album or year from another version of the song.
2. **Fix tags** (`djhub fix-tags`, or the Library page): fills missing artist and title tags from the file name and, only when asked, sets the genre tag to the genre folder name.
3. **Rename** (`djhub rename-files`, "Rename to tags" or a name edit on the Library page): names songs `Artist - Title.mp3` from their tags, leaving a plain remaster label out of the name. A name edit writes the new tags first.
4. **Retag** (`djhub retag PLAN.json`): corrects the artist or title tag of a song (spelling, junk text) and renames it to match.

For rename and retag, every copy of a song in Genres and Sessions gets the same tags and name, and a song whose new name is taken by another file is skipped. Moving a song out of `00 Inbox` also names it from its tags, so file names always follow the tags. Artist and title tags use Spotify's spelling.

### Removing songs

- Nothing is deleted: removals go to the Trash.
- `djhub remove` is for copies, such as a session copy or the rejected versions. It refuses a song's only genre copy.
- Deleting a whole song is the user's action, never the agent's: the **Delete** button on the Library page lists the song and every copy in Genres, Sessions and the Inbox, and moves them to the Trash after approval. If the user asks to remove a song for good, point them to that button, or they delete it in Finder and you rescan.

### Genre folders

- Organize by music genre, never by language. Exceptions are listed in `PROFILES.md`.
- Keep folders broad: a few folders of songs that play well together, not one per micro-genre. Merge similar styles rather than adding a folder, and do not propose a new one for a handful of songs without asking.
- A folder name says what is inside in plain words, for example `Electro & Eurodance` or `House & French Touch`.

### Rekordbox

DJ Hub never changes Rekordbox: its Rekordbox page only reads the export logs (`DJ_REKORDBOX_DIR`, default `~/Documents/rekordbox`) and the batch history. But Rekordbox finds tracks by file path, so moving or renaming files affects it. Mention that a track will show as missing when the user changes or removes a single song they may have already imported. Do not warn when they ask to reorganize or rename folders: they know.

## DJ projects

`PROFILES.md` (git-ignored, template in `PROFILES.example.md`) describes the user's DJ projects, their sound, reference playlists and library notes. Read it before suggesting tracks, reviewing a playlist or sorting songs, say which project(s) each track fits, and say when it fits none. If the file does not exist, skip the project fit.

## Working on the code

### Layout

- `backend/app/core`: file, tag and matching logic. Keep it free of database and web code.
- `backend/app/integrations`: the Spotify, Last.fm and Soulseek clients (network, login file, environment variables).
- `backend/app/services`: use cases. `backend/app/api`: HTTP routes.
- `backend/app/cli.py`: the `djhub` command.
- `frontend/src/pages`: one file per page.
- `.claude/skills/` (`dj-library`, `dj-discover`): Claude Code skills that drive `djhub`. They live only there, so change a skill in the same commit as the command it calls.

### Checks and database

- `make lint` (ruff, oxlint, knip) and `make test` (pytest, frontend type check and build).
- Tests use temporary folders and databases (`backend/tests/conftest.py`). Never point tests, or any trial run, at the real library or database.
- The database is `data/dj-hub.db` (override with `DJ_HUB_DB`). Schema changes need an Alembic migration: `make migration m="..."`. Migrations run with foreign keys off (`backend/app/migrations/env.py`).

### Permissions

Safe to run without asking: `make test`, `make lint`, `uv run --project backend pytest`, `npm --prefix frontend run build`.

Ask first:

- Applying a batch to the real library (`djhub ... --apply`, `POST /api/batches/{id}/apply`).
- Refreshing Spotify playlists: it calls Spotify and rewrites the stored playlists.
- `djhub soulseek` or the Download button: it logs in to Soulseek, downloads into `<first download folder>/Soulseek` and shares the library's `Genres` folder (read-only) while connected. It does not change the library; downloads go through the normal review and intake.

`djhub discover` needs no approval: it changes no files, though it calls Last.fm and stores the candidates. Candidates come only from its output; the agent's part is reviewing how they fit.

### Secrets

Never read or print `.env`, `data/spotify_token.json`, `~/.zprofile` or `~/.zshrc`. `.env` (git-ignored, template in `.env.dist`) holds the Spotify keys, the Last.fm key and the Soulseek login.

### Pull requests

- Changes reach `main` through a pull request: push the branch, `gh pr create --base main`, then `gh pr merge --squash --auto`.
- CI (`.github/workflows/ci.yml`) runs the lint and test checks as four jobs: backend lint, backend tests, frontend lint, frontend build.
- A ruleset on `main` requires a pull request, those four checks and a squash merge, and blocks force pushes and deletion. Repository admins can bypass it; agents do not. Merged branches are deleted automatically.
- CI actions are pinned to commit SHAs; Dependabot bumps them weekly.
