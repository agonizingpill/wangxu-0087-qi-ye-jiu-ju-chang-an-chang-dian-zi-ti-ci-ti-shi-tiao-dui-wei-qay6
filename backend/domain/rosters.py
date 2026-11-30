"""Track stage cycles, role-specific physical screens and active crew assignments."""
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from core.errors import DomainError

Ref = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9-]{3,35}$")]


class RunForm(BaseModel):
    code: Ref
    title: str = Field(min_length=3, max_length=90)
    max_lag_ms: int = Field(ge=20, le=500)


class ScreenForm(BaseModel):
    code: Ref
    character_code: Ref
    position_ref: Ref


class WindowForm(BaseModel):
    code: Ref
    assigned_to: str = Field(min_length=2, max_length=90)
    opens_at: AwareDatetime
    closes_at: AwareDatetime


def run(conn, code, *, lock=False):
    query = "SELECT * FROM stage_runs WHERE code=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Stage cycle not found")
    return row


def screen(conn, code):
    row = conn.execute("SELECT * FROM role_displays WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Actor-side display not found")
    return row


def window(conn, code):
    row = conn.execute("SELECT * FROM crew_windows WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Crew window not found")
    return row


def active(conn, code, run_code, owner):
    access = window(conn, code)
    now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    if access["run_code"] != run_code or access["assigned_to"] != owner or not access["opens_at"] <= now < access["closes_at"]:
        raise DomainError(409, "The assigned crew member needs an active window for this show")
    return access


def schedule(conn, code, form):
    run(conn, code, lock=True)
    if form.opens_at >= form.closes_at:
        raise DomainError(422, "Crew window must have positive duration")
    owner = conn.execute("SELECT role FROM users WHERE username=%s AND active", (form.assigned_to,)).fetchone()
    if not owner or owner["role"] not in {"admin", "operator"}:
        raise DomainError(409, "Crew assignment requires an active stage technician")
    if conn.execute("SELECT 1 FROM crew_windows WHERE run_code=%s AND assigned_to=%s AND opens_at<%s AND closes_at>%s",
                    (code, form.assigned_to, form.closes_at, form.opens_at)).fetchone():
        raise DomainError(409, "Crew windows may not overlap within one show")
    return conn.execute("INSERT INTO crew_windows VALUES (%s,%s,%s,%s,%s) RETURNING *",
                        (form.code, code, form.assigned_to, form.opens_at, form.closes_at)).fetchone()


def close_screen(conn, code):
    item = screen(conn, code)
    run(conn, item["run_code"], lock=True)
    row = conn.execute("UPDATE role_displays SET closed_at=now() WHERE code=%s AND closed_at IS NULL RETURNING *", (code,)).fetchone()
    if row is None:
        raise DomainError(409, "Actor-side display is already closed")
    return row
