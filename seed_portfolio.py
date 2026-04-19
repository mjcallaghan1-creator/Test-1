# Data Model — Compliance & Rent Reconciliation Slice

This is the v1 schema. It covers the rent roll → set-aside compliance → rent reconciliation loop. It does NOT cover work orders, GL, or development pipeline.

Design principles:
- **Reproducibility over normalization.** Compliance determinations store their inputs, not just outputs.
- **Multi-restriction by default.** A unit can carry LIHTC + HPD + HDC restrictions simultaneously.
- **Versioned reference data.** AMI tables, rent limits, and program rules are versioned, never mutated.
- **Actuals vs. proforma never blend.** Separate tables, separate workflows.

---

## Core entities

### `entity`
The legal owner. Exact Capital Group, Exact Ventures LLC, project-level LLCs, JV partners.
- `id`, `legal_name`, `entity_type` (corp / llc / lp), `ein`, `parent_entity_id` (nullable, for JV structures), `notes`

### `property`
A physical project. One property = one address / one regulatory wrapper.
- `id`, `name`, `street_address`, `city`, `state`, `zip`, `msa_code`, `owning_entity_id` (FK → entity)
- `total_units` (integer, derived but cached)
- `program_tags` (array: `['LIHTC', 'HPD_15_15', 'HUD_221d4']`) — drives which compliance engines apply
- `placed_in_service_date`, `compliance_period_start`, `compliance_period_end`
- `status` (predevelopment / construction / lease_up / stabilized / disposed)

### `building`
A property may have multiple buildings, each with its own BIN (Building Identification Number) for LIHTC.
- `id`, `property_id`, `bin`, `street_address` (if different from property), `placed_in_service_date`

### `unit`
The atomic asset.
- `id`, `building_id`, `unit_number`, `floor`, `bedrooms`, `bathrooms`, `square_feet`
- `unit_type` (residential / commercial / super / model)

### `unit_restriction`
**The critical table.** A unit can have many restrictions. Each restriction is one regulatory commitment.
- `id`, `unit_id`
- `program` (enum: `LIHTC_9`, `LIHTC_4`, `HPD_15_15`, `HDC_ELLA`, `HUD_HAP`, `NYC_421a`, etc.)
- `ami_tier` (integer: 30, 40, 50, 60, 80, 120, etc.)
- `set_aside_basis` (enum: `income_only`, `income_and_rent`)
- `effective_from`, `effective_to` (nullable)
- `regulatory_doc_ref` (e.g., "Blondell RAC §3.2(a)")
- `notes`

A unit at Blondell at 30% AMI under HPD 15/15 with no LIHTC layer would have one row. A LIHTC + HPD layered unit has two rows. **Never collapse layered restrictions into a single tier.**

---

## Reference data (versioned, immutable)

### `ami_table`
- `id`, `version_label` (e.g., "HUD FY2025 NY-NJ MSA"), `msa_code`, `effective_date`, `published_by`, `source_url`

### `ami_limit`
One row per (table, household size, AMI tier).
- `id`, `ami_table_id`, `household_size` (1–8+), `ami_percent`, `income_limit` (numeric), `max_rent_studio`, `max_rent_1br`, `max_rent_2br`, `max_rent_3br`, `max_rent_4br`

When a tax credit rent limit is computed, store the exact `ami_limit_id` used in the determination.

### `program_rule`
Stub for v1. Each program (LIHTC, HPD 15/15, etc.) has its own rules for income certification frequency, recertification thresholds, and over-income handling. Don't try to model the whole rule space yet — just store the program version and let pure-function rule engines reference it.
- `id`, `program`, `version`, `effective_date`, `rule_summary` (text), `rule_module_ref` (string pointing to the Python module that implements the logic)

---

## Tenancy and income

### `household`
- `id`, `head_of_household_name`, `head_of_household_dob`, `household_size`, `created_at`

### `household_member`
- `id`, `household_id`, `name`, `relationship`, `dob`, `is_minor`, `disability_status` (nullable, sensitive)

### `lease`
- `id`, `unit_id`, `household_id`
- `lease_start`, `lease_end`, `move_in_date`, `move_out_date` (nullable)
- `gross_rent` (contract rent on the lease), `tenant_paid_rent`, `subsidy_amount`, `utility_allowance`
- `rent_basis` (enum: `LIHTC_max`, `HUD_HAP`, `market`, `Section8_voucher`)
- `status` (active / future / ended / terminated)

### `income_certification`
Every set-aside unit needs an initial cert and recerts per program rules.
- `id`, `lease_id`, `cert_type` (initial / annual / interim)
- `cert_effective_date`, `cert_signed_date`
- `total_household_income` (numeric)
- `ami_table_id` (FK — which table was used)
- `ami_limit_id` (FK — exact row applied)
- `qualifies_for_tier` (integer — the highest tier this household qualifies for at cert date)
- `over_income` (boolean)
- `next_recert_due` (date)
- `source_documents` (array of doc refs)

### `compliance_event`
The audit log. Every state change that matters for compliance.
- `id`, `unit_id`, `lease_id` (nullable), `event_type` (move_in / recert / over_income / vacancy / next_available_unit_rule / restriction_added)
- `event_date`, `recorded_by`, `details_json`

---

## Rent reconciliation

### `rent_schedule`
The expected rent per unit per month, computed from restrictions + AMI table + utility allowances.
- `id`, `unit_id`, `period_start`, `period_end`
- `max_allowable_rent` (numeric, by binding restriction)
- `binding_restriction_id` (FK → unit_restriction — which one is the cap)
- `utility_allowance_applied`
- `computation_inputs_json` (full snapshot of inputs for audit)

### `rent_collection`
Actuals from the property management system (one row per unit per month).
- `id`, `unit_id`, `period_start`, `period_end`
- `billed_rent`, `collected_rent`, `subsidy_received`, `arrears_balance`
- `data_source` (which system / file this came from), `imported_at`

### `rent_reconciliation`
The output of comparing schedule vs. collection vs. lease. This is what your team actually opens every month.
- `id`, `unit_id`, `period_start`, `period_end`
- `expected_rent`, `lease_rent`, `billed_rent`, `collected_rent`
- `variance_lease_vs_max` (numeric — is lease rent above the cap? compliance flag)
- `variance_billed_vs_lease` (numeric — billing error?)
- `variance_collected_vs_billed` (numeric — collections issue)
- `flags` (array: `over_max_rent`, `under_billed`, `recert_overdue`, `vacant_set_aside`)
- `resolved_at` (nullable), `resolved_by`, `resolution_notes`

---

## What this does NOT include yet (intentionally)

- Work orders / maintenance — separate domain, defer
- General ledger / accounting — integrate with existing system, don't rebuild
- Development pipeline / sources & uses — different mental model, separate tool
- Construction draws — see above
- Tenant communications — defer until v2
- Document storage — use S3 + a `documents` table with refs, but don't build a DMS

## First three migrations to write

1. `001_core_entities.py` — entity, property, building, unit
2. `002_restrictions_and_ami.py` — unit_restriction, ami_table, ami_limit, program_rule
3. `003_tenancy_and_compliance.py` — household, lease, income_certification, compliance_event

Rent schedule + reconciliation come in migration 4 once you can manually create a unit, attach a restriction, and certify a household end-to-end.
