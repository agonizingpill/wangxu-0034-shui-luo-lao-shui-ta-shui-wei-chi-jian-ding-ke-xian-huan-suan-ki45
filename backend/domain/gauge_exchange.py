"""Preserve a physical gauge replacement history under a tower lock."""
from core.errors import DomainError
from domain.calibration_jobs import response
from domain.contracts import GaugeState
from domain.tower_inventory import gauge, tower


def current(conn, code):
    return conn.execute(
        """
        SELECT x.* FROM gauge_exchanges x JOIN gauge_strips g ON g.code=x.gauge
        WHERE x.tower=%s AND g.status='active'
        """, (code,),
    ).fetchone()


def install(conn, code, trade, actor):
    before = gauge(conn, code)
    tower(conn, before["tower"], lock=True)
    if gauge(conn, code)["status"] != GaugeState.STAGED:
        raise DomainError(409, "Gauge replacement requires a staged serialized strip")
    previous = current(conn, before["tower"])
    if trade.previous_gauge != (previous["gauge"] if previous else None):
        raise DomainError(409, "Previous strip changed on this tower; compare the physical mark again")
    response(conn, trade.calibration_job, code, verify_fresh=True)
    if previous:
        conn.execute("UPDATE gauge_strips SET status='retired' WHERE code=%s", (previous["gauge"],))
    conn.execute("UPDATE gauge_strips SET status='active' WHERE code=%s", (code,))
    return conn.execute(
        """
        INSERT INTO gauge_exchanges(tower,previous_gauge,gauge,calibration_job,seal_ref,installed_by)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *
        """, (before["tower"], trade.previous_gauge, code, trade.calibration_job, trade.seal_ref, actor),
    ).fetchone()
