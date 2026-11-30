"""Expose stage-side cue edits and separate actor-side observation."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import cues
from domain.rosters import Ref

router = APIRouter(tags=["Versioned cue strips"])


@router.post("/stage-runs/{code}/cues/{cue_code}", status_code=201)
def edit(code: str, cue_code: Ref, form: cues.CueForm, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return cues.revise(conn, code, cue_code, form, actor["username"])


@router.get("/stage-runs/{code}/cues/{cue_code}/{revision}")
def sheet(code: str, cue_code: str, revision: int, _actor=Depends(allow())):
    with transaction() as conn:
        return cues.cue(conn, code, cue_code, revision)


@router.post("/stage-runs/{code}/cues/{cue_code}/{revision}/replays", status_code=201)
def certify_capture(code: str, cue_code: str, revision: int, form: cues.ReplayForm, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return cues.capture(conn, code, cue_code, revision, form, actor["username"])


@router.get("/replays/{code}")
def inspect(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return cues.replay(conn, code)
