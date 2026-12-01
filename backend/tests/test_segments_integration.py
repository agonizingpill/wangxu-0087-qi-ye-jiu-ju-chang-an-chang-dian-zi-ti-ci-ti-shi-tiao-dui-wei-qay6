"""End-to-end segment retransmission tests against a real PostgreSQL instance.

Every write goes through its own short-lived connection, mirroring how FastAPI opens
one transaction per HTTP request, so a rolled-back request cannot poison later steps.
"""
from datetime import datetime, timedelta, timezone

import pytest
from psycopg.types.json import Jsonb

from core.bootstrap import migrate
from core.db import transaction
from core.errors import DomainError
from core.passwords import encode_password
from domain import cues, segments

RUN = "PINE-DARK"
CUE = "CUE-LANTERN"
REV = 1
SCREEN = "SCREEN-PINE"
WINDOW = "WIN-DARK"
POSITION = "LEFT-WING"
CHARACTER = "CHAR-SENTRY"
REF_MARKS = [{"ms": i * 135, "intensity": value}
             for i, value in enumerate([.15, .82, .33, .77, .20, .63])]


@pytest.fixture(scope="session", autouse=True)
def _schema():
    migrate()


@pytest.fixture()
def conn():
    # Truncate in its own committed transaction; tests then open short-lived
    # connections per operation, exactly like one transaction per HTTP request.
    with transaction() as connection:
        for table in (
            "accepted_cues", "alignment_results", "replay_segments",
            "replay_segment_streams", "cue_replays", "scene_cues",
            "crew_windows", "role_displays", "stage_runs", "audit_events",
            "jobs", "users",
        ):
            connection.execute(f"TRUNCATE TABLE {table} RESTART IDENTITY CASCADE")
    yield


def seed_base(*, lag_ms=60):
    with transaction() as connection:
        connection.execute("INSERT INTO users(username,password,role) VALUES ('admin',%s,'admin')",
                           (encode_password("pw"),))
        connection.execute("INSERT INTO users(username,password,role) VALUES ('operator',%s,'operator')",
                           (encode_password("pw"),))
        connection.execute("INSERT INTO stage_runs VALUES (%s,'暗场测试',135)", (RUN,))
        connection.execute(
            "INSERT INTO role_displays(code,run_code,character_code,position_ref) VALUES (%s,%s,%s,%s)",
            (SCREEN, RUN, CHARACTER, POSITION),
        )
        now = datetime.now(timezone.utc)
        connection.execute(
            "INSERT INTO crew_windows(code,run_code,assigned_to,opens_at,closes_at) VALUES (%s,%s,'operator',%s,%s)",
            (WINDOW, RUN, now - timedelta(minutes=30), now + timedelta(minutes=30)),
        )
        connection.execute(
            "INSERT INTO scene_cues VALUES (%s,%s,%s,%s,%s,'admin')",
            (RUN, CUE, REV, CHARACTER, Jsonb(REF_MARKS)),
        )
    return [{"ms": mark["ms"] + lag_ms, "intensity": mark["intensity"]} for mark in REF_MARKS]


def form(segment_no, marks, *, total=None, replay_ref="REPLAY-SEG", code="REPLAY-CODE"):
    return segments.SegmentForm(
        code=code, screen_code=SCREEN, crew_window=WINDOW, position_ref=POSITION,
        replay_ref=replay_ref, dark_replay=True, segment_no=segment_no,
        total_segments=total, marks=marks,
    )


def key_of(replay_ref="REPLAY-SEG"):
    return RUN, CUE, REV, replay_ref


def upload(f):
    with transaction() as c:
        return segments.upload(c, RUN, CUE, REV, f, "operator")


def status(replay_ref="REPLAY-SEG", reference=REF_MARKS):
    with transaction() as c:
        return segments.status_payload(c, key_of(replay_ref), reference)


def stored_segment_numbers():
    with transaction() as c:
        return [row["segment_no"] for row in segments.list_segments(c, key_of())]


def test_out_of_order_arrival_provisional_then_finalize_equivalent_to_one_shot(conn):
    full = seed_base()
    third, first, second = full[4:], full[:2], full[2:4]

    # Last segment arrives first and carries the total; missing earlier pieces are still taken.
    r3 = upload(form(3, third, total=3))
    assert r3["outcome"] == "accepted"
    assert r3["complete"] is False
    assert r3["total_segments"] == 3
    assert r3["continuous_prefix_segments"] == 0
    assert r3["provisional"] is None

    r1 = upload(form(1, first))
    assert r1["continuous_prefix_segments"] == 1
    # Light signals can already be aligned against the continuous head mid-flight.
    # The provisional DTW on a short head is deliberately coarse; its contract is shape,
    # not the final lag, which is only claimed after the whole trace realigns.
    assert r1["provisional"] is not None
    assert set(r1["provisional"]) == {"average_cost", "median_lag_ms", "maximum_jitter_ms", "mapping"}
    assert isinstance(r1["provisional"]["median_lag_ms"], (int, float))
    assert r1["complete"] is False

    r2 = upload(form(2, second))
    assert r2["outcome"] == "accepted"
    assert r2["complete"] is True
    assert r2["received_segments"] == [1, 2, 3]
    assert r2["finalized_replay_code"] == "REPLAY-CODE"
    # Reassembled trace must be byte-for-byte the one-shot capture ordering.
    assert r2["replay"]["observed_marks"] == full

    # Formal alignment over the whole reassembled trace equals the one-shot pipeline.
    with transaction() as c:
        event = cues.replay(c, "REPLAY-CODE")
        from domain.approvals import calculate
        aligned = calculate(c, "REPLAY-CODE")["result"]

        one_shot = cues.ReplayForm(
            code="REPLAY-ONESHOT", screen_code=SCREEN, crew_window=WINDOW, position_ref=POSITION,
            replay_ref="REF-ONESHOT", dark_replay=True,
            marks=[cues.Marker(**m) for m in full],
        )
        cues.capture(c, RUN, CUE, REV, one_shot, "operator")
        expected = calculate(c, "REPLAY-ONESHOT")["result"]

    assert aligned == expected
    assert aligned["median_lag_ms"] == 60
    assert event["replay_ref"] == "REPLAY-SEG"


def test_identical_retry_is_not_counted_twice(conn):
    seed_base()
    upload(form(1, REF_MARKS[:2], total=2))
    again = upload(form(1, REF_MARKS[:2]))
    assert again["outcome"] == "duplicate"
    assert stored_segment_numbers() == [1]


def test_conflicting_retry_is_rejected(conn):
    seed_base()
    upload(form(1, REF_MARKS[:2], total=2))
    tampered = [dict(mark, intensity=0.99) for mark in REF_MARKS[:2]]
    with pytest.raises(DomainError) as exc:
        upload(form(1, tampered))
    assert exc.value.status == 409
    # Original content is untouched after the rejected request.
    with transaction() as c:
        assert segments.list_segments(c, key_of())[0]["marks"] == REF_MARKS[:2]


def test_segment_beyond_announced_total_rejected(conn):
    seed_base()
    upload(form(1, REF_MARKS[:2], total=2))
    with pytest.raises(DomainError) as exc:
        upload(form(3, REF_MARKS[2:4]))
    assert exc.value.status == 422
    assert stored_segment_numbers() == [1]


def test_conflicting_total_announcement_rejected(conn):
    seed_base()
    upload(form(1, REF_MARKS[:2], total=2))
    with pytest.raises(DomainError) as exc:
        upload(form(2, REF_MARKS[2:4], total=3))
    assert exc.value.status == 409


def test_finalized_stream_allows_duplicate_but_rejects_new_piece(conn):
    full = seed_base()
    upload(form(1, full[:3], total=2))
    done = upload(form(2, full[3:]))
    assert done["complete"] is True

    # Retransmission of an original segment after finalization stays idempotent.
    retry = upload(form(1, full[:3]))
    assert retry["outcome"] == "duplicate"
    assert retry["finalized_replay_code"] == "REPLAY-CODE"

    with pytest.raises(DomainError) as exc:
        upload(form(3, full[:1], total=3))
    assert exc.value.status == 409
    # No additional piece was stored.
    assert stored_segment_numbers() == [1, 2]


def test_first_segment_must_satisfy_dark_replay_rules(conn):
    seed_base()
    bad = form(1, REF_MARKS[:2], total=1)
    bad.dark_replay = False
    with pytest.raises(DomainError) as exc:
        upload(bad)
    assert exc.value.status == 409
    # Nothing was retained when the first fragment failed validation.
    with transaction() as c, pytest.raises(DomainError):
        segments.stream(c, key_of())


def test_closed_display_blocks_finalization_even_after_all_segments_arrive(conn):
    full = seed_base()
    upload(form(1, full[:3], total=2))
    with transaction() as c:
        c.execute("UPDATE role_displays SET closed_at=now() WHERE code=%s", (SCREEN,))
    with pytest.raises(DomainError) as exc:
        upload(form(2, full[3:]))
    assert exc.value.status == 409
    # Finalization and the closing segment share one transaction, so the rejected
    # request rolls back wholesale, matching a one-shot capture against a closed display.
    payload = status()
    assert payload["complete"] is False
    assert payload["received_segments"] == [1]
    assert payload["finalized_replay_code"] is None
    with transaction() as c, pytest.raises(DomainError):
        cues.replay(c, "REPLAY-CODE")


def test_reassembled_trace_outside_length_bounds_is_rejected(conn):
    seed_base()
    many = [{"ms": i * 10, "intensity": 0.5} for i in range(31)]
    upload(form(1, many[:16], total=2))
    with pytest.raises(DomainError) as exc:
        upload(form(2, many[16:]))
    assert exc.value.status == 422
    # The whole finalizing request rolled back: the second segment was not retained.
    assert stored_segment_numbers() == [1]
    assert status()["finalized_replay_code"] is None


def test_non_increasing_timestamp_across_boundary_rolls_back_finalizing_upload(conn):
    full = seed_base()
    upload(form(1, full[:3], total=2))
    broken = [dict(full[3], ms=full[2]["ms"] - 5)] + full[4:]
    with pytest.raises(DomainError) as exc:
        upload(form(2, broken))
    assert exc.value.status == 422
    # The request transaction rolled back: the offending segment was not retained
    # and no replay was produced.
    assert status()["complete"] is False
    with transaction() as c, pytest.raises(DomainError):
        cues.replay(c, "REPLAY-CODE")


def test_stream_identity_must_stay_consistent(conn):
    seed_base()
    upload(form(1, REF_MARKS[:2], total=2))
    changed = form(2, REF_MARKS[2:4], code="REPLAY-CODE-OTHER")
    with pytest.raises(DomainError) as exc:
        upload(changed)
    assert exc.value.status == 409


def test_status_reports_head_only_when_first_segment_missing(conn):
    seed_base()
    upload(form(2, REF_MARKS[2:4], total=3))
    payload = status()
    assert payload["continuous_prefix_segments"] == 0
    assert payload["provisional"] is None
    assert payload["complete"] is False


def test_route_registration():
    from main import app
    paths = {route.path for route in app.routes}
    assert "/stage-runs/{code}/cues/{cue_code}/{revision}/replay-segments" in paths
    assert "/stage-runs/{code}/cues/{cue_code}/{revision}/replay-segments/{replay_ref}" in paths
