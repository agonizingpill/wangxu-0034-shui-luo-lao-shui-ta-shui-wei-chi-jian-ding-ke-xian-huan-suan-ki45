"""Seed the Shigang municipal tower and two traceable demonstration strips."""

REFERENCE = ((0, 160), (100, 460), (200, 1020), (300, 1820), (400, 2570), (500, 3210))


def seed(conn):
    conn.execute(
        """
        INSERT INTO water_towers(code,station,low_level_mm,high_level_mm)
        VALUES ('SHG-T01','石岗老水塔站',250,3000) ON CONFLICT(code) DO NOTHING
        """
    )
    conn.execute(
        """
        INSERT INTO gauge_strips(code,tower,maker_ref) VALUES
          ('SHG-A','SHG-T01','PLATE-9104'),('SHG-B','SHG-T01','PLATE-9241')
        ON CONFLICT(code) DO NOTHING
        """
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO rod_checkpoints(gauge,tick,certified_mm,reference) VALUES (%s,%s,%s,%s)
            ON CONFLICT(gauge,tick) DO NOTHING
            """, [(strip, x, y + offset, f"ROD-{strip}-{x}") for strip, offset in (("SHG-A", 0), ("SHG-B", 10))
                  for x, y in REFERENCE],
        )
