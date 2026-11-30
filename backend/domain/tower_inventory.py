"""Find tower geometry and keep gauge stock serialized to a particular tower."""
from core.errors import DomainError


def tower(conn, code, *, lock=False):
    statement = "SELECT * FROM water_towers WHERE code=%s"
    if lock:
        statement += " FOR UPDATE"
    row = conn.execute(statement, (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Water tower not found")
    return row


def gauge(conn, code):
    row = conn.execute("SELECT * FROM gauge_strips WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Gauge strip not found")
    return row


def register(conn, body):
    tower(conn, body.tower, lock=True)
    return conn.execute(
        "INSERT INTO gauge_strips(code,tower,maker_ref) VALUES (%s,%s,%s) RETURNING *",
        (body.code, body.tower, body.maker_ref),
    ).fetchone()
