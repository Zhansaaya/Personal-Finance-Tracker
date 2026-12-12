"""Pydantic request/response schemas.

Monetary values are ``Decimal`` and are serialised as strings (e.g. ``"1250.00"``) so
that no client ever has to round-trip money through binary floating point.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

TxType = Literal["income", "expense"]
Frequency = Literal["daily", "weekly", "monthly", "yearly"]

PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
NonNegativeMoney = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
MonthStr = Annotated[str, Field(pattern=MONTH_PATTERN, examples=["2026-10"])]
HexColor = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def _limited(max_length: int):
    return Annotated[
        Annotated[str, Field(max_length=max_length)] | None, BeforeValidator(_blank_to_none)
    ]


Text40 = _limited(40)
Text80 = _limited(80)
Text120 = _limited(120)
Text255 = _limited(255)
Text2000 = _limited(2000)
Name60 = Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=60)]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ----------------------------------------------------------------------------- users


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    display_name: Text80 = None

    @field_validator("password")
    @classmethod
    def _password_strength(cls, value: str) -> str:
        if not (re.search(r"[A-Za-z]", value) and re.search(r"\d", value)):
            raise ValueError("Password must contain at least one letter and one digit")
        return value


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(ORMModel):
    id: uuid.UUID
    email: str
    display_name: str | None
    base_currency: str
    timezone: str
    locale: str
    created_at: datetime


class SessionOut(BaseModel):
    user: UserOut
    csrf_token: str
    expires_at: datetime


class UserPreferencesUpdate(BaseModel):
    display_name: Text80 = None
    timezone: str | None = None
    locale: Annotated[str, Field(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")] | None = None
    base_currency: Currency | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown time zone") from exc
        return value


# ------------------------------------------------------------------------ categories


class CategoryIn(BaseModel):
    name: Name60
    kind: TxType
    color: HexColor | None = None
    icon: Text40 = None


class CategoryUpdate(BaseModel):
    name: Name60 | None = None
    color: HexColor | None = None
    icon: Text40 = None
    is_active: bool | None = None


class CategoryOut(ORMModel):
    id: uuid.UUID
    name: str
    kind: TxType
    color: str | None
    icon: str | None
    is_active: bool
    is_default: bool


class CategoryBrief(ORMModel):
    id: uuid.UUID
    name: str
    kind: TxType
    color: str | None
    icon: str | None
    is_active: bool


# ---------------------------------------------------------------------- transactions


class TransactionIn(BaseModel):
    type: TxType
    amount: PositiveMoney
    currency: Currency | None = None  # defaults to the user's base currency
    category_id: uuid.UUID
    transaction_date: date
    description: Text255 = None
    payee: Text120 = None
    notes: Text2000 = None


class TransactionUpdate(BaseModel):
    type: TxType | None = None
    amount: PositiveMoney | None = None
    category_id: uuid.UUID | None = None
    transaction_date: date | None = None
    description: Text255 = None
    payee: Text120 = None
    notes: Text2000 = None


class TransactionOut(ORMModel):
    id: uuid.UUID
    type: TxType
    amount: Decimal
    currency: str
    category: CategoryBrief
    transaction_date: date
    description: str | None
    payee: str | None
    notes: str | None
    import_job_id: uuid.UUID | None
    recurring_rule_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class TransactionPage(BaseModel):
    items: list[TransactionOut]
    total: int
    page: int
    page_size: int


# --------------------------------------------------------------------------- budgets


class BudgetIn(BaseModel):
    month: MonthStr
    category_id: uuid.UUID | None = None  # None = overall monthly budget
    amount: NonNegativeMoney
    warn_threshold_pct: int = Field(default=80, ge=1, le=100)


class BudgetUpdate(BaseModel):
    amount: NonNegativeMoney | None = None
    warn_threshold_pct: int | None = Field(default=None, ge=1, le=100)


BudgetStatusLiteral = Literal["within", "nearing", "exceeded"]


class BudgetStatusOut(BaseModel):
    id: uuid.UUID
    month: MonthStr
    category: CategoryBrief | None
    amount: Decimal
    currency: str
    warn_threshold_pct: int
    spent: Decimal
    remaining: Decimal
    percent_used: Decimal | None
    status: BudgetStatusLiteral


class BudgetCopyIn(BaseModel):
    from_month: MonthStr
    to_month: MonthStr


# ------------------------------------------------------------------------- recurring


class RecurringIn(BaseModel):
    type: TxType
    amount: PositiveMoney
    category_id: uuid.UUID
    description: Text255 = None
    payee: Text120 = None
    frequency: Frequency
    interval_count: int = Field(default=1, ge=1, le=365)
    start_date: date
    end_date: date | None = None

    @model_validator(mode="after")
    def _dates(self) -> RecurringIn:
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("End date must not be before start date")
        return self


class RecurringUpdate(BaseModel):
    amount: PositiveMoney | None = None
    category_id: uuid.UUID | None = None
    description: Text255 = None
    payee: Text120 = None
    frequency: Frequency | None = None
    interval_count: int | None = Field(default=None, ge=1, le=365)
    start_date: date | None = None
    end_date: date | None = None
    clear_end_date: bool = False


class RecurringOut(ORMModel):
    id: uuid.UUID
    type: TxType
    amount: Decimal
    currency: str
    category: CategoryBrief
    description: str | None
    payee: str | None
    frequency: Frequency
    interval_count: int
    start_date: date
    end_date: date | None
    next_occurrence: date | None
    status: Literal["active", "paused", "ended"]
    created_at: datetime


class UpcomingOut(BaseModel):
    rule_id: uuid.UUID
    date: date
    type: TxType
    amount: Decimal
    currency: str
    description: str | None
    category: CategoryBrief


class ProcessResultOut(BaseModel):
    generated: int
    rules_processed: int


# --------------------------------------------------------------------------- reports


class ChangeOut(BaseModel):
    absolute: Decimal
    percent: Decimal | None
    direction: Literal["up", "down", "flat"]


class PeriodOut(BaseModel):
    start: date
    end: date
    days: int


class TotalsOut(BaseModel):
    income: Decimal
    expense: Decimal
    net: Decimal
    transaction_count: int


class SummaryOut(BaseModel):
    currency: str
    period: PeriodOut
    previous_period: PeriodOut
    current: TotalsOut
    previous: TotalsOut
    income_change: ChangeOut
    expense_change: ChangeOut
    net_change: ChangeOut
    previous_has_data: bool


class CategoryTotalOut(BaseModel):
    category: CategoryBrief
    total: Decimal
    share_percent: Decimal | None
    transaction_count: int


class CategoryBreakdownOut(BaseModel):
    currency: str
    period: PeriodOut
    type: TxType
    total: Decimal
    items: list[CategoryTotalOut]


class CashflowPointOut(BaseModel):
    start: date
    end: date
    income: Decimal
    expense: Decimal
    net: Decimal


class CashflowOut(BaseModel):
    currency: str
    period: PeriodOut
    granularity: Literal["day", "week", "month"]
    points: list[CashflowPointOut]


class BudgetReportOut(BaseModel):
    month: MonthStr
    currency: str
    overall: BudgetStatusOut | None
    categories: list[BudgetStatusOut]
    unbudgeted_spending: Decimal
    total_spent: Decimal


class CategoryComparisonOut(BaseModel):
    category: CategoryBrief
    a: Decimal
    b: Decimal
    change: ChangeOut
    only_in: Literal["a", "b"] | None


class ComparisonOut(BaseModel):
    currency: str
    period_a: PeriodOut
    period_b: PeriodOut
    a: TotalsOut
    b: TotalsOut
    income_change: ChangeOut
    expense_change: ChangeOut
    net_change: ChangeOut
    average_daily_expense_a: Decimal
    average_daily_expense_b: Decimal
    different_lengths: bool
    categories: list[CategoryComparisonOut]
    budget_a: BudgetReportOut | None
    budget_b: BudgetReportOut | None
    notes: list[str]


class DashboardOut(BaseModel):
    summary: SummaryOut
    top_expense_categories: list[CategoryTotalOut]
    recent_transactions: list[TransactionOut]
    upcoming: list[UpcomingOut]
    budget: BudgetReportOut | None
    has_any_transactions: bool


# --------------------------------------------------------------------------- imports


class ImportPreviewOut(BaseModel):
    id: uuid.UUID
    filename: str
    encoding: str
    delimiter: str
    headers: list[str]
    sample_rows: list[list[str]]
    total_rows: int
    suggested_mapping: dict[str, str | None]
    already_imported: bool


class ImportMappingIn(BaseModel):
    date_column: str
    amount_column: str
    date_format: Literal["YYYY-MM-DD", "DD.MM.YYYY", "DD/MM/YYYY", "MM/DD/YYYY", "YYYY/MM/DD"]
    decimal_separator: Literal[".", ","] = "."
    amount_mode: Literal["type_column", "signed", "all_expense", "all_income"] = "signed"
    type_column: str | None = None
    category_column: str | None = None
    description_column: str | None = None
    payee_column: str | None = None
    notes_column: str | None = None
    currency_column: str | None = None
    default_expense_category_id: uuid.UUID | None = None
    default_income_category_id: uuid.UUID | None = None


class ImportRowOut(BaseModel):
    row_number: int
    status: Literal["valid", "invalid", "duplicate"]
    errors: list[str]
    warnings: list[str]
    values: dict[str, str | None] | None
    raw: list[str]


class ImportValidationOut(BaseModel):
    id: uuid.UUID
    status: str
    total_rows: int
    valid_count: int
    invalid_count: int
    duplicate_count: int
    rows: list[ImportRowOut]


class ImportCommitIn(BaseModel):
    # Duplicates are skipped unless their row numbers are listed here explicitly.
    include_duplicate_rows: list[int] = Field(default_factory=list, max_length=5000)


class ImportJobOut(ORMModel):
    id: uuid.UUID
    filename: str
    status: str
    imported_count: int
    skipped_duplicate_count: int
    rejected_count: int
    created_at: datetime
    committed_at: datetime | None
