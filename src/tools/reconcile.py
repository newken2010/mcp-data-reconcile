"""reconcile: match two CSV/TSV/XLSX files on normalized keys, report variances."""
import duckdb

from src import io_utils
from src.envelope import envelope
from src.reconcile import reconcile_pair


def reconcile(left_path: str, right_path: str, key_map: dict,
              amount_cols: list | dict | None = None,
              date_cols: list | dict | None = None,
              tolerance: float = 0.0, max_samples: int = 50) -> dict:
    """Reconcile two files (bank export vs ledger, system A vs system B...).

    left_path / right_path: local CSV/TSV/XLSX paths (opened read-only, never
    modified). key_map: {left_column: right_column} join keys — names may
    differ across files. amount_cols: value columns compared for equality —
    either a list (same names on both sides) or a {left: right} mapping.
    date_cols: extra date columns to normalize for reporting — list (same
    names both sides) or {left: right} mapping. tolerance: absolute amount
    tolerance (default 0 = exact).

    Returns counts (matched / left-only / right-only / amount-mismatch /
    unparseable keys), per-side totals, capped sample rows per bucket, and the
    rerunnable SQL. Nothing is padded — empty buckets are reported as empty.
    """
    if isinstance(amount_cols, dict):
        amount_map = dict(amount_cols)
    else:
        amount_map = {c: c for c in (amount_cols or [])}
    if isinstance(date_cols, dict):
        date_map = dict(date_cols)
    else:
        date_map = {c: c for c in (date_cols or [])}
    con = None
    try:
        if not key_map:
            return envelope({"error": "key_map is required: {left_column: right_column}"},
                            source="degraded", note="no keys given")
        con = duckdb.connect()
        io_utils.register_udfs(con)
        io_utils.load_table(con, left_path, "lhs")
        io_utils.load_table(con, right_path, "rhs")
        l_cols = set(io_utils.columns_of(con, "lhs"))
        r_cols = set(io_utils.columns_of(con, "rhs"))
        missing_l = [c for c in key_map if c not in l_cols]
        missing_r = [c for c in key_map.values() if c not in r_cols]
        if missing_l or missing_r:
            return envelope({
                "error": "key columns not found",
                "missingOnLeft": missing_l, "missingOnRight": missing_r,
                "leftColumns": sorted(l_cols), "rightColumns": sorted(r_cols),
            }, source="degraded", note="key columns missing")
        bad_amt = [c for c in amount_map if c not in l_cols] + \
                  [c for c in amount_map.values() if c not in r_cols]
        if bad_amt:
            return envelope({
                "error": "amount columns not present: %s" % bad_amt,
                "leftColumns": sorted(l_cols), "rightColumns": sorted(r_cols),
            }, source="degraded", note="amount column missing")
        report = reconcile_pair(con, "lhs", "rhs", key_map, amount_map,
                                date_map, tolerance, max_samples)
        report["files"] = {"left": left_path, "right": right_path}
        report["keys"] = [{"left": k, "right": v} for k, v in key_map.items()]
        report["amountColumns"] = [{"left": k, "right": v} for k, v in amount_map.items()]
        report["tolerance"] = tolerance
        return envelope(report)
    except io_utils.LoadError as e:
        return envelope({"error": str(e)}, source="degraded", note=str(e))
    except Exception as e:
        return envelope({"error": repr(e)}, source="degraded", note=repr(e))
    finally:
        try:
            con.close()
        except Exception:
            pass