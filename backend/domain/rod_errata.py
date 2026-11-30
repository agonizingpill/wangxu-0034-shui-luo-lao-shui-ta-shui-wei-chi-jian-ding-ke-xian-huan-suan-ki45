"""Correct a mis-copied reference rod height on the strip currently in service.

A correction replaces one rod checkpoint value and parks the gauge in an
errata hold.  Pending handoff issue stays blocked until a calibration whose
curve is built from exactly the corrected rod data passes verification.
Staged strips keep their original immutable-checkpoint behaviour.
"""
from core.errors import DomainError
from domain.contracts import GaugeState
from domain.tower_inventory import gauge, tower


def latest(conn, code, *, lock=False):
    statement = (
        "SELECT * FROM rod_errata WHERE gauge=%s ORDER BY sequence DESC LIMIT 1"
        + (" FOR UPDATE" if lock else "")
    )
    return conn.execute(statement, (code,)).fetchone()


def history(conn, code):
    return conn.execute(
        "SELECT * FROM rod_errata WHERE gauge=%s ORDER BY sequence", (code,)
    ).fetchall()


def history_for_tower(conn, tower_code):
    return conn.execute(
        """
        SELECT e.* FROM rod_errata e JOIN gauge_strips g ON g.code=e.gauge
        WHERE g.tower=%s ORDER BY e.gauge, e.sequence
        """, (tower_code,),
    ).fetchall()


def record(conn, code, body, actor):
    instrument = gauge(conn, code)
    tower(conn, instrument["tower"], lock=True)
    if instrument["status"] != GaugeState.ACTIVE:
        raise DomainError(409, "Rod errata only apply to the strip currently in service")
    checkpoint = conn.execute(
        "SELECT tick,certified_mm,reference FROM rod_checkpoints WHERE gauge=%s AND tick=%s FOR UPDATE",
        (code, body.tick),
    ).fetchone()
    if not checkpoint:
        raise DomainError(404, "No rod checkpoint exists at this graduation")
    if float(checkpoint["certified_mm"]) == body.corrected_mm:
        raise DomainError(409, "Corrected rod height must differ from the recorded value")
    previous = latest(conn, code, lock=True)
    sequence = (previous["sequence"] + 1) if previous else 1
    conn.execute(
        "UPDATE rod_checkpoints SET certified_mm=%s, reference=%s WHERE gauge=%s AND tick=%s",
        (body.corrected_mm, body.reference, code, body.tick),
    )
    erratum = conn.execute(
        """
        INSERT INTO rod_errata(gauge,sequence,tick,previous_mm,corrected_mm,reference,recorded_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """,
        (code, sequence, body.tick, checkpoint["certified_mm"], body.corrected_mm,
         body.reference, actor),
    ).fetchone()
    conn.execute("UPDATE gauge_strips SET hold_errata=%s WHERE code=%s", (sequence, code))
    return erratum


def is_on_hold(conn, code):
    return gauge(conn, code)["hold_errata"] is not None


def release_hold(conn, code):
    conn.execute("UPDATE gauge_strips SET hold_errata=NULL WHERE code=%s", (code,))
