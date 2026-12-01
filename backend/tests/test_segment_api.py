"""HTTP-level checks: routing, auth, serialization and the full acceptance flow."""
import pytest
from fastapi.testclient import TestClient

from core.bootstrap import migrate
from core.db import transaction
from core.passwords import encode_password
from psycopg.types.json import Jsonb
from datetime import datetime, timedelta, timezone

from domain import tasks

RUN = "PINE-DARK"
CUE = "CUE-LANTERN"
REV = 1
SCREEN = "SCREEN-PINE"
WINDOW = "WIN-DARK"
POSITION = "LEFT-WING"
CHARACTER = "CHAR-SENTRY"
REF_MARKS = [{"ms": i * 135, "intensity": value}
             for i, value in enumerate([.15, .82, .33, .77, .20, .63])]
TABLES = (
    "accepted_cues", "alignment_results", "replay_segments",
    "replay_segment_streams", "cue_replays", "scene_cues",
    "crew_windows", "role_displays", "stage_runs", "audit_events",
    "jobs", "users",
)


@pytest.fixture(scope="module")
def client():
    migrate()
    with TestClient(app_ref()) as c:
        yield c


def app_ref():
    from main import app
    return app


def reset_and_seed(*, lag_ms=60):
    with transaction() as conn:
        for table in TABLES:
            conn.execute(f"TRUNCATE TABLE {table} RESTART IDENTITY CASCADE")
        conn.execute("INSERT INTO users(username,password,role) VALUES ('admin',%s,'admin')",
                     (encode_password("adminpw"),))
        conn.execute("INSERT INTO users(username,password,role) VALUES ('operator',%s,'operator')",
                     (encode_password("oppw"),))
        conn.execute("INSERT INTO users(username,password,role) VALUES ('viewer',%s,'viewer')",
                     (encode_password("viewpw"),))
        conn.execute("INSERT INTO stage_runs VALUES (%s,'暗场 HTTP',135)", (RUN,))
        conn.execute(
            "INSERT INTO role_displays(code,run_code,character_code,position_ref) VALUES (%s,%s,%s,%s)",
            (SCREEN, RUN, CHARACTER, POSITION),
        )
        now = datetime.now(timezone.utc)
        conn.execute(
            "INSERT INTO crew_windows(code,run_code,assigned_to,opens_at,closes_at) VALUES (%s,%s,'operator',%s,%s)",
            (WINDOW, RUN, now - timedelta(minutes=30), now + timedelta(minutes=30)),
        )
        conn.execute("INSERT INTO scene_cues VALUES (%s,%s,%s,%s,%s,'admin')",
                     (RUN, CUE, REV, CHARACTER, Jsonb(REF_MARKS)))
    return [{"ms": m["ms"] + lag_ms, "intensity": m["intensity"]} for m in REF_MARKS]


def token(client, username, password):
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.headers["authorization"] if "authorization" in resp.headers else \
        f"Bearer {resp.json()['access_token']}"


def segment(no, marks, total=None):
    return {
        "code": "REPLAY-CODE", "screen_code": SCREEN, "crew_window": WINDOW,
        "position_ref": POSITION, "replay_ref": "REPLAY-SEG", "dark_replay": True,
        "segment_no": no, "total_segments": total, "marks": marks,
    }


URL = f"/stage-runs/{RUN}/cues/{CUE}/{REV}/replay-segments"


def test_full_flow_over_http(client):
    full = reset_and_seed()
    op = token(client, "operator", "oppw")
    admin = token(client, "admin", "adminpw")
    viewer = token(client, "viewer", "viewpw")

    # Viewer cannot upload segments.
    denied = client.post(URL, headers={"Authorization": viewer}, json=segment(1, full[:2], 3))
    assert denied.status_code == 403

    # Last segment first, announcing the total; gaps are accepted.
    r3 = client.post(URL, headers={"Authorization": op}, json=segment(3, full[4:], 3))
    assert r3.status_code == 202
    body3 = r3.json()
    assert body3["complete"] is False and body3["total_segments"] == 3
    assert body3["continuous_prefix_segments"] == 0 and body3["provisional"] is None

    # Mid-flight the head run already produces a provisional alignment.
    r1 = client.post(URL, headers={"Authorization": op}, json=segment(1, full[:2]))
    assert r1.status_code == 202
    assert r1.json()["provisional"] is not None
    assert r1.json()["continuous_prefix_segments"] == 1

    # Duplicate retry: idempotent, still one stored segment.
    dup = client.post(URL, headers={"Authorization": op}, json=segment(1, full[:2]))
    assert dup.status_code == 202 and dup.json()["outcome"] == "duplicate"

    # Conflicting retry for the same segment number is refused.
    tampered = [dict(m, intensity=0.99) for m in full[:2]]
    conflict = client.post(URL, headers={"Authorization": op}, json=segment(1, tampered))
    assert conflict.status_code == 409

    # Status endpoint shows only the head run, not the out-of-order tail.
    status_url = f"{URL}/REPLAY-SEG"
    state = client.get(status_url, headers={"Authorization": viewer}).json()
    assert state["received_segments"] == [1, 3]
    assert state["continuous_prefix_segments"] == 1
    assert state["complete"] is False

    # Final segment completes and finalizes the whole trace.
    r2 = client.post(URL, headers={"Authorization": op}, json=segment(2, full[2:4]))
    assert r2.status_code == 202
    done = r2.json()
    assert done["complete"] is True
    assert done["replay"]["observed_marks"] == full
    assert done["finalized_replay_code"] == "REPLAY-CODE"

    # Formal alignment through the same job pipeline used by one-shot captures.
    queued = client.post("/replays/REPLAY-CODE/alignment", headers={"Authorization": op})
    assert queued.status_code == 202
    job_id = queued.json()["job"]["id"]
    with transaction() as conn:
        job = conn.execute("SELECT kind, payload FROM jobs WHERE id=%s", (job_id,)).fetchone()
        result = tasks.run(conn, job["kind"], job["payload"])
    assert result["result"]["median_lag_ms"] == 60
    aligned = client.get("/replays/REPLAY-CODE/alignment", headers={"Authorization": viewer})
    assert aligned.status_code == 200
    assert aligned.json()["result"]["median_lag_ms"] == 60

    # Independent stage manager signs off the finalized replay exactly like a one-shot one.
    approval = client.post(
        f"/stage-runs/{RUN}/cues/{CUE}/{REV}/approval",
        headers={"Authorization": admin},
        json={"replay_code": "REPLAY-CODE", "certificate_ref": "CERT-0001"},
    )
    assert approval.status_code == 201, approval.text
    assert approval.json()["replay_code"] == "REPLAY-CODE"


def test_unknown_stream_status_is_404(client):
    reset_and_seed()
    op = token(client, "operator", "oppw")
    resp = client.get(f"{URL}/MISSING-REF", headers={"Authorization": op})
    assert resp.status_code == 404
