"""Compose stage-cycle, cue edit and physical rehearsal endpoints."""
from fastapi import APIRouter

from domain import approval_routes, cue_routes, roster_routes, segment_routes

router = APIRouter()
for group in (roster_routes, cue_routes, segment_routes, approval_routes):
    router.include_router(group.router)
