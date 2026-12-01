"""Maintain exact cue revisions and physically compatible actor-side replays."""
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.rosters import Ref, active, run, screen


class Marker(BaseModel):
    ms: int = Field(ge=0, le=120000)
    intensity: float = Field(ge=0, le=1)


class CueForm(BaseModel):
    previous_revision: int = Field(ge=0)
    character_code: Ref
    marks: list[Marker] = Field(min_length=5, max_length=30)


class ReplayForm(BaseModel):
    code: Ref
    screen_code: Ref
    crew_window: Ref
    position_ref: Ref
    replay_ref: Ref
    dark_replay: bool
    marks: list[Marker] = Field(min_length=5, max_length=30)


def encoded(marks):
    for first, second in zip(marks, marks[1:]):
        if second.ms <= first.ms:
            raise DomainError(422, "Cue marks require increasing timestamps")
    return [mark.model_dump() for mark in marks]


def latest(conn, code, cue_code):
    return conn.execute("SELECT max(revision) AS rev FROM scene_cues WHERE run_code=%s AND cue_code=%s",
                        (code, cue_code)).fetchone()["rev"] or 0


def cue(conn, code, cue_code, revision):
    row = conn.execute("SELECT * FROM scene_cues WHERE run_code=%s AND cue_code=%s AND revision=%s",
                       (code, cue_code, revision)).fetchone()
    if row is None:
        raise DomainError(404, "Cue revision not found for this show")
    return row


def current(conn, code, cue_code, revision):
    run(conn, code, lock=True)
    if latest(conn, code, cue_code) != revision or revision < 1:
        raise DomainError(409, "Cue was edited after this replay version")
    return cue(conn, code, cue_code, revision)


def revise(conn, code, cue_code, form, actor):
    run(conn, code, lock=True)
    if latest(conn, code, cue_code) != form.previous_revision:
        raise DomainError(409, "Cue revision conflict")
    return conn.execute("INSERT INTO scene_cues VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
                        (code, cue_code, form.previous_revision + 1, form.character_code, Jsonb(encoded(form.marks)), actor)).fetchone()


def replay(conn, code):
    row = conn.execute("SELECT * FROM cue_replays WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Actor-side replay not found")
    return row


def verify_display(conn, code, role, selected):
    actual = screen(conn, selected)
    if actual["run_code"] != code or actual["character_code"] != role or actual["closed_at"]:
        raise DomainError(409, "Actor-side display is closed or assigned to another show or role")
    return actual


def qualify_replay(conn, code, cue_code, revision, form, actor):
    """Validate every business rule shared by one-shot captures and reassembled streams."""
    entry = current(conn, code, cue_code, revision)
    target = verify_display(conn, code, entry["character_code"], form.screen_code)
    active(conn, form.crew_window, code, actor)
    if target["position_ref"] != form.position_ref or not form.dark_replay:
        raise DomainError(409, "Same physical position and actual dark rehearsal are required")
    return entry


def store_replay(conn, code, cue_code, revision, form, actor, marks):
    return conn.execute(
        "INSERT INTO cue_replays(code,run_code,cue_code,revision,screen_code,window_code,replay_ref,observed_marks,captured_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (form.code, code, cue_code, revision, form.screen_code, form.crew_window,
         form.replay_ref, Jsonb(marks), actor),
    ).fetchone()


def capture(conn, code, cue_code, revision, form, actor):
    qualify_replay(conn, code, cue_code, revision, form, actor)
    marks = encoded(form.marks)
    return store_replay(conn, code, cue_code, revision, form, actor, marks)
