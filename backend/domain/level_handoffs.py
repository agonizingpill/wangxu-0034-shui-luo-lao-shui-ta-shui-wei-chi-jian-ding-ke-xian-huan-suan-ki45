"""Release a double-checked converted level to the control desk.

Issue is blocked while the active strip carries an erratum hold, even if two
fresh slips already agree.  The calibration curve used at issue time is pinned
on the handoff.  Review recomputes the converted levels from the original slip
ticks using that pinned curve, so a later correction never alters a signed
record and the archived mean is always reproducible.
"""
from core.errors import DomainError
from domain import rod_errata
from domain.calibration_jobs import response
from domain.double_reading import agreement
from domain.field_visits import check_open
from domain.level_curve import convert
from domain.tower_inventory import tower


def issue(conn, code, actor):
    visit = check_open(conn, code)
    if rod_errata.is_on_hold(conn, visit["gauge"]):
        raise DomainError(409, "Errata hold is open; issue waits for a verified recalibration")
    readings, level, curve_job = agreement(conn, visit)
    limits = tower(conn, visit["tower"])
    if not limits["low_level_mm"] <= level <= limits["high_level_mm"]:
        raise DomainError(409, "Converted level is outside the tower's registered operating range")
    return conn.execute(
        """
        INSERT INTO level_handoffs(visit,first_reading,second_reading,interpolated_mm,
                                   recorded_by,calibration_job)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *
        """, (code, readings[0]["id"], readings[1]["id"], round(level, 3), actor, curve_job),
    ).fetchone()


def for_visit(conn, code):
    return conn.execute("SELECT * FROM level_handoffs WHERE visit=%s", (code,)).fetchone()


def review(conn, code):
    handoff = for_visit(conn, code)
    if not handoff:
        raise DomainError(404, "No signed handoff on this slate")
    visit = conn.execute(
        """
        SELECT v.code,x.gauge,x.tower,x.calibration_job AS exchange_calibration
        FROM field_visits v JOIN gauge_exchanges x ON x.id=v.exchange_id WHERE v.code=%s
        """, (code,),
    ).fetchone()
    curve_job = handoff["calibration_job"] or visit["exchange_calibration"]
    model = response(conn, curve_job, visit["gauge"])
    checks, raw_values = [], []
    for reading_id in (handoff["first_reading"], handoff["second_reading"]):
        reading = conn.execute(
            "SELECT id,reader,tick,slip_ref,calibration_job FROM field_readings WHERE id=%s",
            (reading_id,),
        ).fetchone()
        value = convert(model, float(reading["tick"]))
        raw_values.append(value)
        checks.append({
            "reading_id": reading["id"],
            "reader": reading["reader"],
            "slip_ref": reading["slip_ref"],
            "tick": float(reading["tick"]),
            "pinned_calibration_job": reading["calibration_job"],
            "handoff_calibration_job": curve_job,
            "interpolated_mm": round(value, 3),
        })
    mean = round(sum(raw_values) / 2, 3)
    return {
        "visit": code,
        "gauge": visit["gauge"],
        "recorded_interpolated_mm": float(handoff["interpolated_mm"]),
        "recorded_by": handoff["recorded_by"],
        "recorded_at": handoff["recorded_at"],
        "handoff_calibration_job": curve_job,
        "original_curve_check": checks,
        "recomputed_mean_mm": mean,
        "matches_record": mean == float(handoff["interpolated_mm"]),
    }
