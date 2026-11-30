"""Retain all reader slips and use the latest observation from each individual.

Slips keep arriving while an erratum hold invalidates earlier conversions.
When no calibration curve yet matches the corrected rod data the tick is
stored with a null conversion instead of being rejected; once a verified
curve exists every latest slip is converted with that same current curve and
the calibration used is pinned on the row, so stale conversions never reach
a handoff.
"""
from core.errors import DomainError
from domain.calibration_jobs import current_curve
from domain.field_visits import check_open
from domain.level_curve import convert

AGREEMENT_MM = 8.0


def _current_model(conn, gauge_code, *, required):
    job_id, model = current_curve(conn, gauge_code)
    if model is None:
        if required:
            raise DomainError(409, "No verified curve matches the current rod data; recalibrate first")
        return None, None
    return job_id, model


def add(conn, code, observed, actor):
    visit = check_open(conn, code)
    if observed.observed_gauge != visit["gauge"]:
        raise DomainError(409, "Reader recorded the wrong strip serial")
    job_id, model = _current_model(conn, visit["gauge"], required=False)
    inserted = conn.execute(
        """
        INSERT INTO field_readings(visit,reader,tick,slip_ref,calibration_job)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """,
        (code, actor, observed.tick, observed.slip_ref, job_id),
    ).fetchone()
    converted = round(convert(model, observed.tick), 3) if model else None
    return {**inserted, "interpolated_mm": converted}


def latest_by_reader(conn, code):
    return conn.execute(
        """
        SELECT DISTINCT ON(reader) id,reader,tick,slip_ref,calibration_job
        FROM field_readings WHERE visit=%s ORDER BY reader,id DESC
        """, (code,),
    ).fetchall()


def agreement(conn, visit):
    readings = latest_by_reader(conn, visit["code"])
    if len(readings) != 2:
        raise DomainError(409, "Two distinct manual readers must contribute current readings")
    job_id, model = _current_model(conn, visit["gauge"], required=True)
    values = [convert(model, float(row["tick"])) for row in readings]
    if abs(values[0] - values[1]) > AGREEMENT_MM:
        raise DomainError(409, "Manual readings differ by more than 8 mm; record a new slip")
    calibrated = (values[0] + values[1]) / 2
    return readings, calibrated, job_id
