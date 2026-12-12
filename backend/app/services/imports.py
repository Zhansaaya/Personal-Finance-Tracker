"""CSV import workflow: upload -> preview -> map & validate -> commit.

Strategy (documented in README):
* The server re-validates every row at commit time; the client's view is never trusted.
* Invalid rows are rejected and reported; they are never imported.
* Likely duplicates (same date, type, amount and description/payee as an existing
  transaction or an earlier row in the same file) are skipped unless the user
  explicitly lists their row numbers.
* All accepted rows are inserted in a single database transaction together with the
  job status change, so a failure leaves no partially imported data.
* A file whose content hash was already committed by the same user cannot be
  committed again (also enforced by a partial unique index).
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, bad_request, conflict, not_found
from app.models import Category, ImportJob, Transaction, User
from app.schemas import ImportMappingIn
from app.services import transactions as tx_service
from app.services.csv_parsing import (
    CategoryRef,
    CsvFileError,
    ImportOptions,
    RowResult,
    parse_csv,
    validate_options,
    validate_rows,
)

_SUGGEST = {
    "date_column": r"^(date|дата|transaction date|posted|день)",
    "amount_column": r"^(amount|sum|сумма|value|amt)",
    "type_column": r"^(type|тип|direction|вид)",
    "category_column": r"^(category|категория)",
    "description_column": r"^(description|описание|details|memo|назначение|comment)",
    "payee_column": r"^(payee|merchant|получатель|контрагент|counterparty)",
    "notes_column": r"^(notes?|примечание|заметк)",
    "currency_column": r"^(currency|валюта|ccy)",
}


def suggest_mapping(headers: list[str]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for key, pattern in _SUGGEST.items():
        out[key] = next((h for h in headers if re.search(pattern, h.strip().lower())), None)
    return out


def _owned_job(db: Session, user: User, job_id: uuid.UUID) -> ImportJob:
    job = db.scalar(select(ImportJob).where(ImportJob.id == job_id, ImportJob.user_id == user.id))
    if job is None:
        raise not_found("Import")
    return job


def _already_committed(db: Session, user: User, digest: str) -> bool:
    return (
        db.scalar(
            select(ImportJob.id).where(
                ImportJob.user_id == user.id,
                ImportJob.file_sha256 == digest,
                ImportJob.status == "committed",
            )
        )
        is not None
    )


def create_preview(
    db: Session, user: User, filename: str, data: bytes, encoding: str = "auto"
) -> tuple[ImportJob, bool]:
    settings = get_settings()
    if len(data) > settings.csv_max_bytes:
        raise AppError(
            413, "file_too_large", f"CSV files are limited to {settings.csv_max_bytes} bytes"
        )
    if not filename.lower().endswith((".csv", ".txt")):
        raise AppError(415, "unsupported_file_type", "Only .csv files can be imported")
    try:
        parsed = parse_csv(data, max_rows=settings.csv_max_rows, encoding=encoding)
    except CsvFileError as exc:
        raise bad_request(str(exc), code="invalid_csv") from exc
    digest = hashlib.sha256(data).hexdigest()
    job = ImportJob(
        user_id=user.id,
        filename=filename[-255:],
        file_sha256=digest,
        file_size=len(data),
        encoding=parsed.encoding,
        delimiter=parsed.delimiter,
        headers=parsed.headers,
        rows=parsed.rows,
        status="uploaded",
    )
    db.add(job)
    db.flush()
    return job, _already_committed(db, user, digest)


def _options(mapping: ImportMappingIn) -> ImportOptions:
    data = mapping.model_dump()
    for key in ("default_expense_category_id", "default_income_category_id"):
        data[key] = str(data[key]) if data[key] else None
    return ImportOptions(**data)


def _run_validation(
    db: Session, user: User, job: ImportJob, mapping: ImportMappingIn
) -> list[RowResult]:
    options = _options(mapping)
    errors = validate_options(options, job.headers)
    for key, kind in (
        (options.default_expense_category_id, "expense"),
        (options.default_income_category_id, "income"),
    ):
        if key:
            cat = db.scalar(
                select(Category).where(
                    Category.id == uuid.UUID(key), Category.user_id == user.id
                )
            )
            if cat is None or cat.kind != kind:
                errors.append(f"Default {kind} category is not one of your {kind} categories")
    if errors:
        raise bad_request("The column mapping is invalid", details=errors, code="invalid_mapping")

    categories = [
        CategoryRef(id=str(c.id), name=c.name, kind=c.kind, is_active=c.is_active)
        for c in db.scalars(select(Category).where(Category.user_id == user.id))
    ]
    # Duplicate lookup only needs the date window the file could touch.
    results = validate_rows(
        job.headers,
        job.rows,
        options,
        categories=categories,
        base_currency=user.base_currency,
        existing_fingerprints=set(),
    )
    dates = [r.values["transaction_date"] for r in results if r.values]
    if dates:
        existing = tx_service.existing_fingerprints(db, user, min(dates), max(dates))
        if existing:
            results = validate_rows(
                job.headers,
                job.rows,
                options,
                categories=categories,
                base_currency=user.base_currency,
                existing_fingerprints=existing,
            )
    return results


def validate(
    db: Session, user: User, job_id: uuid.UUID, mapping: ImportMappingIn
) -> dict[str, Any]:
    job = _owned_job(db, user, job_id)
    if job.status in ("committed", "discarded"):
        raise conflict(f"This import is already {job.status}")
    results = _run_validation(db, user, job, mapping)
    summary = _summarise(results)
    job.mapping = mapping.model_dump(mode="json")
    job.validation = summary
    job.status = "validated"
    db.flush()
    return {
        "id": job.id,
        "status": job.status,
        "total_rows": len(results),
        **summary,
        "rows": [
            {**r.to_json(), "raw": job.rows[r.row_number - 1]} for r in results
        ],
    }


def _summarise(results: list[RowResult]) -> dict[str, int]:
    return {
        "valid_count": sum(r.status == "valid" for r in results),
        "invalid_count": sum(r.status == "invalid" for r in results),
        "duplicate_count": sum(r.status == "duplicate" for r in results),
    }


def commit(
    db: Session, user: User, job_id: uuid.UUID, include_duplicate_rows: list[int]
) -> ImportJob:
    job = _owned_job(db, user, job_id)
    if job.status != "validated" or job.mapping is None:
        raise conflict("Validate the column mapping before importing")
    if _already_committed(db, user, job.file_sha256):
        raise conflict("This exact file has already been imported")
    # Re-validate on the server with the stored mapping; never trust earlier output.
    results = _run_validation(db, user, job, ImportMappingIn.model_validate(job.mapping))
    include = set(include_duplicate_rows)
    imported = skipped = rejected = 0
    for result in results:
        if result.status == "invalid":
            rejected += 1
            continue
        if result.status == "duplicate" and result.row_number not in include:
            skipped += 1
            continue
        values = result.values or {}
        db.add(
            Transaction(
                user_id=user.id,
                type=values["type"],
                amount=values["amount"],
                currency=values["currency"],
                category_id=uuid.UUID(values["category_id"]),
                transaction_date=values["transaction_date"],
                description=values["description"],
                payee=values["payee"],
                notes=values["notes"],
                import_job_id=job.id,
            )
        )
        imported += 1
    if imported == 0:
        raise bad_request("There are no rows to import", code="nothing_to_import")
    job.status = "committed"
    job.imported_count = imported
    job.skipped_duplicate_count = skipped
    job.rejected_count = rejected
    job.committed_at = datetime.now(UTC)
    db.flush()
    return job


def discard(db: Session, user: User, job_id: uuid.UUID) -> None:
    job = _owned_job(db, user, job_id)
    if job.status == "committed":
        raise conflict("A committed import cannot be discarded; delete its transactions instead")
    job.status = "discarded"
    job.rows = []


def purge_stale_previews(db: Session, older_than: timedelta = timedelta(days=2)) -> int:
    """Drop raw row data of uploads that were never committed (privacy hygiene)."""
    cutoff = datetime.now(UTC) - older_than
    jobs = db.scalars(
        select(ImportJob).where(
            ImportJob.status.in_(("uploaded", "validated")), ImportJob.created_at < cutoff
        )
    ).all()
    for job in jobs:
        job.status = "discarded"
        job.rows = []
    return len(jobs)

