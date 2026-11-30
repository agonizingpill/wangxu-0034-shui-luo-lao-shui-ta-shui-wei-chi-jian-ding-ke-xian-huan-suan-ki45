"""In-memory subset of PostgreSQL sufficient for the domain modules.

The sandbox has no PostgreSQL server available, so this harness executes the
exact SQL strings emitted by ``domain/*`` against table-shaped Python lists.
It deliberately models only the syntax the application uses; it is test
infrastructure, not production code.
"""
import re
from contextlib import contextmanager

IDENTITY = {
    "users": "id", "audit_events": "id", "jobs": "id",
    "gauge_exchanges": "id", "field_readings": "id", "rod_errata": "id",
}

TABLES = {
    "users": ["id", "username", "password", "role", "active"],
    "audit_events": ["id", "request_id", "actor", "method", "path", "status", "happened_at"],
    "jobs": ["id", "kind", "payload", "status", "result", "error", "created_at", "completed_at"],
    "water_towers": ["code", "station", "low_level_mm", "high_level_mm"],
    "gauge_strips": ["code", "tower", "maker_ref", "status", "hold_errata"],
    "rod_checkpoints": ["gauge", "tick", "certified_mm", "reference"],
    "gauge_exchanges": ["id", "tower", "previous_gauge", "gauge", "calibration_job",
                        "seal_ref", "installed_by", "installed_at"],
    "field_visits": ["code", "exchange_id", "slate_ref", "opened_by"],
    "field_readings": ["id", "visit", "reader", "tick", "slip_ref", "calibration_job"],
    "level_handoffs": ["visit", "first_reading", "second_reading", "interpolated_mm",
                       "recorded_by", "recorded_at", "calibration_job"],
    "rod_errata": ["id", "gauge", "sequence", "tick", "previous_mm", "corrected_mm",
                   "reference", "recorded_by", "recorded_at"],
}

PRIMARY_KEY = {
    "users": ("id",), "jobs": ("id",), "water_towers": ("code",),
    "gauge_strips": ("code",), "rod_checkpoints": ("gauge", "tick"),
    "gauge_exchanges": ("id",), "field_visits": ("code",),
    "field_readings": ("id",), "level_handoffs": ("visit",), "rod_errata": ("id",),
}

def unwrap(value):
    return value.obj if hasattr(value, "obj") else value


class Result:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows


class Cursor:
    def __init__(self, conn):
        self.conn = conn

    def executemany(self, sql, seq):
        for params in seq:
            self.conn.execute(sql, params)


def split_and(text):
    parts, depth, start = [], 0, 0
    for index, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0 and text[index:index + 3].upper() == "AND" and \
                (index == 0 or not text[index - 1].isalnum()) and \
                (index + 3 == len(text) or not text[index + 3].isalnum()):
            parts.append(text[start:index].strip())
            start = index + 3
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def resolve(col, row):
    if col in row:
        return col
    if "." in col:
        bare = col.split(".", 1)[1]
        if bare in row:
            return bare
    return col


def literal(token):
    token = token.strip()
    if token == "%s":
        raise AssertionError("placeholder must be bound before literal evaluation")
    if token.lower() == "null":
        return None
    if token.startswith("'") and token.endswith("'"):
        return token[1:-1]
    if token.lower() == "now()":
        return "2026-11-30T00:00:00Z"
    if re.match(r"^[\w.]+$", token):
        try:
            return float(token) if "." in token else int(token)
        except ValueError:
            return ("COLUMN", token)
    raise AssertionError(f"unsupported literal: {token}")


def resolve(col, row):
    if col in row:
        return col
    if "." in col:
        bare = col.split(".", 1)[1]
        if bare in row:
            return bare
    return col


def predicate(where, rows, params):
    if not where:
        return rows
    bound = [bind_condition(cond, params) for cond in split_and(where)]
    return [row for row in rows if all(check(row) for check in bound)]


def bind_condition(cond, params):
    null_match = re.match(r"^([\w.]+) IS (NOT )?NULL$", cond, re.I)
    if null_match:
        col, negated = null_match.groups()
        return lambda row, c=col, n=bool(negated): (row[resolve(c, row)] is not None) if n \
            else (row[resolve(c, row)] is None)
    in_match = re.match(r"^([\w.]+) IN \((.*)\)$", cond, re.I)
    if in_match:
        col, items = in_match.groups()
        values = [params.pop(0) if x.strip() == "%s" else literal(x.strip()) for x in items.split(",")]
        return lambda row, c=col, v=values: row[resolve(c, row)] in v
    op_match = re.search(r"<>|!=|>=|<=|=|(?<![->])>(?![>])|<", cond)
    if not op_match:
        raise AssertionError(f"unsupported condition: {cond}")
    symbol = op_match.group(0)
    sides = []
    for side in (cond[:op_match.start()].strip(), cond[op_match.end():].strip()):
        side = re.sub(r"::\w+$", "", side)
        json_match = re.match(r"([\w.]+)->>'(\w+)'$", side)
        if json_match:
            sides.append(("JSON", json_match.groups()))
        elif side == "%s":
            sides.append(("VALUE", params.pop(0)))
        else:
            token = literal(side)
            if isinstance(token, tuple) and token[0] == "COLUMN":
                sides.append(("COLUMN", token[1]))
            else:
                sides.append(("VALUE", token))

    def value_of(kind, payload, row):
        if kind == "VALUE":
            return payload
        if kind == "COLUMN":
            return row[resolve(payload, row)]
        col, key = payload
        holder = row[resolve(col, row)]
        return str(holder[key]) if holder is not None else None

    def check(row):
        left_val = value_of(*sides[0], row)
        right_val = value_of(*sides[1], row)
        return {"=": left_val == right_val, "<>": left_val != right_val, "!=": left_val != right_val,
                ">": left_val > right_val, "<": left_val < right_val,
                ">=": left_val >= right_val, "<=": left_val <= right_val}[symbol]

    return check


class FakeConn:
    def __init__(self):
        self.data = {name: [] for name in TABLES}
        self.sequences = {name: 0 for name in IDENTITY}

    @contextmanager
    def transaction(self):
        yield self

    def cursor(self):
        return Cursor(self)

    def execute(self, sql, params=None):
        params = list(params or [])
        text = re.sub(r"\s+", " ", sql).strip().rstrip(";")
        upper = text.upper()
        if upper.startswith(("SET ", "SELECT PG_ADVISORY")):
            return Result([])
        if upper.startswith("INSERT"):
            return self._insert(text, params)
        if upper.startswith("UPDATE"):
            return self._update(text, params)
        if upper.startswith("SELECT"):
            return self._select(text, params)
        raise AssertionError(f"unsupported SQL: {sql}")

    def _insert(self, sql, params):
        head, rest = sql.split("VALUES", 1)
        table = re.search(r"INTO (\w+)", head).group(1)
        cols = [c.strip() for c in re.search(r"\(([^)]+)\)", head).group(1).split(",")]
        row = {col: unwrap(params.pop(0)) for col in cols}
        if table in IDENTITY and IDENTITY[table] not in row:
            self.sequences[table] += 1
            row[IDENTITY[table]] = self.sequences[table]
        if "ON CONFLICT" in rest.upper() and any(
            all(row[k] == existing[k] for k in PRIMARY_KEY[table]) for existing in self.data[table]
        ):
            return Result([])
        for col in TABLES[table]:
            row.setdefault(col, None)
        self.data[table].append(row)
        return Result([dict(row)] if "RETURNING" in rest.upper() else [])

    def _update(self, sql, params):
        table = re.search(r"UPDATE (\w+) SET ", sql).group(1)
        body = sql.split("SET", 1)[1]
        if " WHERE " in body:
            set_part, where = body.split(" WHERE ", 1)
        else:
            set_part, where = body, ""
        assignments = []
        for clause in set_part.split(","):
            col, value = (x.strip() for x in clause.split("=", 1))
            assignments.append((col, unwrap(params.pop(0)) if value == "%s" else literal(value)))
        targets = predicate(where, self.data[table], params)
        for row in targets:
            for col, value in assignments:
                row[col] = value
        return Result(targets)

    def _select(self, sql, params):
        distinct_on = re.search(r"DISTINCT ON\((\w+)\) (.+?) FROM ", sql)
        fields_text = distinct_on.group(2) if distinct_on else sql.split("SELECT", 1)[1].split("FROM", 1)[0]
        after_from = sql.split("FROM", 1)[1]
        join_match = re.search(
            r"(\w+)\s+(\w+)\s+JOIN\s+(\w+)\s+(\w+)\s+ON\s+([\w.]+)=([\w.]+)", after_from
        )
        where_split = re.split(r"\s+WHERE\s+", after_from, maxsplit=1)
        table_part = where_split[0].strip()
        tail = where_split[1] if len(where_split) == 2 else ""
        where_text = re.split(r"\s+(ORDER BY|LIMIT|FOR UPDATE)\b", tail)[0].strip()
        order = re.search(r"ORDER BY (.+?)(?= LIMIT| FOR UPDATE|$)", tail)
        limit = re.search(r"LIMIT (\d+)", tail)
        if join_match:
            t1, a1, t2, a2, jleft, jright = join_match.groups()
            on_clause = f"{jleft}={jright}"
            rows = []
            for r1 in self.data[t1]:
                for r2 in self.data[t2]:
                    merged = {**{f"{a1}.{k}": v for k, v in r1.items()},
                              **{f"{a2}.{k}": v for k, v in r2.items()}}
                    if not bind_condition(on_clause, [])(merged):
                        continue
                    rows.append(merged)
            rows = predicate(where_text, rows, params)
        else:
            bits = table_part.split()
            table = bits[0]
            rows = predicate(where_text, self.data[table], params)
        rows = self._order(rows, order)
        rows = self._project(fields_text, rows, params)
        if distinct_on:
            key = distinct_on.group(1)
            key = key.split(".", 1)[1] if "." in key else key
            chosen = {}
            for row in rows:
                chosen[row[key]] = row
            rows = list(chosen.values())
        if limit:
            rows = rows[: int(limit.group(1))]
        return Result(rows)

    def _order(self, rows, order):
        if not order or not rows:
            return rows
        keys = []
        for token in order.group(1).split(","):
            bits = token.strip().split()
            keys.append((bits[0], len(bits) > 1 and bits[1].upper() == "DESC"))
        ordered = list(rows)
        for col, descending in reversed(keys):
            name = col if col in ordered[0] else col.split(".", 1)[1]
            ordered.sort(key=lambda r, n=name: (r.get(n) is None, r.get(n)), reverse=descending)
        return ordered

    def _project(self, fields_text, rows, params):
        fields = [f.strip() for f in fields_text.split(",")]
        if fields == ["1"]:
            if params:
                params.pop(0)
            return [{"1": 1} for _ in rows]
        projected = []
        for row in rows:
            out = {}
            for field in fields:
                if field == "*":
                    out.update({k: v for k, v in row.items() if "." not in k})
                elif field.endswith(".*"):
                    prefix = field[:-2]
                    out.update({k.split(".", 1)[1]: v for k, v in row.items() if k.startswith(prefix + ".")})
                else:
                    field = re.sub(r"\s+AS\s+", " ", field, flags=re.I)
                    bits = field.split()
                    source = bits[0]
                    name = bits[1] if len(bits) > 1 else (
                        source.split(".", 1)[1] if "." in source else source)
                    out[name] = row.get(source if source in row else name)
            projected.append(out)
        return projected
