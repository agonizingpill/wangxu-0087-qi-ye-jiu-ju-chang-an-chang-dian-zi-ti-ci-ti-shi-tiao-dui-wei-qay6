"""Bind in-window rehearsal evidence to exactly one independent cue approval."""
from hashlib import sha256
import json

from pydantic import BaseModel
from psycopg.types.json import Jsonb

from core.errors import DomainError
from core.jobs import enqueue
from domain.alignment import warp
from domain.cues import current, replay, verify_display
from domain.rosters import Ref, active, run


class Approval(BaseModel):
    replay_code: Ref
    certificate_ref: Ref


def result(conn, code, *, required=True):
    row = conn.execute("SELECT * FROM alignment_results WHERE replay_code=%s", (code,)).fetchone()
    if required and row is None:
        raise DomainError(409, "Replay alignment is required")
    return row


def current_replay(conn, code):
    event = replay(conn, code)
    cue = current(conn, event["run_code"], event["cue_code"], event["revision"])
    verify_display(conn, event["run_code"], cue["character_code"], event["screen_code"])
    return event, cue


def queue(conn, code):
    current_replay(conn, code)
    return enqueue(conn, "align_cue", {"code": code})


def calculate(conn, code):
    event, cue = current_replay(conn, code)
    stored = result(conn, code, required=False)
    if stored:
        return stored
    model = warp(cue["reference_marks"], event["observed_marks"])
    digest = sha256(json.dumps(cue["reference_marks"], sort_keys=True).encode()).hexdigest()
    return conn.execute("INSERT INTO alignment_results VALUES (%s,%s,%s) RETURNING *",
                        (code, Jsonb(model), digest)).fetchone()


def read(conn, code, cue_code, revision):
    row = conn.execute("SELECT * FROM accepted_cues WHERE run_code=%s AND cue_code=%s AND revision=%s",
                       (code, cue_code, revision)).fetchone()
    if row is None:
        raise DomainError(404, "This cue revision has no accepted replay")
    return row


def approve(conn, code, cue_code, revision, form, actor):
    selected = current(conn, code, cue_code, revision)
    batch = run(conn, code)
    evidence = replay(conn, form.replay_code)
    if (evidence["run_code"], evidence["cue_code"], evidence["revision"]) != (code, cue_code, revision):
        raise DomainError(409, "Replay belongs to another cue or show revision")
    verify_display(conn, code, selected["character_code"], evidence["screen_code"])
    active(conn, evidence["window_code"], code, evidence["captured_by"])
    if actor == evidence["captured_by"]:
        raise DomainError(409, "Replay and cue acceptance need independent staff")
    measured = result(conn, form.replay_code)["result"]
    if not 0 <= measured["median_lag_ms"] <= batch["max_lag_ms"] or measured["maximum_jitter_ms"] > 45 or measured["average_cost"] > .20:
        raise DomainError(409, "Cue alignment misses timing or shape tolerances")
    return conn.execute("INSERT INTO accepted_cues(run_code,cue_code,revision,replay_code,certificate_ref,confirmed_by) "
                        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
                        (code, cue_code, revision, form.replay_code, form.certificate_ref, actor)).fetchone()
