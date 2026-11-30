"""Expose stage roster, physical screens and window controls."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import rosters

router = APIRouter(tags=["Stage crew and displays"])


@router.post("/stage-runs", status_code=201)
def open_run(form: rosters.RunForm, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return conn.execute("INSERT INTO stage_runs VALUES (%s,%s,%s) RETURNING *",
                            (form.code, form.title, form.max_lag_ms)).fetchone()


@router.get("/stage-runs/{code}")
def stage_sheet(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return {**rosters.run(conn, code), "screens": conn.execute(
            "SELECT * FROM role_displays WHERE run_code=%s ORDER BY code", (code,),
        ).fetchall()}


@router.post("/stage-runs/{code}/displays", status_code=201)
def equip(code: str, form: rosters.ScreenForm, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        rosters.run(conn, code, lock=True)
        return conn.execute("INSERT INTO role_displays(code,run_code,character_code,position_ref) VALUES (%s,%s,%s,%s) RETURNING *",
                            (form.code, code, form.character_code, form.position_ref)).fetchone()


@router.post("/displays/{code}/close")
def remove(code: str, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return rosters.close_screen(conn, code)


@router.post("/stage-runs/{code}/crew-windows", status_code=201)
def assign(code: str, form: rosters.WindowForm, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return rosters.schedule(conn, code, form)
