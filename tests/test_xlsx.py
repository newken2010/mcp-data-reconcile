# -*- coding: utf-8 -*-
"""XLSX path: same reconciliation semantics through openpyxl/DuckDB."""
import openpyxl

from src.tools.reconcile import reconcile


def _xlsx(path, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    wb.save(path)


def test_reconcile_xlsx(tmp_path):
    left = tmp_path / "a.xlsx"
    right = tmp_path / "b.xlsx"
    _xlsx(left, [["ref", "amount"],
                 ["INV-1", "100.00"],
                 ["INV-2", "200.00"],
                 ["INV-3", "300.00"]])
    _xlsx(right, [["reference", "value"],
                  ["inv-1", "100"],
                  ["INV-2", "199.99"],
                  ["INV-9", "50"]])
    r = reconcile(str(left), str(right), {"ref": "reference"}, {"amount": "value"})
    assert r["source"] == "duckdb_local", r
    c = r["data"]["counts"]
    assert c["matchedPairs"] == 2
    assert c["fullyMatched"] == 1        # INV-1 matches exactly
    assert c["amountMismatch"] == 1      # INV-2: 200.00 vs 199.99
    assert c["leftOnly"] == 1            # INV-3
    assert c["rightOnly"] == 1           # INV-9
    assert r["data"]["totals"]["netDifference"] == 300 + 200 + 100 - (100 + 199.99 + 50)