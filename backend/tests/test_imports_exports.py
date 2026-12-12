import csv
import io
import uuid

import pytest
from sqlalchemy import func, select

from app.models import ImportJob, Transaction

CSV_OK = (
    "Date;Amount;Category;Description\r\n"
    "01.10.2026;-1 200,50;Food and groceries;Market\r\n"
    "02.10.2026;350 000,00;Salary;October salary\r\n"
    "03.10.2026;abc;Transport;Broken amount\r\n"
    "04.10.2026;-500,00;Unknown category;Mystery\r\n"
    "05.10.2026;-99,99;Transport;\"=HYPERLINK(\"\"http://evil\"\")\"\r\n"
)
MAPPING = {
    "date_column": "Date",
    "amount_column": "Amount",
    "category_column": "Category",
    "description_column": "Description",
    "date_format": "DD.MM.YYYY",
    "decimal_separator": ",",
    "amount_mode": "signed",
}


def _upload(api, content: str | bytes, name="bank.csv", ctype="text/csv", **data):
    raw = content.encode("cp1251") if isinstance(content, str) else content
    return api.post(
        "/api/v1/imports/preview", files={"file": (name, io.BytesIO(raw), ctype)}, data=data
    )


def test_full_import_flow_with_report(alice):
    preview = _upload(alice, CSV_OK)
    assert preview.status_code == 201, preview.text
    p = preview.json()
    assert p["encoding"] == "cp1251" and p["delimiter"] == ";"
    assert p["total_rows"] == 5
    assert p["suggested_mapping"]["date_column"] == "Date"
    assert p["suggested_mapping"]["amount_column"] == "Amount"

    validation = alice.post(f"/api/v1/imports/{p['id']}/validate", json=MAPPING).json()
    assert (validation["valid_count"], validation["invalid_count"]) == (3, 2)
    statuses = [r["status"] for r in validation["rows"]]
    assert statuses == ["valid", "valid", "invalid", "invalid", "valid"]
    assert validation["rows"][2]["errors"]
    assert validation["rows"][0]["raw"][1] == "-1 200,50"

    job = alice.post(f"/api/v1/imports/{p['id']}/commit", json={}).json()
    assert job["status"] == "committed"
    assert (job["imported_count"], job["rejected_count"], job["skipped_duplicate_count"]) == (
        3, 2, 0)
    txs = alice.get("/api/v1/transactions", params={"import_job_id": p["id"]}).json()
    assert txs["total"] == 3
    amounts = sorted(t["amount"] for t in txs["items"])
    assert amounts == ["1200.50", "350000.00", "99.99"]


def test_same_file_cannot_be_imported_twice(alice):
    p = _upload(alice, CSV_OK).json()
    alice.post(f"/api/v1/imports/{p['id']}/validate", json=MAPPING)
    alice.post(f"/api/v1/imports/{p['id']}/commit", json={})
    again = _upload(alice, CSV_OK).json()
    assert again["already_imported"] is True
    v = alice.post(f"/api/v1/imports/{again['id']}/validate", json=MAPPING).json()
    # Every previously imported row is now flagged as a likely duplicate.
    assert v["duplicate_count"] == 3
    r = alice.post(f"/api/v1/imports/{again['id']}/commit", json={})
    assert r.status_code == 409
    assert alice.get("/api/v1/transactions").json()["total"] == 3


def test_duplicates_skipped_unless_explicitly_included(alice):
    alice.add_tx(amount="1200.50", transaction_date="2026-10-01", description="Market")
    content = (
        "Date;Amount;Category;Description\r\n"
        "01.10.2026;-1 200,50;Food and groceries;market\r\n"
        "06.10.2026;-10,00;Transport;Bus\r\n"
        "06.10.2026;-10,00;Transport;Bus\r\n"
    )
    p = _upload(alice, content).json()
    v = alice.post(f"/api/v1/imports/{p['id']}/validate", json=MAPPING).json()
    assert [r["status"] for r in v["rows"]] == ["duplicate", "valid", "duplicate"]
    job = alice.post(f"/api/v1/imports/{p['id']}/commit",
                     json={"include_duplicate_rows": [3]}).json()
    assert job["imported_count"] == 2 and job["skipped_duplicate_count"] == 1
    assert alice.get("/api/v1/transactions").json()["total"] == 3


def test_failed_import_leaves_no_partial_data(alice, monkeypatch, db):
    """A crash after the rows were added but before the commit must roll back everything."""
    from app.services import imports as service

    p = _upload(alice, CSV_OK).json()
    alice.post(f"/api/v1/imports/{p['id']}/validate", json=MAPPING)

    class ExplodingClock:
        @staticmethod
        def now(*_args):
            raise RuntimeError("simulated failure in the middle of the import")

    monkeypatch.setattr(service, "datetime", ExplodingClock)
    r = alice.post(f"/api/v1/imports/{p['id']}/commit", json={})
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert "simulated" not in r.text  # no internals leak to the client
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Transaction)) == 0
    assert db.get(ImportJob, uuid.UUID(p["id"])).status == "validated"


@pytest.mark.parametrize(
    ("content", "name", "ctype", "code"),
    [
        (b"date,amount\n2026-10-01,1\n", "data.xlsx", "text/csv", "unsupported_file_type"),
        (b"date,amount\n2026-10-01,1\n", "data.csv", "image/png", "unsupported_file_type"),
        (b"\x00\x01\x02\x03binary", "data.csv", "text/csv", "invalid_csv"),
        (b"date,amount\n", "data.csv", "text/csv", "invalid_csv"),
    ],
)
def test_bad_files_rejected(alice, content, name, ctype, code):
    r = _upload(alice, content, name=name, ctype=ctype)
    assert r.status_code in (400, 415)
    assert r.json()["error"]["code"] == code


def test_file_size_limit(alice, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "csv_max_bytes", 1024)
    big = "date,amount\n" + "2026-10-01,1.00\n" * 200
    r = _upload(alice, big.encode())
    assert r.status_code == 413


def test_invalid_mapping_is_reported(alice):
    p = _upload(alice, CSV_OK).json()
    r = alice.post(f"/api/v1/imports/{p['id']}/validate",
                   json={**MAPPING, "date_column": "Nope", "amount_mode": "type_column"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_mapping"
    assert len(r.json()["error"]["details"]) == 2
    commit = alice.post(f"/api/v1/imports/{p['id']}/commit", json={})
    assert commit.status_code == 409  # not validated yet


def _read_csv(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.content.startswith("﻿".encode())
    return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))


def test_transaction_export_respects_filters_and_neutralises_formulas(alice):
    transport = alice.category_id("Transport")
    alice.add_tx(amount="10.00", transaction_date="2026-10-01", description="=1+2",
                 payee="@cmd", category_id=transport)
    alice.add_tx(amount="20.00", transaction_date="2026-10-02", description="Кофе")
    alice.add_tx(amount="30.00", transaction_date="2026-09-02", description="September")
    r = alice.get("/api/v1/exports/transactions.csv",
                  params={"start": "2026-10-01", "end": "2026-10-31"})
    assert "transactions_2026-10-01_2026-10-31.csv" in r.headers["content-disposition"]
    rows = _read_csv(r)
    assert rows[0][:5] == ["date", "type", "amount", "currency", "category"]
    assert len(rows) == 3
    assert rows[1][:3] == ["2026-10-01", "expense", "10.00"]
    assert rows[1][5] == "'@cmd" and rows[1][6] == "'=1+2"
    assert rows[2][6] == "Кофе"
    only_transport = _read_csv(alice.get("/api/v1/exports/transactions.csv",
                                         params={"category_id": transport}))
    assert len(only_transport) == 2


def test_summary_category_and_budget_exports(alice):
    food = alice.category_id("Food and groceries")
    alice.add_tx(type="income", amount="1000.00", transaction_date="2026-09-05")
    alice.add_tx(amount="250.00", transaction_date="2026-10-05", category_id=food)
    alice.post("/api/v1/budgets", json={"month": "2026-10", "amount": "200.00",
                                         "category_id": food})
    monthly = _read_csv(alice.get("/api/v1/exports/monthly-summary.csv",
                                  params={"start": "2026-09-01", "end": "2026-10-31"}))
    assert monthly == [
        ["month", "income", "expense", "net_cash_flow", "currency"],
        ["2026-09", "1000.00", "0.00", "1000.00", "KZT"],
        ["2026-10", "0.00", "250.00", "-250.00", "KZT"],
    ]
    cats = _read_csv(alice.get("/api/v1/exports/category-totals.csv",
                               params={"start": "2026-10-01", "end": "2026-10-31"}))
    assert cats[1] == ["Food and groceries", "expense", "250.00", "100.0", "1", "KZT"]
    budget = _read_csv(alice.get("/api/v1/exports/budget-report.csv",
                                 params={"month": "2026-10"}))
    assert budget[1] == ["2026-10", "Food and groceries", "200.00", "250.00", "-50.00",
                         "125.0", "exceeded", "KZT"]
