# -*- coding: utf-8 -*-
"""Fixtures: a bank export vs a ledger with realistic mess."""
import pytest

BANK = """date,description,ref,amount
2026/01/05,Coffee Shop,INV-1001,-4.50
05/01/2026,Grocery Store,INV-1002,"-1,234.50"
2026-01-07,Salary,PAY-JAN,5000.00
2026-01-08,Online Subscription,INV-1003,-12.99
2026-01-09,Mystery Charge,INV-1004,-99.00
2026-01-10,Coffee Shop,INV-1001,-4.50
"""

LEDGER = """txn_date,memo,reference,value
2026-01-05,Coffee Shop,inv-1001,-4.5
2026-01-05,Grocery Store,INV-1002,-1234.50
2026-01-07,January Salary,PAY-JAN,5000
2026-01-08,Subscription,INV-1003,-12.99
2026-01-09,Mystery Charge (typo),INV-1004,-89.00
2026-01-11,Refund from Vendor,INV-1005,25.00
"""


@pytest.fixture()
def bank_csv(tmp_path):
    p = tmp_path / "bank.csv"
    p.write_text(BANK, encoding="utf-8")
    return str(p)


@pytest.fixture()
def ledger_csv(tmp_path):
    p = tmp_path / "ledger.csv"
    p.write_text(LEDGER, encoding="utf-8")
    return str(p)