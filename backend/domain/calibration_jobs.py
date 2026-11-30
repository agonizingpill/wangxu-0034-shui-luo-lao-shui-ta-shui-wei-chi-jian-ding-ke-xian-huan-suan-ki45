"""Produce reproducible per-strip curve evidence and verify its freshness.

Calibration is allowed for a staged strip awaiting installation and for the
active strip while an erratum hold is forcing a recomputation.  A successful
job only clears the hold when its curve fingerprint matches the rod data that
the latest erratum produced; older jobs completing out of order never lift it.
"""
from core.errors import DomainError
from core.jobs import enqueue
from domain.contracts import GaugeState
from domain.level_curve import build, fingerprint
from domain.reference_rods import for_gauge
from domain import rod_errata
from domain.tower_inventory import gauge, tower


def submit(conn, code):
    instrument = gauge(conn, code)
    if instrument["status"] not in (GaugeState.STAGED, GaugeState.ACTIVE):
        raise DomainError(409, "Only a staged or active strip can start a calibration")
    return enqueue(conn, "calibrate_level_scale", {"gauge": code})


def run_model(conn, code):
    instrument = gauge(conn, code)
    limits = tower(conn, instrument["tower"], lock=True)
    return {"gauge": code, "tower": limits["code"], **build(for_gauge(conn, code), limits)}


def mark_verified(conn, job_id):
    """Release the erratum hold only when this job's curve matches current rods."""
    row = conn.execute("SELECT kind,status,result FROM jobs WHERE id=%s", (job_id,)).fetchone()
    if not row or row["kind"] != "calibrate_level_scale" or row["status"] != "succeeded":
        raise DomainError(409, "A successful rod calibration is required")
    gauge_code = row["result"]["gauge"]
    instrument = gauge(conn, gauge_code)
    hold_sequence = instrument["hold_errata"]
    if hold_sequence is None:
        return instrument
    erratum = rod_errata.latest(conn, gauge_code)
    if erratum is None or erratum["sequence"] != hold_sequence:
        return instrument
    if row["result"]["reference_sha256"] != fingerprint(for_gauge(conn, gauge_code)):
        return instrument
    rod_errata.release_hold(conn, gauge_code)
    return gauge(conn, gauge_code)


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


def current_curve(conn, gauge_code):
    """Latest successful fresh calibration for the rod data now on the strip."""
    row = conn.execute(
        """
        SELECT j.id, j.result FROM jobs j
        WHERE j.kind='calibrate_level_scale' AND j.status='succeeded'
          AND j.result->>'gauge' = %s::text
        ORDER BY j.id DESC
        """, (gauge_code,),
    ).fetchall()
    fingerprint_now = fingerprint(for_gauge(conn, gauge_code))
    for candidate in row:
        if candidate["result"]["reference_sha256"] == fingerprint_now:
            return candidate["id"], candidate["result"]
    return None, None
