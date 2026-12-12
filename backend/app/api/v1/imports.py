from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import authenticated_user
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.models import ImportJob, User
from app.schemas import (
    ImportCommitIn,
    ImportJobOut,
    ImportMappingIn,
    ImportPreviewOut,
    ImportValidationOut,
)
from app.services import audit
from app.services import imports as service

router = APIRouter(prefix="/imports", tags=["imports"])

ALLOWED_CONTENT_TYPES = {
    "text/csv",
    "text/plain",
    "application/csv",
    "application/vnd.ms-excel",  # what Windows browsers often send for .csv
    "application/octet-stream",
    "",
}


async def _read_limited(upload: UploadFile, limit: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while chunk := await upload.read(64 * 1024):
        size += len(chunk)
        if size > limit:
            raise AppError(413, "file_too_large", f"CSV files are limited to {limit} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("", response_model=list[ImportJobOut])
def list_imports(
    user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> list[ImportJob]:
    return list(
        db.scalars(
            select(ImportJob)
            .where(ImportJob.user_id == user.id, ImportJob.status != "discarded")
            .order_by(ImportJob.created_at.desc())
            .limit(50)
        )
    )


@router.post("/preview", response_model=ImportPreviewOut, status_code=status.HTTP_201_CREATED)
async def preview(
    file: UploadFile = File(...),
    encoding: Literal["auto", "utf-8", "cp1251", "latin-1"] = Form(default="auto"),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> ImportPreviewOut:
    if (file.content_type or "").split(";")[0].strip().lower() not in ALLOWED_CONTENT_TYPES:
        raise AppError(415, "unsupported_file_type", "Only CSV files can be imported")
    data = await _read_limited(file, get_settings().csv_max_bytes)
    job, already = service.create_preview(db, user, file.filename or "upload.csv", data, encoding)
    audit.record(db, user_id=user.id, action="import.upload", entity_type="import_job",
                 entity_id=job.id, metadata={"rows": len(job.rows)})
    db.commit()
    return ImportPreviewOut(
        id=job.id,
        filename=job.filename,
        encoding=job.encoding,
        delimiter=job.delimiter,
        headers=job.headers,
        sample_rows=job.rows[:10],
        total_rows=len(job.rows),
        suggested_mapping=service.suggest_mapping(job.headers),
        already_imported=already,
    )


@router.post("/{job_id}/validate", response_model=ImportValidationOut)
def validate(
    job_id: uuid.UUID,
    mapping: ImportMappingIn,
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> ImportValidationOut:
    result = service.validate(db, user, job_id, mapping)
    db.commit()
    return ImportValidationOut.model_validate(result)


@router.post("/{job_id}/commit", response_model=ImportJobOut)
def commit(
    job_id: uuid.UUID,
    payload: ImportCommitIn,
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> ImportJob:
    job = service.commit(db, user, job_id, payload.include_duplicate_rows)
    audit.record(
        db, user_id=user.id, action="import.commit", entity_type="import_job", entity_id=job.id,
        metadata={
            "imported": job.imported_count,
            "skipped_duplicates": job.skipped_duplicate_count,
            "rejected": job.rejected_count,
        },
    )
    db.commit()
    return job


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def discard(
    job_id: uuid.UUID, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> Response:
    service.discard(db, user, job_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
