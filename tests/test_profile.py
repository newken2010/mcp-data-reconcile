# -*- coding: utf-8 -*-
"""Offline profile tests over the fixture pair (no network)."""
from src.tools.profile_file import profile_file


def test_profile_bank(bank_csv):
    r = profile_file(bank_csv)
    assert r["source"] == "duckdb_local", r
    cols = {c["column"]: c for c in r["data"]["columns"]}
    assert set(cols) == {"date", "description", "ref", "amount"}
    assert cols["amount"]["inferredType"] == "amount"
    assert cols["date"]["inferredType"] == "date"
    assert cols["ref"]["distinct"] == 5          # INV-1001 appears twice
    assert cols["ref"]["duplicateRows"] == 1
    assert r["data"]["rows"] == 6


def test_profile_missing_file():
    r = profile_file("Z:/nope/none.csv")
    assert r["source"] == "degraded"
    assert "not found" in r["data"]["error"]