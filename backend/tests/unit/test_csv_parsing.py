from datetime import date
from decimal import Decimal

import pytest

from app.services.csv_export import build_csv, safe_cell
from app.services.csv_parsing import (
    CategoryRef,
    CsvFileError,
    ImportOptions,
    fingerprint,
    parse_csv,
    validate_options,
    validate_rows,
)

CATS = [
    CategoryRef(id="c-food", name="Food and groceries", kind="expense", is_active=True),
    CategoryRef(id="c-old", name="Old stuff", kind="expense", is_active=False),
    CategoryRef(id="c-salary", name="Salary", kind="income", is_active=True),
    CategoryRef(id="c-other", name="Other expenses", kind="expense", is_active=True),
]


def test_parse_semicolon_cp1251_with_quotes():
    content = 'Дата;Сумма;Описание\r\n01.10.2026;"-1 200,50";"Магазин; ""Ромашка"""\r\n'
    parsed = parse_csv(content.encode("cp1251"), max_rows=10)
    assert parsed.encoding == "cp1251"
    assert parsed.delimiter == ";"
    assert parsed.headers == ["Дата", "Сумма", "Описание"]
    assert parsed.rows == [["01.10.2026", "-1 200,50", 'Магазин; "Ромашка"']]


def test_parse_utf8_bom_and_skips_blank_lines():
    content = "﻿date,amount\n2026-10-01,10\n\n,\n2026-10-02,20\n"
    parsed = parse_csv(content.encode("utf-8"), max_rows=10)
    assert parsed.encoding == "utf-8"
    assert parsed.headers == ["date", "amount"]
    assert len(parsed.rows) == 2


def test_parse_rejects_binary_empty_and_too_many_rows():
    with pytest.raises(CsvFileError):
        parse_csv(b"\x00\x01\x02binary", max_rows=10)
    with pytest.raises(CsvFileError):
        parse_csv(b"   ", max_rows=10)
    with pytest.raises(CsvFileError):
        parse_csv(b"date,amount\n", max_rows=10)
    rows = "date,amount\n" + "2026-10-01,1\n" * 6
    with pytest.raises(CsvFileError):
        parse_csv(rows.encode(), max_rows=5)


def test_duplicate_headers_are_disambiguated():
    parsed = parse_csv(b"date,amount,amount\n2026-10-01,1,2\n", max_rows=5)
    assert parsed.headers == ["date", "amount", "amount (2)"]


def _opts(**kw):
    base = {
        "date_column": "date",
        "amount_column": "amount",
        "category_column": "category",
        "description_column": "description",
    }
    base.update(kw)
    return ImportOptions(**base)


HEADERS = ["date", "amount", "category", "description"]


def test_validate_rows_classifies_valid_invalid_and_duplicates():
    rows = [
        ["2026-10-01", "-1200.50", "food and groceries", "Market"],  # valid expense
        ["2026-10-01", "350000", "Salary", "October salary"],  # valid income
        ["2026-13-01", "-5", "Food and groceries", "bad date"],  # invalid date
        ["2026-10-02", "abc", "Food and groceries", "bad amount"],  # invalid amount
        ["2026-10-02", "-5", "Unknown", "x"],  # unknown category, no default
        ["2026-10-02", "-5", "Old stuff", "inactive"],  # inactive category
        ["2026-10-02", "-5", "Salary", "wrong kind"],  # income category on expense
        ["2026-10-01", "-1200.50", "Food and groceries", " market "],  # dup of row 1
        ["2026-10-03", "0", "Food and groceries", "zero"],  # zero amount
        ["2026-10-05", "-99.99", "Food and groceries", "Existing"],  # dup of DB row
    ]
    existing = {fingerprint(date(2026, 10, 5), "expense", Decimal("99.99"), "existing")}
    results = validate_rows(
        HEADERS, rows, _opts(), categories=CATS, base_currency="KZT",
        existing_fingerprints=existing,
    )
    statuses = [r.status for r in results]
    assert statuses == [
        "valid", "valid", "invalid", "invalid", "invalid",
        "invalid", "invalid", "duplicate", "invalid", "duplicate",
    ]
    assert results[0].values["type"] == "expense"
    assert results[0].values["amount"] == Decimal("1200.50")
    assert results[1].values["type"] == "income"
    assert "inactive" in results[5].errors[0]
    assert "income category" in results[6].errors[0]
    assert "row 1" in results[7].warnings[0]


def test_default_category_fallback_and_currency_mismatch():
    rows = [
        ["2026-10-01", "-10", "Mystery", "a"],
        ["2026-10-01", "-10", "", "b"],
    ]
    results = validate_rows(
        HEADERS, rows, _opts(default_expense_category_id="c-other"),
        categories=CATS, base_currency="KZT", existing_fingerprints=set(),
    )
    assert [r.status for r in results] == ["valid", "valid"]
    assert results[0].values["category_id"] == "c-other"
    assert results[0].warnings

    headers = [*HEADERS, "currency"]
    results = validate_rows(
        headers, [["2026-10-01", "-10", "Food and groceries", "x", "USD"]],
        _opts(currency_column="currency"), categories=CATS, base_currency="KZT",
        existing_fingerprints=set(),
    )
    assert results[0].status == "invalid"
    assert "mixed currencies" in results[0].errors[0]


def test_type_column_mode_and_dd_mm_yyyy():
    headers = ["Дата", "Сумма", "Тип", "category", "description"]
    rows = [["31.12.2026", "1 000,00", "Расход", "Food and groceries", "Новый год"]]
    opts = ImportOptions(
        date_column="Дата", amount_column="Сумма", type_column="Тип",
        category_column="category", description_column="description",
        date_format="DD.MM.YYYY", decimal_separator=",", amount_mode="type_column",
    )
    assert validate_options(opts, headers) == []
    [result] = validate_rows(
        headers, rows, opts, categories=CATS, base_currency="KZT", existing_fingerprints=set()
    )
    assert result.status == "valid"
    assert result.values["transaction_date"] == date(2026, 12, 31)
    assert result.values["amount"] == Decimal("1000.00")


def test_validate_options_reports_bad_mapping():
    errors = validate_options(_opts(amount_mode="type_column", date_column="nope"), HEADERS)
    assert any("type" in e for e in errors)
    assert any("nope" in e for e in errors)


def test_formula_cells_are_neutralised_in_exports():
    assert safe_cell("=HYPERLINK(\"http://x\")") == "'=HYPERLINK(\"http://x\")"
    assert safe_cell("+cmd") == "'+cmd"
    assert safe_cell("-2+3") == "'-2+3"
    assert safe_cell("@SUM(A1)") == "'@SUM(A1)"
    assert safe_cell("Normal text") == "Normal text"
    # Application-generated numbers are written as plain numbers.
    assert safe_cell(Decimal("-15.50")) == "-15.50"
    assert safe_cell(date(2026, 10, 1)) == "2026-10-01"
    data = build_csv(["description"], [["=1+1"], ["Кофе"]])
    assert data.startswith("﻿".encode())
    text = data.decode("utf-8-sig")
    assert text == "description\r\n'=1+1\r\nКофе\r\n"
