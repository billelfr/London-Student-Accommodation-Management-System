# Finance and operations schema reconciliation (P1-04)

**Task:** P1-04 — Reconcile finance and operations schema ([docs/team-roadmap.md](team-roadmap.md))
**Owner:** Firas
**Status:** Mapping validated on clean PostgreSQL 16; findings open pending team decisions
**Baseline:** [docs/schema.sql](schema.sql) tables `invoice` … `audit_log` (lines 379–517)
**Approved mapping authority:** [docs/schema-reconciliation.md](schema-reconciliation.md) §6

This report completes, at column level, the two summary rows per table recorded in the Phase 0
reconciliation. It covers the `finance` and `operations` apps only. It proposes no migrations:
per [docs/conventions.md](conventions.md) §"Migration and PostgreSQL policy" the lead coordinates
migration generation, so every accepted finding below becomes a migration request, not a commit.

## 0. Method and verification status

Compiled by reading `docs/schema.sql`, `apps/finance/models.py`, `apps/operations/models.py` and
the tracked migrations in both apps.

| Check | Status |
|---|---|
| Column-by-column mapping compiled | Done (§1, §2) |
| `python manage.py check` | Pass |
| `python manage.py makemigrations --check` | Pass — no model drift |
| Clean `migrate` on empty PostgreSQL 16 | Pass — full chain applied |
| `python manage.py test apps.finance` | Pass — 23 tests |
| `python manage.py test apps.operations` | Pass — 28 tests (1 expected failure, O-11) |
| `python manage.py test apps` (whole project) | Pass — 71 tests |
| Catalog comparison (`pg_constraint`, `information_schema`, `pg_type`) | Done (§8.1) |

Executed 2026-12-19 against the disposable Docker PostgreSQL 16.16 instance. Details in §8.

**Verdict codes:** `MATCH` identical domain intent · `MAPPED` intentional difference authorised by
an approved decision in schema-reconciliation.md §6 · `EXTRA` Django adds something SQL lacks ·
`GAP` SQL concept not represented · `RISK` mapping holds but behaviour needs a team decision.

## 1. Finance column mapping

### 1.1 `invoice` → `finance.Invoice`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `id` | INT identity PK | implicit `BigAutoField` | MAPPED (§6.2) |
| `agreement_id` | int NOT NULL | `ForeignKey(agreements.Agreement, PROTECT)` | MAPPED (§6.4 — SQL NO ACTION) |
| `invoice_number` | varchar UNIQUE, nullable | `CharField(max_length=50, unique=True, null=True, blank=True)` | RISK — see F-01 |
| `period_start` | date NOT NULL | `DateField()` | MATCH |
| `period_end` | date NOT NULL | `DateField()` | MATCH |
| `due_date` | date NOT NULL | `DateField()` | MATCH |
| `issued_at` | timestamp, nullable | `DateTimeField(null=True, blank=True)` | MAPPED (tz-aware, §6.6) |
| `is_cancelled` | boolean DEFAULT false | `BooleanField(default=False)` | MATCH |
| — | — | `CheckConstraint period_end >= period_start` | EXTRA |

SQL comment on `invoice.id`: *"one row per payment due"*. Not encoded — see F-07.

### 1.2 `invoice_line` → `finance.InvoiceLine`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `id` | INT identity PK | implicit `BigAutoField` | MAPPED |
| `invoice_id` | int NOT NULL | `ForeignKey(Invoice, CASCADE)` | RISK — see F-02 |
| `label` | varchar NOT NULL | `CharField(max_length=200)` | MAPPED (bounded, §6.6) |
| `amount` | decimal NOT NULL | `DecimalField(10, 2)` | MAPPED (explicit precision, §6.6) |
| — | — | `CheckConstraint amount >= 0` | EXTRA |

### 1.3 `payment` → `finance.Payment`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `id` | INT identity PK | implicit `BigAutoField` | MAPPED |
| `student_id` | int NOT NULL | `ForeignKey(students.Student, PROTECT)` | MAPPED (§6.4) |
| `recorded_by` | int NOT NULL | `ForeignKey(accounts.User, PROTECT)` | MAPPED (§6.4) |
| `paid_on` | date NOT NULL | `DateField()` | MATCH |
| `amount` | decimal NOT NULL | `DecimalField(10, 2)` | MAPPED |
| `method` | varchar NOT NULL | `CharField(max_length=50)` | RISK — see F-06 |
| `reference` | varchar nullable | `CharField(blank=True)` | MAPPED (`""` not NULL, §6.6) |
| `receipt_number` | varchar UNIQUE NOT NULL | `CharField(max_length=50, unique=True)` | MATCH |
| `cancelled_at` | timestamp nullable | `DateTimeField(null=True, blank=True)` | RISK — see F-05 |
| `cancel_reason` | varchar nullable | `TextField(blank=True)` | MAPPED |
| — | — | `CheckConstraint amount > 0` | EXTRA |

No `agreement_id` on `payment` in either schema: a payment attaches to an agreement only through
`payment_allocation`. Confirm this is intended before implementing `outstanding_balance`.

### 1.4 `payment_allocation` → `finance.PaymentAllocation`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `payment_id` | int, part of composite PK | `ForeignKey(Payment, PROTECT)`, non-null | MAPPED (§6.4) |
| `invoice_id` | int, part of composite PK | `ForeignKey(Invoice, PROTECT)`, non-null | MAPPED (§6.4) |
| `amount` | decimal NOT NULL | `DecimalField(10, 2)` | MAPPED |
| composite PK | `(payment_id, invoice_id)` | surrogate `BigAutoField` + `unique_payment_invoice_allocation` | MAPPED (§6.4) |
| — | — | `CheckConstraint amount > 0` | EXTRA |

The surrogate-key substitution is the single most important thing to prove with a test: the unique
pair constraint is what preserves SQL's composite-PK guarantee.

### 1.5 `deposit` → `finance.Deposit`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `id` | INT identity PK | implicit `BigAutoField` | MAPPED |
| `booking_id` | int UNIQUE NOT NULL | `OneToOneField(bookings.Booking, PROTECT)` | MATCH (uniqueness) / MAPPED (delete) |
| `amount_required` | decimal NOT NULL | `DecimalField(10, 2)` | MAPPED |
| `amount_received` | decimal nullable | `DecimalField(null=True, blank=True)` | RISK — see F-10 |
| `received_on` | date nullable | `DateField(null=True, blank=True)` | MATCH |
| `amount_refunded` | decimal nullable | `DecimalField(null=True, blank=True)` | MATCH |
| `refunded_on` | date nullable | `DateField(null=True, blank=True)` | MATCH |
| — | — | 3 × nonnegative `CheckConstraint` | EXTRA |

### 1.6 `deposit_deduction` → `finance.DepositDeduction`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `id` | INT identity PK | implicit `BigAutoField` | MAPPED |
| `deposit_id` | int NOT NULL | `ForeignKey(Deposit, CASCADE)` | RISK — see F-03 |
| `reason` | varchar NOT NULL *(comment: damage or arrears)* | `CharField(max_length=255)` | MAPPED — free text, not a category |
| `amount` | decimal NOT NULL | `DecimalField(10, 2)` | MAPPED |
| `inspection_item_id` | int nullable | `ForeignKey(agreements.InspectionItem, SET_NULL)` | MAPPED |
| `invoice_id` | int nullable | `ForeignKey(Invoice, SET_NULL)` | MAPPED |
| — | — | `CheckConstraint amount >= 0` | EXTRA |

## 2. Operations column mapping

### 2.1 `incident_category` → `operations.IncidentCategory`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `id` | INT identity PK | implicit `BigAutoField` | MAPPED |
| `name` | varchar NOT NULL, not unique | `CharField(max_length=100)`, not unique | MATCH — see O-10 |
| `target_hours` | int NOT NULL | `PositiveIntegerField()` | EXTRA (non-negative at DB level) |

### 2.2 `maintenance_request` → `operations.MaintenanceRequest`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `id` | INT identity PK | implicit `BigAutoField` | MAPPED |
| `request_number` | varchar UNIQUE NOT NULL | `CharField(max_length=50, unique=True)` | MATCH |
| `student_id` | int NOT NULL | `ForeignKey(students.Student, PROTECT)` | MAPPED |
| `residence_id` | int NOT NULL | `ForeignKey(properties.Residence, PROTECT)` | MAPPED |
| `accommodation_id` | int nullable | `ForeignKey(..., PROTECT, null=True)` | RISK — see O-01 |
| `shared_facility_id` | int nullable | `ForeignKey(..., PROTECT, null=True)` | RISK — see O-01 |
| `category_id` | int NOT NULL | `ForeignKey(IncidentCategory, PROTECT)` | MAPPED |
| `description` | text NOT NULL | `TextField()` | MATCH |
| `urgency` | `urgency_level` enum NOT NULL | `CharField(choices)` + `maintenance_urgency_valid` | MAPPED (§6.3) |
| `photo_path` | varchar nullable | `CharField(max_length=500, blank=True)` | MAPPED — see O-04 |
| `status` | `request_status` DEFAULT 'new' | `CharField(choices, default=NEW)` + `maintenance_status_valid` | MAPPED (§6.3) |
| `created_at` | timestamp NOT NULL | `DateTimeField(auto_now_add=True)` | MAPPED (§6.7) |
| `resolved_at` | timestamp nullable | `DateTimeField(null=True, blank=True)` | MATCH |
| `student_confirmed` | boolean nullable | `BooleanField(null=True, blank=True)` | MATCH |
| `feedback` | text nullable | `TextField(blank=True)` | MAPPED |
| `rating` | int nullable | `PositiveSmallIntegerField(null=True)` + 1..5 check | EXTRA |
| — | — | 2 operational indexes | EXTRA (§6.7) |

### 2.3 `work_order` → `operations.WorkOrder`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `id` | INT identity PK | implicit `BigAutoField` | MAPPED |
| `request_id` | int NOT NULL | `ForeignKey(MaintenanceRequest, CASCADE)` | RISK — see O-02 |
| `technician_id` | int nullable | `ForeignKey(AUTH_USER_MODEL, SET_NULL)` | MAPPED |
| `external_provider` | varchar nullable | `CharField(max_length=200, blank=True)` | MAPPED |
| `scheduled_at` | timestamp nullable | `DateTimeField(null=True, blank=True)` | MATCH |
| `diagnosis` / `work_done` / `observations` | text nullable | `TextField(blank=True)` | MAPPED |
| `duration_minutes` | int nullable | `PositiveIntegerField(null=True, blank=True)` | EXTRA |

No status column on `work_order` in either schema: work-order progress is read from the parent
request's `status`. Confirm before P3-05.

### 2.4 `complaint_type` → `operations.ComplaintType` / `complaint` → `operations.Complaint`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `complaint_type.name` | varchar NOT NULL, not unique | `CharField(max_length=100)`, not unique | MATCH |
| `complaint.student_id` | int NOT NULL | `ForeignKey(students.Student, PROTECT)` | MAPPED |
| `complaint.residence_id` | int NOT NULL | `ForeignKey(properties.Residence, PROTECT)` | MAPPED |
| `complaint.type_id` | int NOT NULL | `ForeignKey(ComplaintType, PROTECT)` | MAPPED |
| `complaint.description` | text NOT NULL | `TextField()` | MATCH |
| `complaint.status` | `request_status` DEFAULT 'new' | `CharField(RequestStatus)` + `complaint_status_valid` | MAPPED — see O-03 |
| `complaint.handled_by` | int nullable | `ForeignKey(AUTH_USER_MODEL, SET_NULL)` | MAPPED |
| `complaint.response` | text nullable | `TextField(blank=True)` | MAPPED |
| `complaint.rating` | int nullable | `PositiveSmallIntegerField` + 1..5 check | EXTRA |
| `complaint.created_at` | timestamp NOT NULL | `DateTimeField(auto_now_add=True)` | MAPPED |
| `complaint.resolved_at` | timestamp nullable | `DateTimeField(null=True, blank=True)` | MATCH |

### 2.5 `message` → `operations.Message`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `id` | INT identity PK | implicit `BigAutoField` | MAPPED |
| `sender_id` | int nullable *(comment: null = system notification)* | `ForeignKey(AUTH_USER_MODEL, SET_NULL, null=True)` | MATCH — nullability carries the "system message" meaning |
| `recipient_id` | int NOT NULL | `ForeignKey(AUTH_USER_MODEL, CASCADE)` | MAPPED (§6.4) — deleting a user removes their inbox |
| `subject` | varchar nullable | `CharField(max_length=200, blank=True)` → NOT NULL `""` | MAPPED (§6.6) |
| `body` | text NOT NULL | `TextField()` | MATCH |
| `sent_at` | timestamp NOT NULL | `DateTimeField(auto_now_add=True)` | MAPPED (tz-aware, §6.6) |
| `read_at` | timestamp nullable | `DateTimeField(null=True, blank=True)` | MATCH |

### 2.6 `favourite` → `operations.Favourite`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `user_id` | int, part of composite PK | `ForeignKey(AUTH_USER_MODEL, CASCADE)`, non-null | MAPPED (§6.4) |
| `feature_key` | varchar, part of composite PK | `CharField(max_length=100)` | MAPPED (bounded) |
| `position` | int nullable | `PositiveIntegerField()` NOT NULL | MAPPED (§6.4 — intentionally stricter) |
| `PRIMARY KEY (user_id, feature_key)` | composite PK | `CompositePrimaryKey("user", "feature_key")` | **GAP — not enforced in the database. See O-11.** |

### 2.7 `audit_log` → `operations.AuditLog`

| SQL column | SQL type / null | Django field | Verdict |
|---|---|---|---|
| `id` | INT identity PK | implicit `BigAutoField` | MAPPED |
| `user_id` | int nullable | `ForeignKey(AUTH_USER_MODEL, SET_NULL, null=True)` | MAPPED — deleting a user keeps the audit trail, actor becomes NULL |
| `action` | varchar NOT NULL | `CharField(max_length=100)` | MAPPED |
| `entity` | varchar NOT NULL | `CharField(max_length=100)` | MAPPED |
| `entity_id` | int nullable | `PositiveBigIntegerField(null=True)` → `bigint` | MAPPED (§6.5 — 64-bit, matches BigAutoField targets) |
| `details` | json nullable | `JSONField(null=True)` → `jsonb` | MAPPED (§6.6) |
| `created_at` | timestamp NOT NULL | `DateTimeField(auto_now_add=True)` | MAPPED |
| — | — | `audit_entity_id_idx`, `audit_created_idx` | EXTRA (§6.7) |

`entity` / `entity_id` form an untyped generic reference: no FK, so audit rows survive deletion of
the object they describe. That is the correct behaviour for an audit trail and matches SQL.

**Ownership note (closes O-07).** These three models are assigned to the Lead by
[docs/tasks.md](tasks.md) line 11, but they live in `apps/operations/models.py` and share this app's
migration file. Reconciled here by Firas so the app has a single migration author, as required by
[docs/conventions.md](conventions.md) §"Migration and PostgreSQL policy". The Lead retains functional
ownership of messaging, favourites and audit logging; this report covers their schema only. O-11
below is a Lead decision arising from this review.

## 3. Enum and status value sets

| SQL enum | Django choices | Database enforcement | Status |
|---|---|---|---|
| `urgency_level` | `operations.UrgencyLevel` | `maintenance_urgency_valid` (ops migration 0004) | Values match; **check never validated on PostgreSQL** |
| `request_status` (maintenance) | `operations.RequestStatus` | `maintenance_status_valid` (ops migration 0004) | Values match; **not validated** |
| `request_status` (complaint) | `operations.RequestStatus` | `complaint_status_valid` (ops migration 0004) | Values match; **not validated** |

The finance app declares no enum-backed columns, so it has no check constraints of this kind. Proving
the three operations checks reject an invalid literal on PostgreSQL 16 is part of Gate 1.

## 4. Keys, unique constraints and checks

SQL unique/PK objects in scope and their Django counterparts:

| SQL object | Django counterpart | Status |
|---|---|---|
| `invoice.invoice_number` UNIQUE | `unique=True` | Present — see F-01 |
| `payment.receipt_number` UNIQUE | `unique=True` | Present |
| `payment_allocation` composite PK | `unique_payment_invoice_allocation` | Present (surrogate mapping) |
| `deposit.booking_id` UNIQUE | `OneToOneField` | Present |
| `maintenance_request.request_number` UNIQUE | `unique=True` | Present |

Django check constraints added beyond SQL, all requiring a rejection test: `invoice_period_end_on_or_after_start`,
`invoice_line_amount_nonnegative`, `payment_amount_positive`, `payment_allocation_amount_positive`,
`deposit_amount_required_nonnegative`, `deposit_amount_received_nonnegative`,
`deposit_amount_refunded_nonnegative`, `deposit_deduction_amount_nonnegative`,
`maintenance_rating_1_to_5`, `complaint_rating_1_to_5`, plus the three enum checks in §3.

## 5. Referential actions and history retention

Every SQL FK is `DEFERRABLE INITIALLY IMMEDIATE` with no `ON DELETE`, so PostgreSQL uses `NO ACTION`.
Approved decision §6.4 keeps Django's explicit `on_delete` instead. That decision is sound for
`PROTECT`, but the four `CASCADE` edges below mean a single delete can erase records the project
brief requires to be retained (Section 5.2: *"une correction ou une annulation doit être tracée et ne
doit pas effacer l'historique financier"*).

| Edge | Django | Consequence of deleting the parent |
|---|---|---|
| `InvoiceLine.invoice` | CASCADE | Invoice lines disappear with the invoice |
| `DepositDeduction.deposit` | CASCADE | The whole deduction ledger disappears with the deposit |
| `WorkOrder.request` | CASCADE | Intervention history disappears with the request |
| `Deposit.booking` | PROTECT | Safe |
| `Payment.student` / `Payment.recorded_by` | PROTECT | Safe |
| `PaymentAllocation.payment` / `.invoice` | PROTECT | Safe |

Proposed position (needs lead sign-off): financial and intervention records are append-only and are
cancelled, never deleted. Invoices already carry `is_cancelled` and payments carry `cancelled_at`;
the deletion path should be closed in the service layer and, where justified, at the model level.
Record the decision in F-02 / F-03 / O-02 below.

## 6. Findings register

Severity reflects impact on the demonstration path and on later phases. "Proposal" is a request to
the migration coordinator or to another owner — nothing here is applied by this task.

| ID | Sev | Finding | Proposal | Decision |
|---|---|---|---|---|
| F-01 | Med | `invoice_number` is `unique=True, null=True, blank=True`. A form submits `""`, not `NULL`; two blank invoices then collide on the unique index, while two NULLs would not. SQL has the same nullable-unique shape, so the mapping matches but the behaviour is a trap. | Keep `null=True`, drop `blank=True`, and have `generate_invoices` always assign a number; or normalise `""` → `NULL` on save. | Open |
| F-02 | Med | `InvoiceLine.invoice` CASCADE erases issued invoice lines. | Confirm invoices are cancelled, not deleted; consider `PROTECT`. | Open |
| F-03 | High | `DepositDeduction.deposit` CASCADE erases the deduction ledger, which is the evidence for a withheld deposit. | `PROTECT`, with deposits closed rather than deleted. | Open |
| F-04 | Med | No invariant ties `amount_refunded` + Σ deductions ≤ `amount_received`. | Enforce in the P3-04 service inside a transaction; DB-level check is not expressible across tables. Document as a service invariant with tests. | Open |
| F-05 | High | A cancelled payment (`cancelled_at`) keeps its allocations. Whether `outstanding_balance` excludes them is undefined, so the contract in [conventions.md](conventions.md) §Finance is not yet implementable. | Decide: cancellation reverses allocations (preserving rows) vs. balance filters on `cancelled_at IS NULL`. Write the rule next to `outstanding_balance`. | Open — needs Lead |
| F-06 | Low | `Payment.method` is free varchar; the brief lists payment means among reference data (Section 1). | Choice set now, reference table only if the team wants it editable. | Open |
| F-07 | Med | SQL comments `invoice.id` as *"one row per payment due"*, but nothing keys an invoice to its instalment. `generate_invoices` must be idempotent per the contract, and there is no unique key to make that safe under repeat calls. | Add `UniqueConstraint(agreement, period_start, period_end)` — the natural idempotency key. | Open |
| F-08 | Low | No check that `due_date >= period_start`. | Add alongside the existing period check if the team agrees it always holds. | Open |
| F-10 | Low | `amount_received` nullable: "not yet received" and "received 0" are indistinguishable. | Acceptable if `received_on IS NULL` is the authoritative test; state it in the report. | Open |
| F-11 | Med | No `invoice.student_id`: a student's balance is reachable only via `invoice → agreement → booking → student`, while payments are student-level. The `outstanding_balance(student_or_agreement)` signature must traverse this path. | Confirm the traversal with the Lead (agreement owner) and document the query. | Open — needs Lead |
| O-01 | Med | `accommodation_id` and `shared_facility_id` are both nullable with no constraint; a request can target neither or both. SQL is equally permissive. | `CheckConstraint` enforcing exactly one of the two is set. | Open |
| O-02 | Med | `WorkOrder.request` CASCADE erases intervention history. | `PROTECT`; reject requests rather than delete them. | Open |
| O-03 | Low | `Complaint` reuses `RequestStatus`, so a complaint can be `scheduled` or `waiting`, which are maintenance concepts. SQL reuses the same enum. | Document as intentional reuse, or define a complaint-specific subset in the service. | Open |
| O-04 | Low | `photo_path` is a `CharField`; the brief expects an uploaded photo. | `FileField`/`ImageField` with `MEDIA_ROOT` — a Phase 2 (P2-04) decision, not Phase 1. | Open |
| O-05 | High | `properties.Unavailability.request` points at `MaintenanceRequest`, but which statuses create and end an unavailability is undefined. [conventions.md](conventions.md) §"Maintenance and unavailability" requires this agreed **before** P3-05 starts. | Agree the status → unavailability rule with Younes and record it here. | Open — needs Younes |
| O-06 | Low | `IncidentCategory.target_hours` is the only SLA input; overdue detection is `created_at + target_hours` computed at query time. | Confirm; it is the basis of the P4-03 overdue report. | Open |
| O-07 | Med | `Message`, `Favourite` and `AuditLog` are Lead-owned but share this app's migration file. | Agree who reconciles them so one migration author covers the app. | **Closed** — reconciled by Firas in §2.5–2.7; Lead keeps functional ownership |
| O-11 | **High** | **`operations_favourite` has no primary key and no unique constraint in the database.** SQL declares `PRIMARY KEY (user_id, feature_key)`; the live table enforces neither, so one user can hold unlimited duplicate rows for the same `feature_key`. Introduced by `operations/migrations/0003`, which drops `unique_favourite_per_user`, drops the `id` column, then emits `-- (no-op)` for the `CompositePrimaryKey` field — leaving the table keyless. Verified by inserting the same `(user_id, feature_key)` pair twice: both succeeded. The ORM-level test in `apps/operations/tests.py` passes regardless, because it asserts `favourite.pk` tuple behaviour rather than database uniqueness. | Restore `UniqueConstraint(user, feature_key)` in a new migration (keeping `CompositePrimaryKey` for ORM ergonomics if wanted), then add a test that a duplicate insert raises `IntegrityError`. Correcting the reconciliation claim in [schema-reconciliation.md](schema-reconciliation.md) §1 and §6.4 is part of the fix. | Open — needs Lead (migration author) |
| O-10 | Low | `IncidentCategory.name` and `ComplaintType.name` are not unique in either schema; duplicate categories are possible. | Add `unique=True` if the team wants categories to be a controlled list. | Open |

## 7. Decisions required from other owners

| Ref | Who | Question |
|---|---|---|
| **O-11** | **Lead** | **Authorise the migration restoring a unique key on `favourite`; the table is currently keyless.** Highest priority item in this report. |
| F-05, F-11 | Lead | Cancelled-payment semantics in balance; the agreement→student traversal for `outstanding_balance` |
| F-02, F-03, O-02 | Lead | Confirm append-only retention and authorise the `on_delete` migration |
| O-05 | Younes | Which maintenance statuses create and clear `Unavailability` |
| F-07 | Lead | Accept `(agreement, period_start, period_end)` as the invoice idempotency key |

O-07 is closed: §2.5–2.7 reconcile the three Lead-owned tables, so all 11 operations and finance SQL
objects in this app pair are now classified.

## 8. Validation log

Run 2026-12-19 on Windows 11, Docker `postgres:16` (server reports **PostgreSQL 16.16**), against a
database that was empty at the start of the run.

| Step | Command | Result |
|---|---|---|
| Config check | `python manage.py check` | Pass — 0 issues |
| No drift | `python manage.py makemigrations --check --dry-run` | Pass — "No changes detected", exit 0 |
| Clean migrate | `python manage.py migrate` (empty DB) | Pass — whole cross-app chain applied, including `bookings.0002_initial` (btree_gist) and `operations.0004` (enum checks) |
| Finance tests | `python manage.py test apps.finance` | Pass — 23 tests, 4.2s |
| Operations tests | `python manage.py test apps.operations` | Pass — 28 tests, 4.0s (1 expected failure, O-11) |
| Whole project | `python manage.py test apps` | Pass — 71 tests, 26.1s |
| Catalog diff | `pg_constraint` / `information_schema.columns` / `pg_type` | Pass — see §8.1 |

**This is the first recorded clean-setup verification for the project**, closing the gap noted in
[docs/conventions.md](conventions.md) §"CI and local validation". Two environment deviations that
other team members should know about:

- **Python 3.15.3 was used, not the documented 3.12.** Django 5.2.20 and `psycopg[binary]` 3.3.10
  both installed and ran without incident (a `cp315` psycopg wheel exists). CI still runs 3.12, so
  3.12 remains the contract; this only shows 3.15 is not a blocker locally.
- **Port 5432 was unusable on this machine.** Two native Windows PostgreSQL servers already held
  5432 and 5433, so Docker could not bind them and Django silently reached the wrong server,
  failing with `password authentication failed`. Fixed by setting `POSTGRES_PORT=5544` and
  `POSTGRES_HOST=127.0.0.1` in the local (gitignored) `.env`. Worth adding to the setup notes:
  if authentication fails, check what already owns the port before suspecting credentials.

### 8.1 Catalog evidence

Confirmed directly against the live database:

- **All 12 declared finance constraints exist** with the expected names and types — 8 CHECK, 4 UNIQUE
  (`finance_deposit_booking_id_key`, `finance_invoice_invoice_number_key`,
  `finance_payment_receipt_number_key`, `unique_payment_invoice_allocation`).
- **All 7 money columns are `numeric(10,2)`** across `finance_deposit`, `finance_depositdeduction`,
  `finance_invoiceline`, `finance_payment`, `finance_paymentallocation` — approved decision §6.6 holds
  physically, not just in the model definitions.
- **Zero native enum types exist** (`SELECT typname FROM pg_type WHERE typtype='e'` returns 0 rows),
  confirming decision §6.3: all nine SQL enums are varchar + CHECK.
- **The three operations enum checks are live** (`maintenance_status_valid`, `maintenance_urgency_valid`,
  `complaint_status_valid`), resolving the "never validated" flag in §3.
- **`btree_gist` is installed** and `booking_no_overlap_per_accommodation` exists as `contype = 'x'`
  (exclusion constraint) — relevant to Gate 1 even though the Lead owns that table.
- **`operations_favourite` has no primary key constraint and no PK index** — the only index on it is
  the foreign-key index on `user_id`. `operations_message` and `operations_auditlog` both have proper
  `_pkey` constraints. This is finding O-11, discovered by this catalog pass and confirmed by a
  duplicate-insert test and by `manage.py sqlmigrate operations 0003`.
- Minor, no action: `PositiveIntegerField`/`PositiveSmallIntegerField` generate an extra `>= 0` check
  alongside the domain ones, e.g. `operations_maintenancerequest_rating_check` next to
  `maintenance_rating_1_to_5`. Redundant but harmless; the 1..5 check subsumes it.

## 9. Test coverage map

Each finding or constraint that survives review needs a test. `apps/finance/tests.py` covers the
finance half; extend `apps/operations/tests.py` for the operations half.

All finance rows below pass (23 tests). Operations rows are outstanding.

| Covered | Test | Status |
|---|---|---|
| Invoice period check | `test_invoice_period_end_must_not_precede_start` | Pass |
| Amount checks (line, payment, allocation, deposit, deduction) | `FinanceAmountConstraintTests` | Pass — 8 tests |
| Composite-PK substitute | `test_duplicate_payment_invoice_allocation_is_rejected` | Pass |
| PROTECT edges | `FinanceDeletionPolicyTests` | Pass — 4 tests |
| CASCADE edges (F-02, F-03) | `test_deleting_*_cascades_*` | Pass — behaviour confirmed, decision open |
| Money precision | `MoneyPrecisionTests` | Pass — over-scale input is silently quantized to 2 dp |
| F-01 | `test_blank_invoice_numbers_collide` | Pass — the collision is real, not theoretical |
| Enum checks (§3) | `MaintenanceRequestConstraintTests`, `ComplaintConstraintTests` | Pass — invalid values rejected, all declared values accepted |
| Rating 1..5 checks | `test_rating_must_be_between_one_and_five` (×2) | Pass |
| O-01 | `MaintenanceRequestTargetTests` | Pass — documents that neither/both locations are currently allowed |
| Maintenance/complaint deletion policy | `OperationsDeletionPolicyTests` | Pass — 8 tests, including O-02 cascade |
| O-11 duplicate favourite rejected | `test_duplicate_feature_key_for_one_user_is_rejected` | **Expected failure** — see below |
| Message/AuditLog retention (§2.5, §2.7) | `MessagingAndAuditRetentionTests` | Pass — 4 tests |

Operations: 28 tests (27 passing, 1 expected failure). Whole project: **71 tests, all green.**

The O-11 test asserts the behaviour the SQL baseline requires, so it is marked
`@expectedFailure` rather than deleted or inverted. CI stays green today; once a migration restores
the unique key, the test reports an *unexpected success*, which the runner treats as a failure and
which is the signal to remove the decorator. This keeps the defect visible in the test suite instead
of only in this document.

The pre-existing `FavouritePrimaryKeyTests` passes while the table is keyless, because it asserts the
ORM's `pk` tuple rather than a database rejection. It is left untouched as a cautionary example:
assert the constraint, not the ORM's view of it.

Two results worth carrying into P3-04. `test_blank_invoice_numbers_collide` confirms F-01 is a live
defect, not a theoretical one. `test_amounts_are_stored_to_the_declared_scale` shows Django quantizes
an over-scale amount (`99.999` → `100.00`) silently rather than rejecting it, so payment input
validation must reject excess precision at the form/service layer.
