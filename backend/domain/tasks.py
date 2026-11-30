"""Dispatch actual timing alignment."""
from core.errors import DomainError
from domain.approvals import calculate


def run(conn, kind, payload):
    if kind == "align_cue":
        return calculate(conn, payload["code"])
    raise DomainError(422, "Unknown cue alignment job")
