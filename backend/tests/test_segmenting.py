"""Unit tests for the pure reassembly rules (no database required)."""
import pytest

from core.errors import DomainError
from domain import segmenting


def test_continuous_prefix_handles_gaps():
    assert segmenting.continuous_prefix([]) == 0
    assert segmenting.continuous_prefix([2, 3]) == 0
    assert segmenting.continuous_prefix([1, 3]) == 1
    assert segmenting.continuous_prefix([3, 1, 2]) == 3


def test_is_complete_requires_announced_total_and_no_missing_piece():
    assert segmenting.is_complete([1, 2], None) is False
    assert segmenting.is_complete([1, 2], 3) is False
    assert segmenting.is_complete([1, 2, 3], 3) is True
    # A stray segment beyond the announced total cannot count as complete.
    assert segmenting.is_complete([1, 2, 3, 4], 3) is False


def test_merge_total_rules():
    assert segmenting.merge_total(None, None, 1) is None
    assert segmenting.merge_total(None, 3, 3) == 3
    assert segmenting.merge_total(3, None, 2) == 3
    assert segmenting.merge_total(3, 3, 1) == 3
    with pytest.raises(DomainError) as exc:
        segmenting.merge_total(None, 2, 3)
    assert exc.value.status == 422
    with pytest.raises(DomainError) as exc:
        segmenting.merge_total(3, 4, 1)
    assert exc.value.status == 409


def test_retry_reconciliation():
    digest = segmenting.content_digest([{"ms": 1, "intensity": 0.5}])
    assert segmenting.reconcile_retry(digest, digest) == "duplicate"
    with pytest.raises(DomainError) as exc:
        segmenting.reconcile_retry(digest, segmenting.content_digest([{"ms": 1, "intensity": 0.9}]))
    assert exc.value.status == 409


def test_content_digest_ignores_key_order():
    left = segmenting.content_digest([{"intensity": 0.5, "ms": 1}])
    right = segmenting.content_digest([{"ms": 1, "intensity": 0.5}])
    assert left == right


def _seg(no, marks):
    return {"segment_no": no, "marks": marks, "content_hash": "x"}


def test_assemble_orders_segments_regardless_of_arrival():
    segments = [
        _seg(3, [{"ms": 30, "intensity": 0.3}]),
        _seg(1, [{"ms": 10, "intensity": 0.1}]),
        _seg(2, [{"ms": 20, "intensity": 0.2}]),
    ]
    assert [m["ms"] for m in segmenting.assemble(segments)] == [10, 20, 30]


def test_prefix_marks_stops_at_first_gap():
    segments = [
        _seg(3, [{"ms": 30, "intensity": 0.3}]),
        _seg(1, [{"ms": 10, "intensity": 0.1}]),
    ]
    # Segment 3 must not leak into the provisional head while segment 2 is missing.
    assert [m["ms"] for m in segmenting.prefix_marks(segments)] == [10]


def test_provisional_estimate_none_without_head_otherwise_warp():
    reference = [{"ms": i * 100, "intensity": 0.5} for i in range(6)]
    assert segmenting.provisional_estimate(reference, [_seg(2, [{"ms": 5, "intensity": 0.5}])]) is None
    head = [_seg(1, [{"ms": 5, "intensity": 0.5}, {"ms": 105, "intensity": 0.6}])]
    estimate = segmenting.provisional_estimate(reference, head)
    assert set(estimate) == {"average_cost", "median_lag_ms", "maximum_jitter_ms", "mapping"}
