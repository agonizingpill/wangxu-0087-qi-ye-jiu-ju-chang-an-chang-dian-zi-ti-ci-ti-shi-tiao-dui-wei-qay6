"""Accept retransmitted replay segments and finalize the reassembled trace."""
from types import SimpleNamespace

from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import cues, segmenting
from domain.cues import Marker
from domain.rosters import Ref

STREAM_KEY = "run_code=%s AND cue_code=%s AND revision=%s AND replay_ref=%s"


class SegmentForm(BaseModel):
    code: Ref
    screen_code: Ref
    crew_window: Ref
    position_ref: Ref
    replay_ref: Ref
    dark_replay: bool
    segment_no: int = Field(ge=1, le=100)
    total_segments: int | None = Field(default=None, ge=1, le=100)
    marks: list[Marker] = Field(min_length=1, max_length=30)


def stream(conn, key, *, lock=False):
    row = conn.execute(
        "SELECT * FROM replay_segment_streams WHERE " + STREAM_KEY + (" FOR UPDATE" if lock else ""),
        key,
    ).fetchone()
    if row is None:
        raise DomainError(404, "Replay segment stream not found")
    return row


def list_segments(conn, key):
    return conn.execute(
        "SELECT segment_no, marks, content_hash FROM replay_segments WHERE "
        + STREAM_KEY + " ORDER BY segment_no",
        key,
    ).fetchall()


def status_payload(conn, key, reference_marks=None):
    entry = stream(conn, key)
    segments = list_segments(conn, key)
    received = [row["segment_no"] for row in segments]
    head = segmenting.continuous_prefix(received)
    total = entry["total_segments"]
    complete = segmenting.is_complete(received, total)
    provisional = None
    if reference_marks is not None and head:
        provisional = segmenting.provisional_estimate(reference_marks, segments)
    return {
        "code": entry["code"],
        "replay_ref": entry["replay_ref"],
        "total_segments": total,
        "received_segments": received,
        "continuous_prefix_segments": head,
        "complete": complete,
        "provisional": provisional,
        "finalized_replay_code": entry["finalized_replay_code"],
    }


def _create_stream(conn, code, cue_code, revision, form, actor, total):
    conn.execute(
        "INSERT INTO replay_segment_streams(run_code,cue_code,revision,replay_ref,code,"
        "screen_code,window_code,position_ref,total_segments,created_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (code, cue_code, revision, form.replay_ref, form.code, form.screen_code,
         form.crew_window, form.position_ref, total, actor),
    )


def upload(conn, code, cue_code, revision, form, actor):
    key = (code, cue_code, revision, form.replay_ref)
    marks = cues.encoded(form.marks)
    digest = segmenting.content_digest(marks)
    total = segmenting.merge_total(None, form.total_segments, form.segment_no)

    entry = conn.execute(
        "SELECT * FROM replay_segment_streams WHERE " + STREAM_KEY + " FOR UPDATE", key
    ).fetchone()
    if entry is None:
        # Business rules are checked before any fragment of the replay is retained.
        _qualify(conn, code, cue_code, revision, form, actor)
        _create_stream(conn, code, cue_code, revision, form, actor, total)
        entry = stream(conn, key, lock=True)
    else:
        total = segmenting.merge_total(entry["total_segments"], form.total_segments, form.segment_no)
        _check_stream_matches(entry, form)

    if total is not None and form.segment_no > total:
        raise DomainError(422, "Segment number exceeds the announced total")

    stored = conn.execute(
        "SELECT content_hash FROM replay_segments WHERE " + STREAM_KEY + " AND segment_no=%s",
        key + (form.segment_no,),
    ).fetchone()
    if stored is not None:
        # Original-fragment retries are never counted twice; a changed payload is refused,
        # whether or not the stream has already been finalized.
        outcome = segmenting.reconcile_retry(stored["content_hash"], digest)
        if entry["finalized_replay_code"] is not None:
            return _final_payload(conn, key, form.segment_no, outcome)
    else:
        if entry["finalized_replay_code"] is not None:
            raise DomainError(409, "Replay segment stream is already finalized")
        outcome = "accepted"
        conn.execute(
            "INSERT INTO replay_segments(run_code,cue_code,revision,replay_ref,segment_no,marks,content_hash) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            key + (form.segment_no, Jsonb(marks), digest),
        )
        if total != entry["total_segments"]:
            conn.execute(
                "UPDATE replay_segment_streams SET total_segments=%s WHERE " + STREAM_KEY,
                (total,) + key,
            )
            entry["total_segments"] = total

    reference = cues.cue(conn, code, cue_code, revision)["reference_marks"]
    payload = status_payload(conn, key, reference)
    payload["segment_no"] = form.segment_no
    payload["outcome"] = outcome
    if payload["complete"] and entry["finalized_replay_code"] is None:
        payload = _finalize(conn, key, entry, actor, payload)
    return payload


def _final_payload(conn, key, segment_no, outcome):
    payload = status_payload(conn, key)
    payload["segment_no"] = segment_no
    payload["outcome"] = outcome
    return payload


def _finalize(conn, key, entry, actor, payload):
    # Re-validate cue revision, display and crew window against current state so the
    # formal result is exactly what a one-shot capture would produce now.
    _qualify(conn, *key[:3], _form_view(entry), actor)
    segments = list_segments(conn, key)
    assembled = segmenting.assemble(segments)
    if not 5 <= len(assembled) <= 30:
        raise DomainError(422, "Reassembled replay needs between 5 and 30 marks")
    replay_form = cues.ReplayForm(
        code=entry["code"],
        screen_code=entry["screen_code"],
        crew_window=entry["window_code"],
        position_ref=entry["position_ref"],
        replay_ref=entry["replay_ref"],
        dark_replay=True,
        marks=[Marker(**mark) for mark in assembled],
    )
    event = cues.store_replay(conn, *key[:3], replay_form, actor, cues.encoded(replay_form.marks))
    conn.execute(
        "UPDATE replay_segment_streams SET finalized_replay_code=%s WHERE " + STREAM_KEY,
        (event["code"],) + key,
    )
    payload["finalized_replay_code"] = event["code"]
    payload["replay"] = event
    return payload


def _form_view(entry):
    return SimpleNamespace(
        screen_code=entry["screen_code"],
        crew_window=entry["window_code"],
        position_ref=entry["position_ref"],
        dark_replay=True,
    )


def _qualify(conn, code, cue_code, revision, form, actor):
    """Reuse cue/display/window validation without ReplayForm's full-trace length rule."""
    entry = cues.current(conn, code, cue_code, revision)
    target = cues.verify_display(conn, code, entry["character_code"], form.screen_code)
    cues.active(conn, form.crew_window, code, actor)
    if target["position_ref"] != form.position_ref or not form.dark_replay:
        raise DomainError(409, "Same physical position and actual dark rehearsal are required")


def _check_stream_matches(entry, form):
    if (entry["code"], entry["screen_code"], entry["window_code"], entry["position_ref"]) != (
        form.code, form.screen_code, form.crew_window, form.position_ref
    ) or not form.dark_replay:
        raise DomainError(409, "Segments must keep the same screen, window, position and dark rehearsal")
