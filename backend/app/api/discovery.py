"""New-song candidates found by discovery: list them and mark wanted / dismissed."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..services import discovery
from . import get_session

router = APIRouter()


class StatusBody(BaseModel):
    ids: list[int]
    status: str


@router.get("/candidates/folders")
def folders(session=Depends(get_session, scope="function")):
    return discovery.folder_names(session)


@router.get("/candidates")
def candidates(status: str | None = None, folder: str | None = None, session=Depends(get_session, scope="function")):
    return discovery.list_candidates(session, status=status, folder=folder)


@router.put("/candidates/status")
def set_status(body: StatusBody, session=Depends(get_session, scope="function")):
    try:
        rows = discovery.set_status(session, body.ids, body.status)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except KeyError as exc:
        raise HTTPException(404, str(exc.args[0]))
    return {"changed": len(rows)}
