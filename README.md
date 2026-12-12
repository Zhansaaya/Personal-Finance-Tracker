# Ledger — Personal Finance Tracker

A full-stack personal finance tracker for recording income and expenses, keeping monthly budgets, scheduling recurring transactions, importing bank CSV files and understanding where money goes. Built as a portfolio project with production-style concerns: exact money arithmetic, strict per-user data isolation, database-enforced integrity, idempotent background processing and safe CSV handling.

> This is a budgeting and tracking tool. It does not connect to banks, never asks for bank credentials and does not give financial advice.

---

## Contents

[Features](#features) · [Technology](#technology) · [Architecture](#architecture) · [Financial rules](#financial-calculation-rules) · [Getting started](#getting-started) · [Testing](#testing-and-quality-checks) · [CSV import/export](#csv-import-and-export) · [Security](#security-notes) · [Project status](#project-status)

---

## Features

| Area | Status | Notes |
|---|---|---|
| Registration, login, logout, current user | Implemented | Argon2id hashing, server-side sessions in HttpOnly cookies, CSRF double-submit token, rate-limited login/registration |
| Per-user data isolation | Implemented | Every query filters by owner; composite foreign keys make cross-user links impossible in the database itself |
| Transactions CRUD | Implemented | Search, filters (date, type, category, amount), sorting, pagination, notes, payee |
| Categories | Implemented | Defaults per user, create / rename / recolour / deactivate / reactivate; never hard-deleted |
| Dashboard | Implemented | Income, expenses, net cash flow, comparison with the previous period, budget usage, top categories, recent and upcoming items |
| Monthly budgets | Implemented | Overall and per-category, configurable warning threshold, copy from previous month, in-app warnings |
| Recurring transactions | Implemented | Daily/weekly/monthly/yearly with interval, end date, pause/resume/stop, idempotent generation, background worker |
| Reports and charts | Implemented | Income vs expenses, category breakdown, spending/cash-flow trend, budget vs actual, two-month comparison |
| CSV import | Implemented | Upload → preview → column mapping → validation report → confirm; duplicate detection; atomic commit |
| CSV export | Implemented | Filtered transactions, monthly summary, category totals, budget report |
| Light and dark theme | Implemented | |
| Accounts, transfers, opening balances | Planned | Not in this version; there are no transfers to exclude yet |
| Multi-currency with conversion | Planned | Single base currency per user (see [Currency policy](#currency-policy)) |
| Refunds as a separate type | Planned | Record a refund as income in a suitable category for now |
| PDF reports, e-mail notifications | Planned | Warnings are in-app only |

---

## Technology

**Backend:** Python 3.12+, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, PostgreSQL 16 (15+ required), psycopg 3, pwdlib (Argon2), pytest, HTTPX, Ruff.

**Frontend:** React 19, TypeScript (strict), Vite, React Router 7, TanStack Query 5, React Hook Form + Zod, Recharts, react-day-picker, lucide-react icons, Tailwind CSS 4, Vitest + Testing Library, ESLint, Prettier.

**Infrastructure:** Docker Compose (PostgreSQL, API, recurring worker, Nginx-served frontend), environment-based configuration.

---

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        SPA["React SPA<br/>TanStack Query"]
    end
    subgraph Frontend container
        NGINX["Nginx<br/>static files + /api proxy"]
    end
    subgraph Backend
        API["FastAPI /api/v1<br/>auth · CSRF · rate limit"]
        SVC["Services<br/>transactions · budgets · reports<br/>recurring · imports · exports"]
        WORKER["Recurring worker<br/>python -m app.worker"]
    end
    DB[("PostgreSQL<br/>NUMERIC money · composite FKs<br/>Alembic migrations")]

    SPA -- "same-origin HTTPS, cookies" --> NGINX
    NGINX -- "/api/*" --> API
    API --> SVC --> DB
    WORKER --> SVC
```

```
backend/
  app/
    api/v1/        HTTP routes (auth, categories, transactions, budgets, recurring, reports, imports, exports, health)
    api/deps.py    session + CSRF dependencies used by every user route
    core/          config, security, errors, rate limiting
    db/            engine/session
    models.py      SQLAlchemy models (mirror of the migrations)
    schemas.py     Pydantic request/response models
    services/      business logic: money, periods, recurrence, reports, budgets, csv_parsing, csv_export, imports, audit
    cli.py         seed-demo, create-user, process-recurring, purge-imports
    worker.py      scheduler loop for recurring transactions
  alembic/         migrations (0001 is reviewed plain SQL)
  tests/           unit/ (no DB) and integration tests (PostgreSQL)
frontend/
  src/
    api/           typed API client, endpoints, query keys
    app/           router and providers
    components/    UI kit, layout, charts, period picker
    features/      auth, dashboard, transactions, categories, budgets, recurring, reports, imports, settings
    lib/           money and calendar-date helpers (tested)
scripts/           backup/restore, test database init
```

### Database schema summary

| Table | Purpose | Key constraints |
|---|---|---|
| `users` | Accounts and preferences (base currency, time zone, locale) | unique `lower(email)` |
| `sessions` | Server-side sessions; only a SHA-256 hash of the token is stored | unique token hash, expiry, revocation |
| `categories` | Per-user income/expense categories | unique `(user_id, kind, lower(name))`; never deleted, only deactivated |
| `transactions` | Income and expenses | `amount NUMERIC(14,2) > 0`; FK `(category_id, user_id, type) → categories(id, user_id, kind)` so a category must belong to the same user and match the type |
| `budgets` | Monthly limits, overall (`category_id NULL`) or per category | `UNIQUE NULLS NOT DISTINCT (user_id, month, category_id)`; month must be the 1st; category must be an expense category of the same user |
| `recurring_rules` | Schedules (frequency, interval, start/end, next occurrence, status) | same composite category FK |
| `recurring_occurrences` | One row per generated date — the idempotency key | `UNIQUE (rule_id, scheduled_date)` |
| `import_jobs` | Uploaded CSV, mapping, validation summary and counts | partial unique index: one *committed* import per `(user_id, file_sha256)` |
| `audit_events` | Important actions (ids and counts only, never amounts or text) | |

All user-owned tables cascade on user deletion. Deleting an import job or recurring rule keeps its transactions (`ON DELETE SET NULL (column)`).

---

## Financial calculation rules

* **Money** is `NUMERIC(14,2)` in PostgreSQL and `Decimal` in Python. The API sends amounts as strings (`"1250.50"`). Inputs with more than two decimals are rejected, not rounded. The browser never sums money; it only formats server results.
* **Percentages** are rounded half-up to one decimal. A percentage with a zero denominator is **undefined** and returned as `null` (shown as “no baseline”).
* **Income** = sum of `income` transactions in the period; **expenses** = sum of `expense` transactions; **net cash flow** = income − expenses. Net cash flow is not an account balance.
* **Periods** are inclusive calendar-date ranges `[start, end]`. A month is the 1st through its last day. The same definition is used by the API, charts, summaries, budgets and exports. The default period is the current month in the **user's time zone**.
* **Previous period:** a full calendar month compares with the full previous month (October 1–31 vs September 1–30). Any other range compares with the range of equal length immediately before it. Month comparisons with different lengths also show average daily spending.
* **Transaction dates** are stored as `DATE` (no time), so they never shift between days in a different time zone.
* **Budgets** count `expense` transactions whose `transaction_date` falls in the budget month, in the base currency. Income never reduces a budget. There are no pending statuses or transfers in this version, so every stored expense counts. Status: *exceeded* when spent > limit; *nearing* from the warning threshold (default 80 %) up to and including 100 %; otherwise *within*. A zero budget has no percentage, and any spending exceeds it.
* **Editing or deleting** a transaction changes every report immediately, because nothing is pre-aggregated.

### Currency policy

Each user has one base currency (default **KZT**). Every transaction stores its currency explicitly, and the API only accepts the base currency. Reports aggregate only that currency. The base currency can be changed in Settings only before any transactions, budgets or recurring rules exist. Nothing is ever converted: there is no exchange-rate source.

---

## Getting started

### Option A — Docker (recommended)

Requirements: Docker Desktop (Windows/macOS) or Docker Engine with Compose v2.

```bash
git clone https://github.com/Zhansaaya/personal-finance-tracker.git
cd personal-finance-tracker
cp .env.example .env            # Windows PowerShell: Copy-Item .env.example .env
# edit .env and set POSTGRES_PASSWORD to a long random value
docker compose up --build -d
docker compose exec backend python -m app.cli seed-demo   # optional demo data
```

| URL | What |
|---|---|
| http://localhost:8080 | Web app |
| http://localhost:8000/api/v1/docs | API documentation (OpenAPI / Swagger UI) |
| http://localhost:8000/api/v1/health/ready | Readiness (database + migration version) |

The backend container runs `alembic upgrade head` before starting. Migrations are additive; the application itself never creates, drops or overwrites tables or data.

### Option B — directly on your machine

Requirements: Python 3.12+, Node.js 20.19+ (22 recommended), PostgreSQL 15+.

```bash
# database (once)
createuser -P finance          # choose a password
createdb -O finance finance
createdb -O finance finance_test
psql -c "ALTER USER finance CREATEDB"   # migration tests create a scratch database

# backend
cd backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp ../.env.example .env               # set DATABASE_URL / TEST_DATABASE_URL
alembic upgrade head
python -m app.cli seed-demo          # optional
uvicorn app.main:app --reload --port 8000

# recurring worker (separate terminal, optional)
python -m app.worker

# frontend (separate terminal)
cd frontend
npm install
npm run dev                           # http://localhost:5173, /api is proxied to :8000
```

### Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://finance:finance@localhost:5432/finance` | Main database |
| `TEST_DATABASE_URL` | `…/finance_test` | Disposable test database; its name **must** end in `_test` |
| `ENVIRONMENT` | `development` | `development`, `test` or `production` (`seed-demo` refuses to run in production) |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated browser origins allowed to call the API |
| `COOKIE_SECURE` | `false` | Set `true` behind HTTPS |
| `SESSION_TTL_MINUTES` | `720` | Session lifetime |
| `DEFAULT_CURRENCY` / `DEFAULT_TIMEZONE` | `KZT` / `Asia/Almaty` | Defaults for new users |
| `AUTH_RATE_LIMIT_ATTEMPTS` / `AUTH_RATE_LIMIT_WINDOW_SECONDS` | `10` / `300` | Login/registration rate limit per IP (+ email) |
| `CSV_MAX_BYTES` / `CSV_MAX_ROWS` | 2 MB / 5000 | Import limits |
| `MAX_REQUEST_BYTES` | 3 MB | Request body limit |
| `RECURRING_WORKER_INTERVAL_SECONDS` | `900` | How often the worker runs |
| `DEMO_PASSWORD` | *(empty)* | Fixed password for the demo user; otherwise one is generated and printed once |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | | Used by Docker Compose only |

### Migrations

```bash
alembic upgrade head        # apply
alembic downgrade -1        # roll back one step
alembic revision -m "describe change"   # new migration (write it by hand and review it)
```

### Demo data

`python -m app.cli seed-demo [--email demo@example.com]` creates a demo user with six months of **synthetic** transactions, budgets for the current month and three recurring rules. It is idempotent: running it again never duplicates or overwrites data. Set `DEMO_PASSWORD` in `.env` to choose the password; otherwise a random one is printed once. `python -m app.cli create-user --email you@example.com` creates a normal account (prompts for the password).

---

## Testing and quality checks

Backend (from `backend/`, with `TEST_DATABASE_URL` pointing at a `*_test` database):

```bash
pytest                       # unit + integration tests
pytest tests/unit            # pure logic only, no database needed
ruff check . && ruff format --check .
```

With Docker: `docker compose exec backend pytest` and `docker compose exec backend ruff check .`

Frontend (from `frontend/`):

```bash
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build
```

What the backend integration tests cover: registration/login/logout, CSRF, session expiry and revocation, rate limiting; isolation for transactions, categories, budgets, recurring rules, imports, reports and exports (by substituting another user's IDs); CRUD and validation; monetary precision; inactive categories; month, year and leap-year boundaries; the user's time zone for the default month; edits/deletes updating reports and budgets; budget statuses and zero budgets; comparisons with missing categories and different lengths; recurrence without back-fill, month-end catch-up, idempotency, concurrency (4 parallel workers), deleted generated transactions not being regenerated, pause/resume/stop; CSV preview/validation/commit, duplicate detection, double-import prevention, rollback on failure, file type/size limits; export content, filters and formula-injection protection; migrations on an empty database and on a database with existing records.

Frontend tests cover: transaction form validation and payload, API error display, protected routes, dashboard rendering (data, empty state, error + retry, month navigation), budget progress and warnings, transaction filters reaching the API, delete confirmation, CSV import feedback, and the money/date helpers.

---

## CSV import and export

**Import** (Import page): choose a `.csv` file (≤ 2 MB, ≤ 5000 rows; comma, semicolon or tab separated; UTF-8, UTF-16 or Windows-1251, detected automatically or chosen) → check the preview → map columns (date and amount are required; type, category, description, payee, notes and currency are optional) → choose date format, decimal separator and how income/expense is determined (sign of the amount, a type column, or all one type) → review the validation report → confirm.

* Every row is re-validated on the server at commit time.
* Invalid rows (bad date, malformed amount, zero amount, unknown or inactive category, wrong category type, foreign currency) are **rejected and reported**, never imported. Unknown categories can instead go to a default category you choose.
* **Likely duplicates** — same date, type, amount and description/payee as an existing transaction, or as an earlier row in the same file — are skipped unless you tick “Import anyway”.
* All accepted rows are written in **one database transaction**; a failure leaves nothing behind.
* The same file (by SHA-256 of its content) can only be committed once per user.
* Content is treated purely as text; formulas and macros are never evaluated. Abandoned previews are discarded by the worker after two days.

**Export** (Transactions, Budgets and Reports pages): `transactions.csv` (respects the active date, type, category, amount and search filters), `monthly-summary.csv`, `category-totals.csv`, `budget-report.csv`. Format: UTF-8 with BOM (opens correctly in Excel), comma separator, ISO dates (`2026-10-31`), amounts with a dot and two decimals (`1250.50`). Text that a spreadsheet could treat as a formula (starting with `=`, `+`, `-`, `@`, tab or CR) is prefixed with `'`. Exports are limited to 50 000 rows.

---

## Recurring transactions

* A rule never back-fills history. When it is created (or resumed, or its schedule edited) the next occurrence is the first scheduled date **on or after today** in the user's time zone.
* Monthly and yearly dates are computed from the start date, not from the previous occurrence: a rule on the 31st falls on Feb 28/29, Apr 30, … and returns to the 31st; a yearly rule on Feb 29 falls on Feb 28 in non-leap years.
* Generation is idempotent: each date is first claimed in `recurring_occurrences` (`UNIQUE (rule_id, scheduled_date)`), then turned into a transaction. Rules are locked with `FOR UPDATE SKIP LOCKED`, so several workers or a manual run at the same time cannot create duplicates. Deleting a generated transaction does not bring it back.
* Edits affect future occurrences only. Pausing skips the paused interval. “Stop future” ends the rule; deleting it keeps already generated transactions.
* **Scheduling:** the `worker` service (`python -m app.worker`) runs every 15 minutes. You can also trigger processing with **Create due now** on the Recurring page, `POST /api/v1/recurring/process` (current user only), or `python -m app.cli process-recurring` (all users).

---

## Security notes

* Passwords: Argon2id (pwdlib). Login responses are identical for unknown emails and wrong passwords, with timing equalised.
* Sessions: random 256-bit tokens in an HttpOnly, SameSite=Lax cookie (`Secure` when `COOKIE_SECURE=true`); only the hash is stored; sessions expire and are revoked on logout.
* CSRF: double-submit token (`pft_csrf` cookie echoed in `X-CSRF-Token`) required on every state-changing request.
* Authorisation: every route depends on the session; every query filters by `user_id`; foreign resources return 404, the same as missing ones. Composite foreign keys enforce ownership in the database too.
* Rate limiting on login and registration (in-memory, per process).
* Validation with Pydantic on every input; request size limit; CSV size/row limits.
* Errors use one JSON shape `{"error": {"code", "message", "details"}}`; unexpected errors return a generic 500 with an error id; stack traces are only in server logs.
* Logs contain method, path, status and timing only — never bodies, cookies, query strings, passwords, tokens or transaction details. Audit events store ids and counts only.
* CORS is restricted to configured origins; security headers (`nosniff`, `X-Frame-Options`, `Referrer-Policy`, CSP via Nginx) are set.
* Secrets come from environment variables; `.env` is git-ignored; `.env.example` contains placeholders only. All demo data is synthetic.

### Backup and restore

```bash
./scripts/backup.sh                                  # writes backups/finance-YYYYmmdd-HHMMSS.dump
./scripts/restore.sh backups/finance-….dump          # asks for confirmation, replaces the database
```

Backups contain personal financial data: keep them encrypted and outside the repository (`backups/` is git-ignored). On Windows, run the scripts from Git Bash or WSL, or run the `docker compose exec … pg_dump` command they contain directly.

---

## Project status

The application code, migrations, automated tests and Docker setup are complete. What has been executed so far:

| Check | Status |
|---|---|
| Database schema applied to PostgreSQL 16; every constraint exercised (cross-user foreign keys, category/type match, positive amounts, budget uniqueness with `NULLS NOT DISTINCT`, month-start check, case-insensitive category names, `ON DELETE SET NULL (column)`) | ✅ passed |
| Migration `0002` applied to a database with existing rows | ✅ passed |
| Recurring idempotency key (`INSERT … ON CONFLICT DO NOTHING`) and cross-user rejection | ✅ passed |
| Backend unit tests (`tests/unit`: money, rounding, periods, time zones, month/leap boundaries, recurrence, CSV parsing, formula-injection protection, budget rules) — 43 tests | ✅ passed |
| Pydantic request validation (amounts, decimals, dates, passwords, time zones) | ✅ passed |
| Frontend money/date helpers: `tsc --strict` and tests under three time zones | ✅ passed |
| Backend integration tests (`tests/test_*.py`) | ⏳ not yet run |
| `ruff`, `eslint`, `prettier`, full `tsc -b`, `vitest`, `vite build` | ⏳ not yet run |
| `docker compose up` end to end | ⏳ not yet run (compose file validated) |

Rows marked ⏳ will be updated once they have been run; see [Testing and quality checks](#testing-and-quality-checks).

## Known limitations

* The checks marked ⏳ in [Project status](#project-status) have not been run yet.
* Single currency per user; no accounts, transfers, opening balances or refunds type.
* The rate limiter is in-memory; with several API replicas use a shared store (e.g. Redis).
* The worker is a simple interval loop; there is no distributed scheduler or retry queue (processing is idempotent, so a missed run is caught up on the next one).
* Imports are limited to 5000 rows / 2 MB per file; larger statements need to be split.
* Duplicate detection is heuristic (date + type + amount + description/payee).
* The UI is in English; number and date formats follow the user's locale setting.
* The frontend has no lockfile yet; run `npm install` once and commit `package-lock.json`.

## Future improvements

Accounts and transfers with opening balances; multi-currency with a real exchange-rate source and stored rates; refunds and split transactions; attachments for receipts; e-mail or push budget alerts; saved filters; PDF reports; a Redis-backed rate limiter; Playwright end-to-end tests; localisation (Russian, Kazakh).

## Screenshots

Seed the demo user, sign in at http://localhost:8080 and capture the Overview, Transactions, Budgets, Reports and Import pages in both themes. Only use the synthetic demo account for screenshots.

## License

Released under the [MIT License](LICENSE).
