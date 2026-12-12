"""CSV decoding, parsing and row validation. Pure functions, no database access.

Uploaded content is only ever treated as text: nothing in a file is evaluated,
and cells that look like spreadsheet formulas are stored as plain strings.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.services.money import AmountError, parse_amount

SUPPORTED_ENCODINGS = ("utf-8", "cp1251", "latin-1")
DATE_FORMATS: dict[str, str] = {
    "YYYY-MM-DD": "%Y-%m-%d",
    "DD.MM.YYYY": "%d.%m.%Y",
    "DD/MM/YYYY": "%d/%m/%Y",
    "MM/DD/YYYY": "%m/%d/%Y",
    "YYYY/MM/DD": "%Y/%m/%d",
}
AMOUNT_MODES = ("type_column", "signed", "all_expense", "all_income")
_TYPE_ALIASES = {
    "income": "income",
    "in": "income",
    "credit": "income",
    "cr": "income",
    "доход": "income",
    "приход": "income",
    "expense": "expense",
    "out": "expense",
    "debit": "expense",
    "dr": "expense",
    "расход": "expense",
}


class CsvFileError(ValueError):
    """The file as a whole cannot be used."""


@dataclass
class ParsedCsv:
    encoding: str
    delimiter: str
    headers: list[str]
    rows: list[list[str]]


def decode_bytes(data: bytes, encoding: str = "auto") -> tuple[str, str]:
    if b"\x00" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise CsvFileError("The file looks binary, not like a CSV text file")
    if encoding != "auto":
        if encoding not in SUPPORTED_ENCODINGS:
            raise CsvFileError(f"Unsupported encoding '{encoding}'")
        try:
            return data.decode("utf-8-sig" if encoding == "utf-8" else encoding), encoding
        except UnicodeDecodeError as exc:
            raise CsvFileError(f"The file is not valid {encoding}") from exc
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16"), "utf-16"
        except UnicodeDecodeError as exc:
            raise CsvFileError("The file is not valid UTF-16") from exc
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    # Common for spreadsheets exported on Russian/Kazakh-locale Windows machines.
    try:
        return data.decode("cp1251"), "cp1251"
    except UnicodeDecodeError as exc:
        raise CsvFileError("Could not detect the file encoding; choose one explicitly") from exc


def detect_delimiter(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        first_line = sample.splitlines()[0] if sample else ""
        counts = {d: first_line.count(d) for d in (",", ";", "\t", "|")}
        best = max(counts, key=lambda d: counts[d])
        return best if counts[best] > 0 else ","


def parse_csv(data: bytes, *, max_rows: int, encoding: str = "auto") -> ParsedCsv:
    text, used_encoding = decode_bytes(data, encoding)
    if not text.strip():
        raise CsvFileError("The file is empty")
    delimiter = detect_delimiter(text[:8192])
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        raw_headers = next(reader)
    except (StopIteration, csv.Error) as exc:
        raise CsvFileError("The header row could not be read") from exc
    headers = _normalise_headers(raw_headers)
    rows: list[list[str]] = []
    try:
        for record in reader:
            if not any(cell.strip() for cell in record):
                continue
            if len(rows) >= max_rows:
                raise CsvFileError(f"The file has more than {max_rows} data rows")
            rows.append([cell.strip() for cell in record])
    except csv.Error as exc:
        raise CsvFileError(f"Malformed CSV near line {reader.line_num}: {exc}") from exc
    if not rows:
        raise CsvFileError("The file has a header row but no data rows")
    return ParsedCsv(encoding=used_encoding, delimiter=delimiter, headers=headers, rows=rows)


def _normalise_headers(raw: list[str]) -> list[str]:
    headers: list[str] = []
    seen: dict[str, int] = {}
    for index, value in enumerate(raw, start=1):
        name = value.strip().lstrip("﻿") or f"Column {index}"
        key = name.lower()
        if key in seen:
            seen[key] += 1
            name = f"{name} ({seen[key]})"
        else:
            seen[key] = 1
        headers.append(name[:100])
    if len(headers) < 2:
        raise CsvFileError("A transaction CSV needs at least a date and an amount column")
    return headers


# --------------------------------------------------------------------------- validation


@dataclass
class CategoryRef:
    id: str
    name: str
    kind: str
    is_active: bool


@dataclass
class ImportOptions:
    date_column: str
    amount_column: str
    date_format: str = "YYYY-MM-DD"
    decimal_separator: str = "."
    amount_mode: str = "signed"
    type_column: str | None = None
    category_column: str | None = None
    description_column: str | None = None
    payee_column: str | None = None
    notes_column: str | None = None
    currency_column: str | None = None
    default_expense_category_id: str | None = None
    default_income_category_id: str | None = None


@dataclass
class RowResult:
    row_number: int  # 1-based data row number (header excluded)
    status: str = "valid"  # valid | invalid | duplicate
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    values: dict[str, Any] | None = None

    def to_json(self) -> dict[str, Any]:
        values = None
        if self.values is not None:
            values = {
                **self.values,
                "amount": str(self.values["amount"]),
                "transaction_date": self.values["transaction_date"].isoformat(),
            }
        return {
            "row_number": self.row_number,
            "status": self.status,
            "errors": self.errors,
            "warnings": self.warnings,
            "values": values,
        }


def normalise_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def fingerprint(tx_date: date, tx_type: str, amount: Decimal, label: str | None) -> str:
    """Key used to spot likely duplicates: same day, type, amount and description/payee."""
    return f"{tx_date.isoformat()}|{tx_type}|{amount}|{normalise_text(label)}"


def validate_options(options: ImportOptions, headers: list[str]) -> list[str]:
    errors: list[str] = []
    if options.date_format not in DATE_FORMATS:
        errors.append(f"Unsupported date format '{options.date_format}'")
    if options.decimal_separator not in (".", ","):
        errors.append("Decimal separator must be '.' or ','")
    if options.amount_mode not in AMOUNT_MODES:
        errors.append(f"Unsupported amount mode '{options.amount_mode}'")
    if options.amount_mode == "type_column" and not options.type_column:
        errors.append("Choose the column that holds the transaction type")
    for label, column in (
        ("date", options.date_column),
        ("amount", options.amount_column),
        ("type", options.type_column),
        ("category", options.category_column),
        ("description", options.description_column),
        ("payee", options.payee_column),
        ("notes", options.notes_column),
        ("currency", options.currency_column),
    ):
        if column is not None and column not in headers:
            errors.append(f"Mapped {label} column '{column}' is not in the file")
    return errors


def validate_rows(
    headers: list[str],
    rows: list[list[str]],
    options: ImportOptions,
    *,
    categories: Iterable[CategoryRef],
    base_currency: str,
    existing_fingerprints: set[str],
) -> list[RowResult]:
    """Validate every row. Never raises for row-level problems; they are reported."""
    index = {name: i for i, name in enumerate(headers)}
    by_name: dict[tuple[str, str], CategoryRef] = {}
    by_id: dict[str, CategoryRef] = {}
    for cat in categories:
        by_name[(cat.kind, normalise_text(cat.name))] = cat
        by_id[cat.id] = cat
    defaults = {
        "expense": by_id.get(options.default_expense_category_id or ""),
        "income": by_id.get(options.default_income_category_id or ""),
    }
    seen_in_file: dict[str, int] = {}
    results: list[RowResult] = []

    for number, row in enumerate(rows, start=1):
        result = RowResult(row_number=number)
        if len(row) > len(headers):
            extra = row[len(headers) :]
            if any(cell for cell in extra):
                result.errors.append(
                    f"Row has {len(row)} cells but the header has {len(headers)}"
                )

        def cell(column: str | None, _row: list[str] = row) -> str:
            if column is None:
                return ""
            i = index[column]
            return _row[i] if i < len(_row) else ""

        tx_date = _parse_date(cell(options.date_column), options.date_format, result)
        amount = None
        try:
            amount = parse_amount(cell(options.amount_column), options.decimal_separator)
        except AmountError as exc:
            result.errors.append(str(exc))

        tx_type = None
        if amount is not None:
            tx_type, amount = _resolve_type(amount, cell(options.type_column), options, result)

        currency = cell(options.currency_column).upper() or base_currency
        if currency != base_currency:
            result.errors.append(
                f"Currency {currency} differs from your base currency {base_currency}; "
                "mixed currencies are not supported"
            )

        category = None
        if tx_type is not None:
            category = _resolve_category(
                cell(options.category_column), tx_type, by_name, defaults, result
            )

        description = cell(options.description_column)[:255] or None
        payee = cell(options.payee_column)[:120] or None
        notes = cell(options.notes_column)[:2000] or None

        if result.errors or tx_date is None or amount is None or tx_type is None or not category:
            result.status = "invalid"
            if not result.errors:
                result.errors.append("Row could not be validated")
            results.append(result)
            continue

        result.values = {
            "transaction_date": tx_date,
            "type": tx_type,
            "amount": amount,
            "currency": currency,
            "category_id": category.id,
            "category_name": category.name,
            "description": description,
            "payee": payee,
            "notes": notes,
        }
        key = fingerprint(tx_date, tx_type, amount, description or payee)
        if key in existing_fingerprints:
            result.status = "duplicate"
            result.warnings.append(
                "A transaction with the same date, type, amount and description already exists"
            )
        elif key in seen_in_file:
            result.status = "duplicate"
            result.warnings.append(f"Same as row {seen_in_file[key]} in this file")
        else:
            seen_in_file[key] = number
        results.append(result)
    return results


def _parse_date(raw: str, fmt_key: str, result: RowResult) -> date | None:
    if not raw:
        result.errors.append("Date is empty")
        return None
    fmt = DATE_FORMATS.get(fmt_key)
    if fmt is None:
        result.errors.append("Unsupported date format")
        return None
    try:
        # Calendar date only; no time zone is involved.
        parsed = datetime.strptime(raw, fmt).date()
    except ValueError:
        result.errors.append(f"Date '{raw}' does not match format {fmt_key}")
        return None
    if not (date(1970, 1, 1) <= parsed <= date(2100, 12, 31)):
        result.errors.append(f"Date '{raw}' is outside the supported range")
        return None
    return parsed


def _resolve_type(
    amount: Decimal, raw_type: str, options: ImportOptions, result: RowResult
) -> tuple[str | None, Decimal]:
    if options.amount_mode == "type_column":
        tx_type = _TYPE_ALIASES.get(normalise_text(raw_type))
        if tx_type is None:
            result.errors.append(f"Unknown transaction type '{raw_type}'")
            return None, amount
        amount = abs(amount)
    elif options.amount_mode == "signed":
        tx_type = "expense" if amount < 0 else "income"
        amount = abs(amount)
    elif options.amount_mode == "all_expense":
        if amount < 0:
            result.warnings.append("Negative amount treated as an expense of the same size")
        tx_type, amount = "expense", abs(amount)
    else:
        if amount < 0:
            result.warnings.append("Negative amount treated as income of the same size")
        tx_type, amount = "income", abs(amount)
    if amount == 0:
        result.errors.append("Amount must be greater than zero")
        return None, amount
    return tx_type, amount


def _resolve_category(
    raw: str,
    tx_type: str,
    by_name: Mapping[tuple[str, str], CategoryRef],
    defaults: Mapping[str, CategoryRef | None],
    result: RowResult,
) -> CategoryRef | None:
    if raw:
        found = by_name.get((tx_type, normalise_text(raw)))
        if found is None:
            other = "income" if tx_type == "expense" else "expense"
            if (other, normalise_text(raw)) in by_name:
                result.errors.append(f"Category '{raw}' is an {other} category")
                return None
            fallback = defaults.get(tx_type)
            if fallback is None:
                result.errors.append(f"Unknown {tx_type} category '{raw}'")
                return None
            result.warnings.append(f"Unknown category '{raw}'; using '{fallback.name}'")
            found = fallback
        if not found.is_active:
            result.errors.append(f"Category '{found.name}' is inactive")
            return None
        return found
    fallback = defaults.get(tx_type)
    if fallback is None:
        result.errors.append("Category is empty and no default category was chosen")
        return None
    if not fallback.is_active:
        result.errors.append(f"Default category '{fallback.name}' is inactive")
        return None
    return fallback
