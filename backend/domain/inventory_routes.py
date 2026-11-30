"""Read tower inventory and record calibrated strip replacements."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import calibration_jobs, gauge_exchange, reference_rods, rod_errata, tower_inventory
from domain.contracts import CheckpointInput, CorrectionInput, ExchangeInput, StripInput

router = APIRouter(tags=["塔尺与标杆"])


@router.get("/towers/{code}/strips")
def strips(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return {"tower": tower_inventory.tower(conn, code), "installed": gauge_exchange.current(conn, code),
                "strips": conn.execute("SELECT * FROM gauge_strips WHERE tower=%s ORDER BY code", (code,)).fetchall(),
                "errata": rod_errata.history_for_tower(conn, code)}


@router.post("/gauge-strips", status_code=201)
def new_strip(body: StripInput, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return tower_inventory.register(conn, body)


@router.post("/gauge-strips/{code}/checkpoints", status_code=201)
def checkpoint(code: str, body: CheckpointInput, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return reference_rods.add(conn, code, body)


@router.post("/gauge-strips/{code}/errata", status_code=201)
def correct_rod(code: str, body: CorrectionInput, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return rod_errata.record(conn, code, body, actor["username"])


@router.get("/gauge-strips/{code}/errata")
def errata_list(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        tower_inventory.gauge(conn, code)
        return rod_errata.history(conn, code)


@router.post("/gauge-strips/{code}/calibration", status_code=202)
def calibrate(code: str, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return calibration_jobs.submit(conn, code)


@router.post("/gauge-strips/{code}/exchange", status_code=201)
def exchange(code: str, body: ExchangeInput, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return gauge_exchange.install(conn, code, body, actor["username"])
