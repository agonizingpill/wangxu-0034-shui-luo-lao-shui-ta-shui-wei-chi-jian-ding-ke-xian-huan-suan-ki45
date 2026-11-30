"""Collect control slates, reader slips and signed level handoffs."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import double_reading, field_visits, level_handoffs, rod_errata
from domain.contracts import ReadingInput, VisitInput

router = APIRouter(tags=["现场抄尺、复读及交接"])


@router.post("/towers/{code}/field-visits", status_code=201)
def new_visit(code: str, body: VisitInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return field_visits.open_visit(conn, code, body, actor["username"])


@router.get("/field-visits/{code}")
def report(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        visit = field_visits.get(conn, code)
        return {
            "visit": visit,
            "readings": double_reading.latest_by_reader(conn, code),
            "handoff": level_handoffs.for_visit(conn, code),
            "errata_hold": rod_errata.is_on_hold(conn, visit["gauge"]),
        }


@router.post("/field-visits/{code}/readings", status_code=201)
def reading(code: str, body: ReadingInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return double_reading.add(conn, code, body, actor["username"])


@router.post("/field-visits/{code}/handoff", status_code=201)
def handoff(code: str, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return level_handoffs.issue(conn, code, actor["username"])


@router.get("/field-visits/{code}/review")
def review(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return level_handoffs.review(conn, code)
