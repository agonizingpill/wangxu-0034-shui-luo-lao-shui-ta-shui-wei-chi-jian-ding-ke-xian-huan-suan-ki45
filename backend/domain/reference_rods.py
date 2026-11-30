"""Bind traceable rod heights to points on a gauge before it is installed."""
from core.errors import DomainError
from domain.contracts import GaugeState
from domain.tower_inventory import gauge, tower


def add(conn, code, body):
    instrument = gauge(conn, code)
    tower(conn, instrument["tower"], lock=True)
    if gauge(conn, code)["status"] != GaugeState.STAGED:
        raise DomainError(409, "Installed or retired gauge checkpoints are immutable")
    return conn.execute(
        "INSERT INTO rod_checkpoints(gauge,tick,certified_mm,reference) VALUES (%s,%s,%s,%s) RETURNING *",
        (code, body.tick, body.certified_mm, body.reference),
    ).fetchone()


def for_gauge(conn, code):
    return conn.execute(
        "SELECT tick,certified_mm,reference FROM rod_checkpoints WHERE gauge=%s ORDER BY tick", (code,),
    ).fetchall()
