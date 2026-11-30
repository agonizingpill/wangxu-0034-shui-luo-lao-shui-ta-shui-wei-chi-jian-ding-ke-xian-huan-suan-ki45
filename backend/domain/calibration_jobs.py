"""Produce reproducible per-strip curve evidence and verify its freshness."""
from core.errors import DomainError
from core.jobs import enqueue
from domain.contracts import GaugeState
from domain.level_curve import build, fingerprint
from domain.reference_rods import for_gauge
from domain.tower_inventory import gauge, tower


def submit(conn, code):
    instrument = gauge(conn, code)
    if instrument["status"] != GaugeState.STAGED:
        raise DomainError(409, "Only a staged strip can start a new calibration")
    return enqueue(conn, "calibrate_level_scale", {"gauge": code})


def run_model(conn, code):
    instrument = gauge(conn, code)
    limits = tower(conn, instrument["tower"], lock=True)
    return {"gauge": code, "tower": limits["code"], **build(for_gauge(conn, code), limits)}


def response(conn, job, gauge_code, *, verify_fresh=False):
    row = conn.execute("SELECT kind,status,result FROM jobs WHERE id=%s", (job,)).fetchone()
    if not row or row["kind"] != "calibrate_level_scale" or row["status"] != "succeeded":
        raise DomainError(409, "A successful rod calibration is required")
    result = row["result"]
    if result["gauge"] != gauge_code:
        raise DomainError(409, "Calibration belongs to a different physical gauge")
    if verify_fresh and result["reference_sha256"] != fingerprint(for_gauge(conn, gauge_code)):
        raise DomainError(409, "Reference data changed after this gauge calibration")
    return result
