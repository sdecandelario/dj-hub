"""Spotify playlists, their match against the library, the Spotify login."""
import html
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from ..config import get_config
from ..integrations import spotify
from ..jobs import runner
from ..models import Playlist
from ..services import playlists
from . import get_session

router = APIRouter()
_login_states = {}   # state -> time asked, oldest dropped first (a login must finish within minutes)
MAX_LOGIN_STATES = 20
LOGIN_STATE_SECONDS = 600


class PlaylistBody(BaseModel):
    value: str
    project: str = ""


class PlaylistPatch(BaseModel):
    project: str | None = None
    tracked: bool | None = None
    position: int | None = Field(None, ge=0)


@router.get("/playlists")
def overview(session=Depends(get_session, scope="function")):
    return playlists.overview(session)


@router.get("/playlists/tracks")
def tracks(playlist: str | None = None, session=Depends(get_session, scope="function")):
    return playlists.tracks(session, playlist if playlist and playlist != "all" else None)


class VerdictBody(BaseModel):
    verdict: Literal["same", "different", ""]


@router.put("/playlists/tracks/{spotify_id}/verdict")
def verdict(spotify_id: str, body: VerdictBody, session=Depends(get_session, scope="function")):
    try:
        playlists.set_verdict(session, spotify_id, body.verdict)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True}


@router.post("/playlists")
def add(body: PlaylistBody, session=Depends(get_session, scope="function")):
    try:
        row = playlists.add_playlist(session, body.value, body.project)
    except (ValueError, KeyError) as exc:
        raise HTTPException(400, str(exc))
    except (OSError, RuntimeError) as exc:   # Spotify refused or is down; OSError covers URLError and timeouts
        raise HTTPException(502, f"Could not read the playlist from Spotify: {exc}")
    session.commit()
    return {"id": row.id, "job": runner.submit("match_playlists")}


@router.patch("/playlists/{playlist_id}")
def patch(playlist_id: str, body: PlaylistPatch, session=Depends(get_session, scope="function")):
    row = session.get(Playlist, playlist_id)
    if row is None:
        raise HTTPException(404, "Playlist not found")
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(row, key, value)
    return {"ok": True}


@router.delete("/playlists/{playlist_id}")
def remove(playlist_id: str, session=Depends(get_session, scope="function")):
    row = session.get(Playlist, playlist_id)
    if row is None:
        raise HTTPException(404, "Playlist not found")
    session.delete(row)
    return {"ok": True}


# --- Spotify login --------------------------------------------------------------------


@router.get("/spotify/status")
def spotify_status():
    client_id, client_secret = spotify.app_keys()
    return {"keys": bool(client_id and client_secret), "logged_in": spotify.has_saved_login(),
            "redirect_uri": spotify.APP_REDIRECT_URI}


@router.get("/spotify/login")
def spotify_login():
    client_id, client_secret = spotify.app_keys()
    if not (client_id and client_secret):
        raise HTTPException(400, "Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET before starting the app")
    state = secrets.token_urlsafe(16)
    _login_states[state] = time.monotonic()
    while len(_login_states) > MAX_LOGIN_STATES:
        _login_states.pop(next(iter(_login_states)))
    return RedirectResponse(spotify.authorize_url(client_id, state, spotify.APP_REDIRECT_URI))


@router.get("/spotify/callback")
def spotify_callback(state: str = "", code: str | None = None, error: str | None = None):
    asked = _login_states.pop(state, None)
    if asked is None or time.monotonic() - asked > LOGIN_STATE_SECONDS:
        raise HTTPException(404, "Unknown or expired login")
    if not code:
        return HTMLResponse(f"<p>Spotify login failed ({html.escape(str(error))}). You can close this tab.</p>", status_code=400)
    try:
        spotify.exchange_code(code, spotify.APP_REDIRECT_URI)
    except (spotify.SpotifyLoginError, OSError, ValueError, KeyError) as exc:
        return HTMLResponse(f"<p>Spotify login failed ({type(exc).__name__}). You can close this tab.</p>",
                            status_code=400)
    return RedirectResponse(get_config().frontend_url.rstrip("/") + "/settings?spotify=connected")
