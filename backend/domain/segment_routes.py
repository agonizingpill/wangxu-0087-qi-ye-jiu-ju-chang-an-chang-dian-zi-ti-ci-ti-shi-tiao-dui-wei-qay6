"""Expose out-of-order replay segment retransmission for one rehearsal trace."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import cues, segments

router = APIRouter(tags=["Replay segment retransmission"])


@router.post("/stage-runs/{code}/cues/{cue_code}/{revision}/replay-segments", status_code=202)
def upload_segment(code: str, cue_code: str, revision: int,
                   form: segments.SegmentForm, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return segments.upload(conn, code, cue_code, revision, form, actor["username"])


@router.get("/stage-runs/{code}/cues/{cue_code}/{revision}/replay-segments/{replay_ref}")
def segment_status(code: str, cue_code: str, revision: int, replay_ref: str,
                   _actor=Depends(allow())):
    with transaction() as conn:
        key = (code, cue_code, revision, replay_ref)
        entry = segments.stream(conn, key)
        reference = cues.cue(conn, code, cue_code, revision)["reference_marks"]
        return segments.status_payload(conn, key, reference)
