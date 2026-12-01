"""Reassembly rules for replay traces that arrive as out-of-order retransmitted segments.

A segment upload carries its 1-based ``segment_no``; the final segment additionally
carries ``total_segments``. Earlier segments are accepted while gaps remain. The
provisional lag is estimated only from the head run of segments received without a
gap so that cue signals can be aligned mid-flight. Once every segment is present the
whole trace is reassembled in segment order and realigned exactly like a one-shot
capture.
"""
from hashlib import sha256
import json

from core.errors import DomainError
from domain.alignment import warp


def content_digest(marks):
    """Stable hash of a segment's mark payload, used to detect conflicting retries."""
    return sha256(json.dumps(marks, sort_keys=True).encode()).hexdigest()


def continuous_prefix(received):
    """Largest k such that every segment number 1..k has been received."""
    waiting = set(received)
    prefix = 0
    while prefix + 1 in waiting:
        prefix += 1
    return prefix


def is_complete(received, total_segments):
    return (
        total_segments is not None
        and continuous_prefix(received) == total_segments
        and all(1 <= no <= total_segments for no in received)
    )


def merge_total(existing_total, declared_total, segment_no):
    """Reconcile a possibly announced total with what the stream already recorded."""
    if declared_total is None:
        return existing_total
    if declared_total < segment_no:
        raise DomainError(422, "Segment number cannot exceed the announced total")
    if existing_total is not None and declared_total != existing_total:
        raise DomainError(409, "Announced segment total conflicts with this replay")
    return declared_total


def reconcile_retry(stored_hash, incoming_hash):
    """A retry with identical content is a no-op; changed content is rejected."""
    if stored_hash == incoming_hash:
        return "duplicate"
    raise DomainError(409, "Segment content conflicts with an already accepted segment")


def assemble(segments):
    """Concatenate stored segments in segment order."""
    ordered = sorted(segments, key=lambda item: item["segment_no"])
    marks = []
    for segment in ordered:
        marks.extend(segment["marks"])
    return marks


def prefix_marks(segments):
    """Marks covered by the head run 1..k, ignoring anything past the first gap."""
    by_number = {segment["segment_no"]: segment for segment in segments}
    head = continuous_prefix(by_number)
    return assemble([by_number[no] for no in range(1, head + 1)])


def provisional_estimate(reference_marks, segments):
    """Best-effort alignment from the continuous head; nothing usable means None."""
    head = prefix_marks(segments)
    if not head:
        return None
    return warp(reference_marks, head)
