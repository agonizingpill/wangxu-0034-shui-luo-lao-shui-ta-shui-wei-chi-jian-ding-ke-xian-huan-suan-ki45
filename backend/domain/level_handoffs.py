"""Release a double-checked converted level to the control desk."""
from core.errors import DomainError
from domain.double_reading import agreement
from domain.field_visits import check_open
from domain.tower_inventory import tower


def issue(conn, code, actor):
    visit = check_open(conn, code)
    readings, level = agreement(conn, visit)
    limits = tower(conn, visit["tower"])
    if not limits["low_level_mm"] <= level <= limits["high_level_mm"]:
        raise DomainError(409, "Converted level is outside the tower's registered operating range")
    return conn.execute(
        """
        INSERT INTO level_handoffs(visit,first_reading,second_reading,interpolated_mm,recorded_by)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """, (code, readings[0]["id"], readings[1]["id"], round(level, 3), actor),
    ).fetchone()


def for_visit(conn, code):
    return conn.execute("SELECT * FROM level_handoffs WHERE visit=%s", (code,)).fetchone()
