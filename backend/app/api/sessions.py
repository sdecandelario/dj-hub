"""Session folders."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..services import sessions
from . import get_session

router = APIRouter()


class TargetBody(BaseModel):
    minutes: int | None = Field(None, ge=1, le=6000)


@router.get("/sessions")
def overview(session=Depends(get_session, scope="function")):
    return sessions.overview(session)


@router.get("/sessions/{name}")
def detail(name: str, session=Depends(get_session, scope="function")):
    return sessions.detail(session, name)


@router.get("/sessions/{name}/candidates")
def candidates(name: str, source: str = "", q: str = "", session=Depends(get_session, scope="function")):
    return sessions.candidates(session, name, source=source, q=q)


@router.put("/sessions/{name}/target")
def target(name: str, body: TargetBody, session=Depends(get_session, scope="function")):
    sessions.set_target(session, name, body.minutes)
    return {"ok": True}
