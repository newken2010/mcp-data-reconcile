"""File loading + value normalization for reconciliation.

Reads CSV/TSV/XLSX into DuckDB (read-only views over the original files —
the raw files themselves are never modified), and normalizes key/amount/date
values so that "4,000.00", " 4000 " and "$4000.00" compare equal.
"""
import datetime as dt
import re
from pathlib import Path

import duckdb

_AMOUNT_RE = re.compile(r"^-?[\d,]*\.?\d+$")
_CURRENCY_CHARS = re.compile(r"[$€£¥,\s\"']")
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d",
                 "%d-%m-%Y", "%m-%d-%Y", "%d.%m.%Y", "%Y%m%d",
                 "%d %b %Y", "%b %d, %Y", "%d %B %Y", "%B %d, %Y")


class LoadError(RuntimeError):
    pass


def _sql_literal(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def load_table(con: duckdb.DuckDBPyConnection, path: str, view: str) -> str:
    """Register the file as a read-only DuckDB view; returns the view name."""
    p = Path(path)
    if not p.exists():
        raise LoadError("file not found: %s" % path)
    suffix = p.suffix.lower()
    try:
        if suffix in (".csv", ".txt"):
            # sep omitted -> DuckDB sniffs the delimiter
            con.execute(
                "CREATE VIEW %s AS SELECT * FROM read_csv(%s, "
                "all_varchar=true, header=true)" % (view, _sql_literal(str(p))))
        elif suffix == ".tsv":
            con.execute(
                "CREATE VIEW %s AS SELECT * FROM read_csv(%s, sep='\t', "
                "all_varchar=true, header=true)" % (view, _sql_literal(str(p))))
        elif suffix in (".xlsx", ".xlsm"):
            # read_xlsx 不支持 prepared parameter，用转义字面量
            con.execute(
                "CREATE VIEW %s AS SELECT * FROM read_xlsx(%s, all_varchar=true)" % (
                    view, _sql_literal(str(p))))
        else:
            raise LoadError("unsupported file type: %s (csv/tsv/xlsx only)" % suffix)
    except LoadError:
        raise
    except Exception as e:
        raise LoadError("cannot read %s: %r" % (path, e))
    return view


def columns_of(con: duckdb.DuckDBPyConnection, view: str) -> list:
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ? "
        "ORDER BY ordinal_position", [view]).fetchall()
    return [r[0] for r in rows]


def norm_amount(v) -> float | None:
    """'1,234.50' / ' $1234.5 ' / '(123.4)' -> float; None when unparseable."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    s = _CURRENCY_CHARS.sub("", s)
    if not _AMOUNT_RE.match(s):
        return None
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def norm_date(v) -> str | None:
    """Common date layouts -> ISO 'YYYY-MM-DD'; None when unparseable."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    for fmt in _DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def norm_key(v) -> str | None:
    """Trim + collapse whitespace + uppercase; empty -> None."""
    if v is None:
        return None
    s = re.sub(r"\s+", " ", str(v).strip()).upper()
    return s or None


def register_udfs(con: duckdb.DuckDBPyConnection) -> None:
    """Register norm_key / norm_amount / norm_date as DuckDB scalar UDFs so the
    whole match runs as one SQL script. null_handling='special' because the
    normalizers legitimately return NULL for unparseable values."""
    con.create_function("norm_key", norm_key, [str], str, null_handling="special")
    con.create_function("norm_amount", norm_amount, [str], float, null_handling="special")
    con.create_function("norm_date", norm_date, [str], str, null_handling="special")