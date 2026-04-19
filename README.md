[README.md](https://github.com/user-attachments/files/26870759/README.md)
# Exact Capital — Asset Management Tool

Internal compliance and rent-reconciliation system for Exact Capital
Group's affordable housing portfolio (NYC, NJ, GA, FL). Tracks LIHTC
and HUD/HPD restrictions at the unit level, certifies households
against the binding restriction, and produces monthly rent
reconciliation reports.

This is an **internal tool**, not a customer-facing product. It is
optimized for correctness, auditability, and reproducibility over
UX polish.

---

## Status

| Area                          | Status        |
|-------------------------------|---------------|
| Schema (4 migrations)         | Complete      |
| Rule engine — LIHTC           | Functional v1 |
| Rule engine — HPD 15/15       | Not started   |
| Rule engine — HUD HAP         | Not started   |
| Certification workflow        | Complete      |
| Rent reconciliation workflow  | Complete      |
| HUD MTSP AMI loader           | Functional    |
| Real AMI data loaded          | No            |
| HTTP API                      | Not started   |
| User interface                | Not started   |
| Tests passing                 | 85/85         |

The compliance core works end-to-end for LIHTC scenarios. Everything
non-LIHTC currently raises `NotImplementedError` from the dispatcher
by design, rather than silently producing wrong answers.

---

## What's built

### Data model (4 Alembic migrations, 17 tables)

```
001_core_entities                entity, property, building, unit
002_restrictions_and_ami         ami_table, ami_limit, program_rule, unit_restriction
003_tenancy_and_compliance       household, household_member, lease,
                                 income_certification, compliance_event
004_rent_reconciliation          rent_schedule, rent_collection, rent_reconciliation
```

Key design decisions:
- A unit can carry **multiple overlapping restrictions** (LIHTC + HPD,
  etc.). Each is its own row in `unit_restriction`. The rule engine
  finds the binding one at determination time. We never collapse
  layered restrictions into a single synthetic tier.
- AMI tables are **immutable**. New HUD publication = new
  `ami_table` row. Existing certifications keep pointing at their
  original table forever, so audits remain reconstructible.
- `income_certification` stores the rule engine's full result as
  JSONB plus FKs to the exact AMI table, AMI limit row, and
  restriction used. Any historical determination can be rebuilt from
  this row alone.
- `rent_reconciliation` is a **derived** view (recomputable). The
  three input tables (`rent_schedule`, `lease`, `rent_collection`)
  are independent and authoritative.

See `DATA_MODEL.md` for the full schema spec.

### Rule engine (`app/rules/`)

Pure-functional, no database access, no globals. Every input passed
in explicitly. The dispatcher (`engine.py`) loads the right module
per program; concrete rules live in `lihtc_v1.py`. The protocol
each program must implement is in `types.py`.

**Currently registered:** `LIHTC_9` and `LIHTC_4` (both use
`lihtc_v1`). HPD, HUD, HDC raise `NotImplementedError` until rule
modules are written for them.

The LIHTC v1 module covers the 80% case: initial income qualification
and rent-cap math. It does **not** cover the next-available-unit rule,
the available-unit rule, the 140% over-income provisions, student
status restrictions, or recertification waivers. **Do not use this
module's output for IRS 8609 / 8823 reporting** without counsel review
(Goldstein Hall) and additional rule modules for the missing pieces.

### Persistence services (`app/services/certification.py`)

Bridges the engine's output dataclasses to ORM rows. Handles the
careful bits — Decimal-to-string serialization (never float, would
lose pennies), date and Enum encoding for JSONB. Refuses to do any
compliance reasoning of its own.

### Workflows (`app/workflows/`)

The orchestrators that combine engine, services, and database
sessions. Three workflows:

- **`certify_household`** — given a lease and an income figure,
  fetches active restrictions and AMI data, dispatches to the engine,
  persists an `income_certification` and a `compliance_event`. Refuses
  with `CertificationDataError` if any required reference data is missing.
- **`schedule_rent.schedule_unit_month`** — computes the maximum
  allowable rent for a unit-month and writes a `rent_schedule` row.
  Idempotent.
- **`reconcile_rent.reconcile_unit_month`** — compares the schedule,
  active lease, and `rent_collection` row; writes a
  `rent_reconciliation` row with signed variances and a flag array
  (`over_max_rent`, `under_billed`, `arrears`, `vacant_set_aside`,
  etc.). Recomputable — re-running replaces the prior row.

### Scripts (`scripts/`)

- **`seed_portfolio.py`** — loads four real properties (Blondell
  Commons, Aspen Stratford, East Medinah Phase 2, Skyline) with a
  handful of sample units. Idempotent; safe to run repeatedly.
- **`load_ami.py`** — reads HUD's MTSP Income Limits Excel files into
  `ami_table` / `ami_limit`. Computes max gross rents from income
  limits using IRC §42(g)(2) imputed-household-size convention
  (1.5 × bedrooms, studio = 1). Refuses to overwrite existing tables.
  CLI takes MSA filters and lets you derive lower tiers (30%, 40%)
  from the published 50% base.
- **`demo_engine.py`** — runs the rule engine through three layered
  scenarios and prints the results. No database needed; useful for
  showing what the engine produces.
- **`demo_reconciliation.py`** — builds three units (clean, over-cap,
  vacant) in a transaction, runs schedule + reconcile, and prints a
  monthly report. Rolls back at the end so the database stays clean.

### Tests (`tests/`, 85 total)

Three layers of testing, all green:

- **Unit tests** for the rule engine (24 tests, including hypothesis
  property-based tests that run hundreds of randomly-generated input
  combinations against invariants like "rent is never negative" and
  "qualifies iff income ≤ limit").
- **Service tests** for the persistence helpers (14 tests verifying
  Decimal-as-string serialization, JSONB round-trips, etc.).
- **Integration tests** against real Postgres (47 tests across the
  workflow and loader modules). These actually write rows, read them
  back, and verify the values land correctly with all the constraints,
  cascades, and JSONB indexes in play.

A session-scoped autouse fixture in `tests/conftest.py` wipes the
test database before any test runs (gated on `DATABASE_URL` containing
the word "test" — never touches production).

---

## Setup

### Prerequisites

- Python 3.12+
- PostgreSQL 16 (other versions probably work; 16 is what's tested)
- A Postgres role and database for development

### Install

```bash
# From the project root
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Database setup

Create the dev and test databases (any superuser will do):

```bash
createuser exact --pwprompt --createdb
createdb -O exact exact_am
createdb -O exact exact_am_test
```

Apply migrations:

```bash
DATABASE_URL='postgresql+psycopg://exact:exact@localhost:5432/exact_am' \
    alembic upgrade head
```

You should see all four migrations apply cleanly. Verify with:

```bash
psql exact_am -c "\dt"
```

You should see 17 tables plus `alembic_version`.

### Seed the portfolio

```bash
DATABASE_URL='postgresql+psycopg://exact:exact@localhost:5432/exact_am' \
    python -m scripts.seed_portfolio
```

This inserts Exact Capital Group LLC plus four project entities and
their default buildings/units. Safe to run multiple times.

### Load AMI data

Download HUD's MTSP Income Limits Excel file from
<https://www.huduser.gov/portal/datasets/mtsp.html>.

```bash
DATABASE_URL='...' python -m scripts.load_ami \
    /path/to/MTSP-Income-Limits-FY2025.xlsx \
    --effective-date 2025-04-01 \
    --version-label "HUD FY2025 {area_name} MTSP" \
    --msa 12060 \
    --msa 35620 \
    --derive-tier 30 \
    --derive-tier 40 \
    --source-url "https://www.huduser.gov/portal/datasets/mtsp.html"
```

`--msa` filters to the CBSA codes you operate in (12060 = Atlanta,
35620 = NY-Newark-Jersey City). Drop the `--msa` flags entirely to
load all 3,000+ areas.

`--derive-tier` derives lower tiers from the published 50% base —
HUD publishes 50%, 60%, and 80% directly; 30% and 40% are commonly
derived as fixed fractions of the VLI.

### Run the tests

```bash
# Unit tests only (no DB needed)
pytest tests/

# Full suite with integration tests
DATABASE_URL='postgresql+psycopg://exact:exact@localhost:5432/exact_am_test' \
    pytest tests/
```

All 85 should pass. The suite takes about 5 seconds.

---

## Common operations

### Certify a household

```python
from datetime import date
from decimal import Decimal
from app.db.session import SessionLocal
from app.workflows.certify_household import certify_household

with SessionLocal() as session:
    result = certify_household(
        session,
        lease_id=lease_uuid,                          # existing Lease.id
        cert_type="initial",                          # or "annual" / "interim"
        cert_effective_date=date(2026, 4, 18),
        total_household_income=Decimal("42000.00"),
        household_size_at_cert=2,
        certified_by="m.callaghan",
        source_documents=["w2-2025.pdf", "paystubs-q1.pdf"],
    )
    session.commit()

    print(f"Qualifies: {result.certification.qualifies}")
    print(f"Binding tier: {result.certification.qualified_for_tier}")
```

The workflow handles fetching active restrictions, picking the right
AMI table for the period, dispatching to the rule engine, and writing
both the `IncomeCertification` and the `ComplianceEvent`.

### Schedule and reconcile a unit-month

```python
from app.workflows.schedule_rent import schedule_unit_month
from app.workflows.reconcile_rent import reconcile_unit_month

with SessionLocal() as session:
    # Compute the allowable rent for April 2026
    schedule_unit_month(
        session, unit_id=unit_uuid, period_start=date(2026, 4, 1),
    )
    # ...separately, the PM-system import populates rent_collection...

    # Now reconcile
    result = reconcile_unit_month(
        session, unit_id=unit_uuid, period_start=date(2026, 4, 1),
    )
    session.commit()

    print(f"Flags: {list(result.flags)}")
```

### Run the demos

Quick sanity check that the engine produces correct math:

```bash
python -m scripts.demo_engine
```

Full end-to-end reconciliation against a temporary in-transaction
portfolio:

```bash
DATABASE_URL='...test...' python -m scripts.demo_reconciliation
```

The reconciliation demo prints a report with three units (clean,
over-cap, vacant) and rolls back its transaction, so the database
is untouched.

---

## Project structure

```
exact-am-tool/
├── CLAUDE.md                  Domain vocabulary + coding conventions for AI assistance
├── DATA_MODEL.md              Schema specification (the source for the migrations)
├── README.md                  This file
├── requirements.txt
├── alembic.ini
├── alembic/
│   ├── env.py
│   └── versions/
│       ├── 001_core_entities.py
│       ├── 002_restrictions_and_ami.py
│       ├── 003_tenancy_and_compliance.py
│       └── 004_rent_reconciliation.py
├── app/
│   ├── db/                    SQLAlchemy base + session factory
│   ├── models/                ORM models (one file per migration's slice)
│   │   ├── core.py            entity, property, building, unit
│   │   ├── restrictions.py    ami_table, ami_limit, unit_restriction, program_rule
│   │   ├── tenancy.py         household, lease, income_certification, compliance_event
│   │   └── rent.py            rent_schedule, rent_collection, rent_reconciliation
│   ├── rules/                 Pure-functional rule engine
│   │   ├── types.py           Dataclass inputs/outputs + ProgramRules protocol
│   │   ├── engine.py          Dispatcher + layered binding determination
│   │   └── lihtc_v1.py        LIHTC §42 qualifies + max_rent
│   ├── services/              ORM <-> engine bridge
│   │   └── certification.py
│   └── workflows/             Orchestrators (engine + DB)
│       ├── certify_household.py
│       ├── schedule_rent.py
│       └── reconcile_rent.py
├── scripts/
│   ├── seed_portfolio.py      Insert 4 real properties (idempotent)
│   ├── load_ami.py            HUD MTSP Excel → ami_table/ami_limit
│   ├── demo_engine.py         Rule engine demo (no DB)
│   └── demo_reconciliation.py Full reconciliation demo (rolls back)
└── tests/
    ├── conftest.py            Session-scoped DB wipe (test-DB only)
    ├── rules/                 Unit + hypothesis property tests for the engine
    ├── services/              Persistence helper tests
    ├── scripts/               Loader tests (unit + integration)
    └── workflows/             End-to-end integration tests against Postgres
```

---

## Architecture notes worth keeping in mind

**Pure functions for compliance logic.** The rule engine is pure —
no database access, no `datetime.now()`, no environment lookups. This
makes it trivially testable with hypothesis and means determinations
are reproducible from stored inputs alone. If you ever feel tempted to
add DB access inside `app/rules/`, push back on yourself: the data
should be loaded by the workflow layer and passed in.

**Decimal everywhere money is involved.** Floats lose pennies. Every
money column is `Numeric(12, 2)`; every Python money value is
`Decimal`. The serializer in `app/services/certification.py`
specifically converts `Decimal` to **string** for JSONB, never to
float. There's a hypothesis test (`test_contract_rent_never_negative`)
that catches regressions.

**Multi-restriction by default.** `unit_restriction` is many-to-one.
Even single-restriction units use this pattern. The engine's
`determine_binding` picks the binding restriction at determination
time. Don't try to flatten layered LIHTC + HPD into a single tier —
the regulations don't work that way and a flat model can't represent
your actual portfolio.

**Reproducibility via stored inputs.** `income_certification` stores
FKs to the exact AMI table, AMI limit row, and binding restriction
used, plus the engine's full output as JSONB. An auditor in 2030 can
reconstruct any 2026 determination from the database alone. Don't
break this by adding "convenience" computed fields that re-derive
from current data.

**Refuse rather than guess.** Throughout the codebase, missing
reference data raises a clear error rather than silently defaulting.
The `CertificationDataError` exception family is for this — the
caller's database is missing something they need to fix. Better to
fail loudly than to ship a wrong cert.

**Append-only audit log.** `compliance_event` rows must never be
updated or deleted. To "undo" an event, write a new row with
`event_type='void'` referencing the original. The schema doesn't
enforce this — it's a discipline the application layer must keep.

---

## Known limitations and what's not built

- **No HTTP API.** Everything runs from Python. To use the system
  from outside Python (Excel, BI tools, a UI), wrap the workflows in
  a FastAPI app.
- **No UI.** A Streamlit prototype on top of a thin API would close
  this in a day or two.
- **LIHTC only.** HPD 15/15 (Blondell Commons), HUD HAP (Aspen
  Stratford), HDC ELLA, NYC 421-a all raise `NotImplementedError`
  from the dispatcher. Each needs a rule module in `app/rules/`
  matching the `ProgramRules` protocol.
- **LIHTC v1 is incomplete.** Missing rules: next-available-unit,
  available-unit, 140% over-income, student status (§42(i)(3)),
  recertification waivers, casualty loss provisions. These are not
  edge cases — they have terminated tax credits in real cases.
- **No real AMI data loaded by default.** The loader works and is
  tested, but the loaded data depends on you running it against
  HUD's published file.
- **No PM-system import.** `rent_collection` rows must be inserted
  manually or via a custom import script. A typical implementation
  would parse Yardi / RealPage / AppFolio CSVs into the table; the
  reconciler doesn't care where the data came from.
- **No user authentication.** The system has no notion of users,
  roles, or audit-by-user. The `certified_by` and `recorded_by`
  columns are free-text strings; the application layer is responsible
  for filling them.

---

## Things to verify before relying on output

Before any output from this system is used for IRS 8609/8823
reporting, HUD subsidy layering submissions, or any other regulatory
filing:

1. **Have counsel review the LIHTC v1 module.** It implements the
   straightforward case correctly but lacks rules that have caused
   tax credit terminations. Goldstein Hall is the natural reviewer.
2. **Verify a sample of computed AMI rents against HUD's published
   tables.** The loader uses the standard imputed-household-size
   convention but the math is independent of HUD's published rents
   — they should match exactly. If they don't, the bug is in the
   loader.
3. **Confirm your specific deal documents' interpretation of layered
   restrictions.** This system uses the strict interpretation
   (household must qualify under every active restriction). Some
   deal docs allow a more permissive interpretation; counsel can
   advise.
4. **Replace the placeholder data.** The seeded properties have
   placeholder addresses, BINs, and dates in some fields. Real
   values must be loaded before the system is used for anything
   regulatory.

---

## Running the test suite as CI

A reasonable CI invocation looks like:

```yaml
# .github/workflows/test.yml (sketch)
services:
  postgres:
    image: postgres:16
    env:
      POSTGRES_USER: exact
      POSTGRES_PASSWORD: exact
      POSTGRES_DB: exact_am_test
    ports:
      - 5432:5432

steps:
  - uses: actions/checkout@v4
  - uses: actions/setup-python@v5
    with: { python-version: "3.12" }
  - run: pip install -r requirements.txt
  - run: alembic upgrade head
    env:
      DATABASE_URL: postgresql+psycopg://exact:exact@localhost:5432/exact_am_test
  - run: pytest tests/ -v
    env:
      DATABASE_URL: postgresql+psycopg://exact:exact@localhost:5432/exact_am_test
```

---

## License and confidentiality

Internal use only. Not for distribution. Contains references to
Exact Capital Group's portfolio and counterparties; treat the codebase
as confidential.
