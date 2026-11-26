# -*- coding: utf-8 -*-
"""Offline reconciliation tests over the fixture pair (no network)."""
from src.tools.reconcile import reconcile

KEY_MAP = {"ref": "reference"}
AMOUNTS = {"amount": "value"}
DATES = {"date": "txn_date"}


def test_reconcile_buckets(bank_csv, ledger_csv):
    r = reconcile(bank_csv, ledger_csv, KEY_MAP, AMOUNTS, DATES)
    assert r["source"] == "duckdb_local", r
    c = r["data"]["counts"]
    # 6 bank rows, 6 ledger rows; keys match on 5 distinct refs
    assert c["leftRows"] == 6
    assert c["rightRows"] == 6
    assert c["matchedPairs"] == 5         # INV-1001..1004 + PAY-JAN (one-to-one)
    assert c["amountMismatch"] == 1      # INV-1004: -99.00 vs -89.00
    assert c["fullyMatched"] == 4
    assert c["leftOnly"] == 1            # duplicate INV-1001 row on bank side
    assert c["rightOnly"] == 1           # INV-1005 refund
    assert c["unparseableKeys"] == 0
    t = r["data"]["totals"]
    assert t["leftSum"] == 5000 - 4.5 - 1234.5 - 12.99 - 99 - 4.5
    assert t["rightSum"] == 5000 - 4.5 - 1234.5 - 12.99 - 89 + 25
    assert round(t["netDifference"], 2) == round(t["leftSum"] - t["rightSum"], 2)


def test_normalization_matches_across_formats(bank_csv, ledger_csv):
    """"1,234.50" vs "-1234.50", "05/01/2026" vs "2026-01-05", "inv-1001" vs
    "INV-1001" must all land in the matched bucket, not as mismatches."""
    r = reconcile(bank_csv, ledger_csv, KEY_MAP, AMOUNTS, DATES)
    mism = r["data"]["samples"]["amountMismatch"]
    keys = [m["key"] for m in mism]
    assert keys == ["INV-1004"]  # only the genuine value difference


def test_left_only_right_only_samples(bank_csv, ledger_csv):
    r = reconcile(bank_csv, ledger_csv, KEY_MAP, AMOUNTS, DATES)
    assert [s["key"] for s in r["data"]["samples"]["leftOnly"]] == ["INV-1001"]
    assert [s["key"] for s in r["data"]["samples"]["rightOnly"]] == ["INV-1005"]


def test_tolerance_absorbs_small_difference(bank_csv, ledger_csv):
    r = reconcile(bank_csv, ledger_csv, KEY_MAP, AMOUNTS, DATES, tolerance=10.0)
    c = r["data"]["counts"]
    assert c["amountMismatch"] == 0      # 10.00 gap absorbed
    assert c["fullyMatched"] == c["matchedPairs"]


def test_missing_key_column_reports_columns(bank_csv, ledger_csv):
    r = reconcile(bank_csv, ledger_csv, {"nope": "reference"}, AMOUNTS)
    assert r["source"] == "degraded"
    assert r["data"]["missingOnLeft"] == ["nope"]
    assert "amount" in r["data"]["leftColumns"]


def test_missing_file_is_degraded(bank_csv, ledger_csv):
    r = reconcile(bank_csv, ledger_csv + ".nope", KEY_MAP, AMOUNTS)
    assert r["source"] == "degraded"
    assert "not found" in r["data"]["error"]


def test_sql_repro_block_present(bank_csv, ledger_csv):
    r = reconcile(bank_csv, ledger_csv, KEY_MAP, AMOUNTS, DATES)
    assert "SELECT count(*)" in r["data"]["sql"]