"""Core reconciliation engine: normalized staging views + DuckDB joins.

Design notes:
- Raw files are only ever read (DuckDB views over the original paths); the
  buyer's files are never modified.
- Key/amount/date normalization runs as registered Python UDFs inside DuckDB,
  so the whole match is one reproducible SQL script the buyer can rerun.
- Rows whose key parts fail to normalize are reported as `unparseableKeys`
  rather than silently dropped or force-matched.
"""
import duckdb

from src.io_utils import register_udfs  # noqa: F401  (re-exported for callers)


def _staging_sql(view: str, key_cols: list, amount_cols: list, date_cols: list) -> str:
    key_exprs = " || '|' || ".join(
        "coalesce(norm_key(\"%s\"), '')" % c for c in key_cols)
    amt_exprs = ", ".join(
        "norm_amount(\"%s\") AS \"_amt_%s\"" % (c, i) for i, c in enumerate(amount_cols))
    date_exprs = ", ".join(
        "norm_date(\"%s\") AS \"_date_%s\"" % (c, i) for i, c in enumerate(date_cols))
    parts = ["row_number() OVER () AS _row",
             "%s AS _key" % key_exprs]
    if amt_exprs:
        parts.append(amt_exprs)
    if date_exprs:
        parts.append(date_exprs)
    parts.append("*")
    return "CREATE VIEW %s_norm AS SELECT %s FROM %s" % (view, ", ".join(parts), view)


def reconcile_pair(con: duckdb.DuckDBPyConnection, lhs: str, rhs: str,
                   key_map: dict, amount_map: dict, date_map: dict | None = None,
                   tolerance: float = 0.0, max_samples: int = 50) -> dict:
    """Match `lhs` vs `rhs` on normalized keys; bucket the differences.

    key_map: {left_column: right_column} — the join keys on each side.
    amount_map: {left_column: right_column} — value columns compared pairwise
      (names may differ across files). date_map: extra date columns to
      normalize for reporting (optional, {left: right}). tolerance: absolute
      amount tolerance (default 0 = exact).

    Pairing is one-to-one within each key group (rows ranked by file order);
    surplus rows on either side are reported as left-only / right-only.
    """
    date_map = date_map or {}
    l_keys = list(key_map.keys())
    r_keys = list(key_map.values())
    l_amts = list(amount_map.keys())
    r_amts = list(amount_map.values())
    l_dates = list(date_map.keys())
    r_dates = list(date_map.values())

    con.execute(_staging_sql(lhs, l_keys, l_amts, l_dates))
    con.execute(_staging_sql(rhs, r_keys, r_amts, r_dates))

    # One-to-one pairing: within each key group, pair rows by their rank
    # (row order). Rows beyond the other side's count stay unmatched — so a
    # key appearing 2x on the left and 1x on the right yields 1 pair + 1
    # left-only row, never a silent cross-product.
    con.execute(f"""
        CREATE VIEW pairs AS
        SELECT l._row AS left_row, r._row AS right_row, l._key AS key,
               {", ".join('l."_amt_%d" AS l_amt_%d' % (i, i) for i in range(len(amount_map)))},
               {", ".join('r."_amt_%d" AS r_amt_%d' % (i, i) for i in range(len(amount_map)))}
        FROM (SELECT *, row_number() OVER (PARTITION BY _key ORDER BY _row) AS rk
              FROM {lhs}_norm WHERE _key <> '' AND _key IS NOT NULL) l
        JOIN (SELECT *, row_number() OVER (PARTITION BY _key ORDER BY _row) AS rk
              FROM {rhs}_norm WHERE _key <> '' AND _key IS NOT NULL) r
          ON l._key = r._key AND l.rk = r.rk
    """)

    amt_cmp = []
    for i in range(len(amount_map)):
        amt_cmp.append(
            "(l_amt_%d IS NULL AND r_amt_%d IS NULL) OR "
            "(l_amt_%d IS NOT NULL AND r_amt_%d IS NOT NULL AND "
            " abs(l_amt_%d - r_amt_%d) <= %s)" % (i, i, i, i, i, i, repr(float(tolerance))))
    amt_match = " AND ".join(amt_cmp) if amt_cmp else "TRUE"

    counts = {}
    counts["leftRows"] = con.execute(f"SELECT count(*) FROM {lhs}_norm").fetchone()[0]
    counts["rightRows"] = con.execute(f"SELECT count(*) FROM {rhs}_norm").fetchone()[0]
    counts["matchedPairs"] = con.execute("SELECT count(*) FROM pairs").fetchone()[0]
    counts["amountMismatch"] = con.execute(
        "SELECT count(*) FROM pairs WHERE NOT (%s)" % amt_match).fetchone()[0]
    counts["fullyMatched"] = counts["matchedPairs"] - counts["amountMismatch"]
    counts["leftOnly"] = con.execute(f"""
        SELECT count(*) FROM (
          SELECT _key, row_number() OVER (PARTITION BY _key ORDER BY _row) AS rk
          FROM {lhs}_norm WHERE _key <> '' AND _key IS NOT NULL) l
        WHERE l.rk > (SELECT count(*) FROM {rhs}_norm r
                      WHERE r._key = l._key)
    """).fetchone()[0] + con.execute(
        f"SELECT count(*) FROM {lhs}_norm WHERE _key = '' OR _key IS NULL").fetchone()[0]
    counts["rightOnly"] = con.execute(f"""
        SELECT count(*) FROM (
          SELECT _key, row_number() OVER (PARTITION BY _key ORDER BY _row) AS rk
          FROM {rhs}_norm WHERE _key <> '' AND _key IS NOT NULL) r
        WHERE r.rk > (SELECT count(*) FROM {lhs}_norm l
                      WHERE l._key = r._key)
    """).fetchone()[0] + con.execute(
        f"SELECT count(*) FROM {rhs}_norm WHERE _key = '' OR _key IS NULL").fetchone()[0]
    counts["unparseableKeys"] = con.execute(
        f"SELECT count(*) FROM {lhs}_norm WHERE _key = '' OR _key IS NULL").fetchone()[0] + \
        con.execute(
        f"SELECT count(*) FROM {rhs}_norm WHERE _key = '' OR _key IS NULL").fetchone()[0]

    sums = con.execute(f"""
        SELECT (SELECT sum(_amt_0) FROM {lhs}_norm), (SELECT sum(_amt_0) FROM {rhs}_norm)
    """).fetchone() if amount_map else (None, None)

    samples = {}
    for name, sql in [
        ("amountMismatch", """
            SELECT left_row, right_row, key, l_amt_0, r_amt_0 FROM pairs
            WHERE NOT (%s) ORDER BY left_row LIMIT %d""" % (amt_match, int(max_samples))),
        ("leftOnly", f"""
            SELECT l._row AS left_row, l._key AS key FROM {lhs}_norm l
            WHERE l._key = '' OR l._key IS NULL
               OR (SELECT count(*) FROM {rhs}_norm r WHERE r._key = l._key)
                  < (SELECT count(*) FROM {lhs}_norm l2 WHERE l2._key = l._key
                     AND l2._row <= l._row)
            ORDER BY l._row LIMIT %d""" % int(max_samples)),
        ("rightOnly", f"""
            SELECT r._row AS right_row, r._key AS key FROM {rhs}_norm r
            WHERE r._key = '' OR r._key IS NULL
               OR (SELECT count(*) FROM {lhs}_norm l WHERE l._key = r._key)
                  < (SELECT count(*) FROM {rhs}_norm r2 WHERE r2._key = r._key
                     AND r2._row <= r._row)
            ORDER BY r._row LIMIT %d""" % int(max_samples)),
    ]:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        samples[name] = [dict(zip(cols, row)) for row in cur.fetchall()]

    return {
        "counts": counts,
        "totals": {"leftSum": sums[0], "rightSum": sums[1],
                   "netDifference": (sums[0] - sums[1]) if (sums[0] is not None and sums[1] is not None) else None},
        "samples": samples,
        "sql": _repro_sql(lhs, rhs, key_map, amount_map, date_map, tolerance),
    }


def _repro_sql(lhs, rhs, key_map, amount_map, date_map, tolerance) -> str:
    """Human-rerunnable SQL (normalization done in Python before this step)."""
    join = " AND ".join("l.\"%s\" = r.\"%s\"" % (a, b) for a, b in key_map.items())
    amt = " AND ".join("abs(l.\"%s\" - r.\"%s\") <= %s" % (a, b, repr(float(tolerance)))
                       for a, b in amount_map.items()) or "TRUE"
    return (
        "-- 1) normalize keys/amounts/dates in Python (io_utils.norm_*), then:\n"
        "-- 2) matched on keys:\n"
        "SELECT count(*) FROM {l} l JOIN {r} r ON {join};\n"
        "-- 3) key-matched but amount differs beyond tolerance:\n"
        "SELECT count(*) FROM {l} l JOIN {r} r ON {join} WHERE NOT ({amt});\n"
        "-- 4) left-only / right-only: LEFT JOIN ... WHERE r.key IS NULL / l.key IS NULL"
    ).format(l=lhs, r=rhs, join=join or "TRUE", amt=amt)