"""Tie a manual inspection slate to the active installed gauge, never its predecessor."""
from core.errors import DomainError
from domain.gauge_exchange import current
from domain.tower_inventory import tower


def open_visit(conn, tower_code, body, actor):
    tower(conn, tower_code, lock=True)
    active = current(conn, tower_code)
    if not active or active["gauge"] != body.observed_gauge:
        raise DomainError(409, "Field slate must identify the tower's active strip")
    return conn.execute(
        "INSERT INTO field_visits(code,exchange_id,slate_ref,opened_by) VALUES (%s,%s,%s,%s) RETURNING *",
        (body.code, active["id"], body.slate_ref, actor),
    ).fetchone()


def get(conn, code):
    row = conn.execute(
        """
        SELECT v.*,x.gauge,x.tower,x.calibration_job FROM field_visits v
        JOIN gauge_exchanges x ON x.id=v.exchange_id WHERE v.code=%s
        """, (code,),
    ).fetchone()
    if not row:
        raise DomainError(404, "Field visit not found")
    return row


def check_open(conn, code):
    visit = get(conn, code)
    tower(conn, visit["tower"], lock=True)
    if conn.execute("SELECT 1 FROM level_handoffs WHERE visit=%s", (code,)).fetchone():
        raise DomainError(409, "Signed field handoff has sealed this slate")
    if current(conn, visit["tower"])["id"] != visit["exchange_id"]:
        raise DomainError(409, "This field slate was opened on a retired strip")
    return visit
