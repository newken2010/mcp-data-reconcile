"""FastMCP entrypoint: data reconciliation toolset (CSV/TSV/XLSX, local, read-only).

Run:  python main.py            (stdio MCP server)
Test: pytest tests/ -q          (offline, fixture files)

Data policy: your files are opened read-only and never modified; all work
happens on DuckDB views over the originals. Nothing is uploaded anywhere.
"""
from fastmcp import FastMCP

from src.tools.profile_file import profile_file as _profile_file
from src.tools.reconcile import reconcile as _reconcile

mcp = FastMCP("data-reconcile")


@mcp.tool()
def profile_file(path: str, max_sample_values: int = 5) -> dict:
    """Profile one CSV/TSV/XLSX file: per column — inferred type (amount/date/
    id-like/text), nulls, distinct count, duplicate count, parse rates, samples.

    path: local file path. Opened read-only; nothing is written or modified.
    """
    return _profile_file(path, max_sample_values)


@mcp.tool()
def reconcile(left_path: str, right_path: str, key_map: dict,
              amount_cols: list | None = None, date_cols: list | None = None,
              tolerance: float = 0.0, max_samples: int = 50) -> dict:
    """Reconcile two files on normalized keys; report matched / left-only /
    right-only / amount-mismatch / unparseable-key counts, per-side totals,
    capped sample rows per bucket, and the rerunnable SQL.

    left_path, right_path: local CSV/TSV/XLSX paths (read-only).
    key_map: {left_column: right_column} — join keys, names may differ.
    amount_cols: value columns compared for equality (same names both sides).
    date_cols: extra date columns to normalize for reporting.
    tolerance: absolute amount tolerance (default 0 = exact).
    """
    return _reconcile(left_path, right_path, key_map, amount_cols,
                      date_cols, tolerance, max_samples)


def main():
    mcp.run()


if __name__ == "__main__":
    main()