"""Retain all reader slips and use the latest observation from each individual."""
from core.errors import DomainError
from domain.calibration_jobs import response
from domain.field_visits import check_open
from domain.level_curve import convert

AGREEMENT_MM = 8.0


def add(conn, code, observed, actor):
    visit = check_open(conn, code)
    if observed.observed_gauge != visit["gauge"]:
        raise DomainError(409, "Reader recorded the wrong strip serial")
    converted = convert(response(conn, visit["calibration_job"], visit["gauge"]), observed.tick)
    inserted = conn.execute(
        "INSERT INTO field_readings(visit,reader,tick,slip_ref) VALUES (%s,%s,%s,%s) RETURNING *",
        (code, actor, observed.tick, observed.slip_ref),
    ).fetchone()
    return {**inserted, "interpolated_mm": round(converted, 3)}


def latest_by_reader(conn, code):
    return conn.execute(
        """
        SELECT DISTINCT ON(reader) id,reader,tick,slip_ref
        FROM field_readings WHERE visit=%s ORDER BY reader,id DESC
        """, (code,),
    ).fetchall()


def agreement(conn, visit):
    readings = latest_by_reader(conn, visit["code"])
    if len(readings) != 2:
        raise DomainError(409, "Two distinct manual readers must contribute current readings")
    model = response(conn, visit["calibration_job"], visit["gauge"])
    values = [convert(model, float(row["tick"])) for row in readings]
    if abs(values[0] - values[1]) > AGREEMENT_MM:
        raise DomainError(409, "Manual readings differ by more than 8 mm; record a new slip")
    calibrated = (values[0] + values[1]) / 2
    return readings, calibrated
