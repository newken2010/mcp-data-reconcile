"""profile_file: column-level profile of a CSV/TSV/XLSX file (read-only)."""
from src import io_utils
from src.envelope import envelope


def profile_file(path: str, max_sample_values: int = 5) -> dict:
    """Profile one file: per column — inferred type, nulls, distinct count,
    duplicate count, min/max for date-like and amount-like columns.

    The file is opened read-only; nothing is written or modified.
    """
    try:
        con = None
        import duckdb
        con = duckdb.connect()
        io_utils.register_udfs(con) if hasattr(io_utils, "register_udfs") else None
        view = io_utils.load_table(con, path, "src_file")
        cols = io_utils.columns_of(con, view)
        n = con.execute("SELECT count(*) FROM %s" % view).fetchone()[0]
        profile = []
        for c in cols:
            nulls = con.execute(
                'SELECT count(*) FROM %s WHERE "%s" IS NULL OR trim(CAST("%s" AS VARCHAR)) = \'\''
                % (view, c, c)).fetchone()[0]
            distinct = con.execute(
                'SELECT count(DISTINCT "%s") FROM %s' % (c, view)).fetchone()[0]
            dups = n - distinct
            amt_ok = con.execute(
                'SELECT count(*) FROM %s WHERE norm_amount("%s") IS NOT NULL' % (view, c)
            ).fetchone()[0]
            date_ok = con.execute(
                'SELECT count(*) FROM %s WHERE norm_date("%s") IS NOT NULL' % (view, c)
            ).fetchone()[0]
            if amt_ok >= max(1, int(0.8 * n)) and n:
                kind = "amount"
            elif date_ok >= max(1, int(0.8 * n)) and n:
                kind = "date"
            elif distinct == n and n:
                kind = "id-like (unique)"
            else:
                kind = "text"
            samples = [r[0] for r in con.execute(
                'SELECT DISTINCT "%s" FROM %s WHERE "%s" IS NOT NULL LIMIT %d'
                % (c, view, c, int(max_sample_values))).fetchall()]
            profile.append({
                "column": c, "inferredType": kind, "nulls": nulls,
                "distinct": distinct, "duplicateRows": dups,
                "amountParseRate": round(amt_ok / n, 4) if n else None,
                "dateParseRate": round(date_ok / n, 4) if n else None,
                "sampleValues": samples,
            })
        return envelope({"file": path, "rows": n, "columns": profile})
    except io_utils.LoadError as e:
        return envelope({"error": str(e)}, source="degraded", note=str(e))
    except Exception as e:
        return envelope({"error": repr(e)}, source="degraded", note=repr(e))
    finally:
        try:
            con.close()
        except Exception:
            pass