# LSAMS Backend Audit and Team Roadmap

## Audit snapshot

- Audit base: `main` at `2610032` (`Remove deadlines from project docs`).
- Working tree at audit: clean except for the newly supplied, untracked `docs/schema.sql`.
- PR #14 (`feature/properties`) and PR #15 (`yns-tasks`) are merged into `main` (verified after Phase 0 work was completed).
- No database was reset and no PR or branch was changed as part of this audit.
- Local `manage.py check` could not run: the shell has Python 3.15 but Django is not installed. CI uses Python 3.12.

## Schema decision and migration policy

The team selected a clean rebuild because existing database data may be discarded. Treat `docs/schema.sql` as the logical domain baseline, but do not execute it alongside Django migrations or maintain two independent schema authorities. Django models and migrations will create the application database. Before regenerating migrations, resolve the representation differences below and record the approved mapping. The SQL currently uses `INT`, native PostgreSQL enums, unprefixed table names, and a compact `app_user`; Django currently uses `BigAutoField`, `CharField` choices, default app-prefixed table names, and `AbstractUser`.

Recommended resolution for the student project: retain Django's supported auth model and normal Django field/table conventions, while preserving the SQL schema's business entities, relationships, enum value sets, uniqueness, and checks. Record the intentional physical differences in this file. Native PostgreSQL enum types are not required unless the team specifically needs compatibility with an external SQL consumer; Django choices plus database checks are easier to migrate and test. Do not change `AUTH_USER_MODEL` after shared migrations have been integrated.

Migration reset is a coordinated one-time operation: after model/schema review, owners regenerate only their app migrations in a clean integration branch, the lead reviews the complete graph, then CI verifies `makemigrations --check` and `migrate` against an empty PostgreSQL 16 database. Developers may drop only their disposable local Docker volume after confirming its data is disposable. Never reset a shared or production database. The booking `BtreeGistExtension` remains required for its exclusion constraint.

## Current implementation status

`main` has models and initial migrations for accounts, properties, students, bookings, agreements, finance, and operations. It has a CI workflow, Docker Compose PostgreSQL setup, session authentication middleware, shared templates, and project docs. Main-branch views are mostly empty; student and operations services are empty; booking/agreement/finance services are stubs. `apps/operations/tests.py` is the only test module found on `main`. The booking model has an exclusion constraint for overlapping offered/confirmed stays. Property availability and cost helpers exist but are not verified against the complete lifecycle.

PR #14 adds property admin registrations, photo inline, and `AccommodationFacility` inline; it was merged. PR #15 adds student/profile/guarantor/application/document workflows, booking offers/actions, templates and tests; review findings were fixed, duplicate blocks removed, and it was merged. Both PRs are part of current `main`.

`docs/schema.sql` is present but untracked. It does not physically match current Django defaults: table naming, integer width, enum representation, and user-table shape differ. Several relationships/constraints need a full approved mapping. This is a known reconciliation task, not a reason to run the SQL directly.

## Phase 0 — Team contract and schema reconciliation

Goal: agree on the Django representation of the SQL domain design, environment, ownership, and interfaces.

### P0-01 — Approve SQL-to-Django mapping

- **Owner:** Lead
- **Status:** In progress
- **Evidence:** `docs/schema.sql`, all `apps/*/models.py`, and migrations.
- **Work:** Inventory every SQL table/column/type/key/check/index and mark its Django equivalent or intentional difference. Specifically decide user schema, table names, key widths, native enum-vs-choice representation, nullable fields, composite keys, deletion policies, and timestamp timezone behavior.
- **Dependencies:** None.
- **Acceptance:** A reviewed table-by-table mapping exists; no unclassified SQL object remains; Django is declared the sole schema authority.
- **Tests:** No runtime test; mapping review by all module owners.
- **PR guidance:** Documentation only. Do not execute `schema.sql` or regenerate migrations in parallel.

### P0-02 — Agree auth, integration and migration workflow

- **Owner:** Lead
- **Status:** In progress
- **Evidence:** `config/settings.py`, `docs/conventions.md`, `.github/workflows/ci.yml`.
- **Work:** Confirm session auth for Django templates or explicitly select JWT; document role names, shared service contracts, branch/PR convention, migration ownership, and clean database setup.
- **Dependencies:** P0-01 for schema decisions.
- **Acceptance:** Team-approved contract; protected `main`; CI required; one migration coordinator (lead); app owners own their migration files and coordinate cross-app graph changes.
- **Tests:** Clean setup instructions work on Python 3.12/PostgreSQL 16 in CI.
- **PR guidance:** Documentation/config PR; no application feature changes.

### P0-03 — Fix property admin facilities

- **Owner:** Younes
- **Status:** Needs review (PR #14)
- **Evidence:** `apps/properties/models.py` (`AccommodationFacility`) and PR #14 `apps/properties/admin.py`.
- **Work:** Register through model or provide an inline in `AccommodationAdmin`.
- **Dependencies:** None.
- **Acceptance:** Admin can attach/remove accommodation facilities; duplicate links remain prevented.
- **Tests:** Admin/model test and passing CI.
- **PR guidance:** Revise PR #14; do not recreate other admin registrations.

### P0-04 — Fix student/booking review findings and deduplicate

- **Owner:** Serine (student workflow); Lead (booking workflow)
- **Status:** Needs review (PR #15)
- **Evidence:** PR #15 review and duplicated blocks in student forms/services/views.
- **Work:** Enforce editable status for uploads; accepted status for offer creation at service boundary; valid current-state transitions for staff decisions; remove duplicate definitions; clarify booking ownership.
- **Dependencies:** P0-02 state/ownership contract.
- **Acceptance:** Invalid state operations cannot mutate data; duplicate blocks removed; successful user workflows remain intact.
- **Tests:** Regression tests for each invalid and valid transition.
- **PR guidance:** Revise PR #15; lead reviews booking code, Serine reviews student code.

**Gate 0:** SQL mapping and team contracts are documented; PR #14 and #15 are merged with requested fixes. Clean local setup remains an explicit validation follow-up before the migration reset.

## Phase 1 — Model and migration alignment

Goal: establish a clean, repeatable Django-created schema faithful to approved logical SQL design.

### P1-01 — Reconcile accounts and global schema

- **Owner:** Lead | **Status:** Not started
- **Evidence:** `apps/accounts/models.py`, `apps/accounts/migrations/0001_initial.py`, SQL `role`/`app_user`.
- **Work:** Apply approved user/role mapping; retain swappable custom user requirement; regenerate coordinated initial migration only after P0 gate.
- **Dependencies:** P0-01/02.
- **Acceptance:** Fresh database supports admin/auth, role assignment, and all FKs; no migration cycles or shadow tables.
- **Tests:** Clean migration and user manager/auth tests.
- **PR guidance:** Lead owns auth model and migration graph.

### P1-02 — Reconcile property schema

- **Owner:** Younes | **Status:** Not started
- **Evidence:** `apps/properties/models.py`, property migrations; SQL property tables.
- **Work:** Map every property field, through relation, rate, unavailability and history constraint.
- **Dependencies:** P0-01.
- **Acceptance:** All property SQL entities represented or intentionally omitted; constraints/deletion policies documented.
- **Tests:** Model constraint and fresh migration tests.
- **PR guidance:** Property app only; coordinate reference fields with students/operations.

### P1-03 — Reconcile student schema

- **Owner:** Serine | **Status:** Not started
- **Evidence:** `apps/students/models.py`, student migrations; SQL student/application/document tables.
- **Work:** Map all student and application entities, including composite application-guarantor key and status values.
- **Dependencies:** P0-01.
- **Acceptance:** SQL logical entities represented; constraints and deletion policies approved.
- **Tests:** Model constraints and fresh migration tests.
- **PR guidance:** Student app; coordinate booking/document FKs.

### P1-04 — Reconcile finance and operations schema

- **Owner:** Firas | **Status:** Not started
- **Evidence:** `apps/finance/models.py`, `apps/operations/models.py`, migrations; corresponding SQL tables.
- **Work:** Map allocation keys, money precision, event/history fields, status sets and retention policies.
- **Dependencies:** P0-01.
- **Acceptance:** All finance/operations SQL objects classified and migration-compatible.
- **Tests:** Constraints, relationships and fresh migration tests.
- **PR guidance:** App-owned changes; coordinate agreement, student, residence, and user FKs.

**Gate 1:** Lead coordinates a disposable local DB/CI reset; `makemigrations --check`, full migration and model tests pass from empty PostgreSQL 16.

## Phase 2 — CRUD and permissions

- **P2-01 Property management/search** — Younes; not started. Implement role-protected property CRUD, filters, pricing/facility admin. Evidence: empty `apps/properties/views.py`; PR #14 covers only admin. Depends P1-02. Tests: CRUD, forms, permissions, filters. PR: property views/templates and PR #14 follow-up.
- **P2-02 Student and application workflows** — Serine; in progress on PR #15. Finish signup/profile, guarantors, document handling, applications, choices, review and filters. Depends P0-04/P1-03. Tests: ownership, roles, forms and endpoint cases. PR: revise PR #15 student portion.
- **P2-03 Auth/user/role administration** — Lead; not started. Complete login/logout and role-aware account operations consistent with P0-02. Evidence: accounts has only a home view. Tests: auth and permission matrix. PR: accounts/shared navigation.
- **P2-04 Finance/maintenance/complaint CRUD** — Firas; not started. Implement records, forms and role-protected lists/filters. Evidence: empty finance/operations views. Depends P1-04. Tests: CRUD, access, validation, retention. PR: separate finance and operations PRs if independently reviewable.

**Gate 2:** Every mutating endpoint has validation, authorization and tests; CI passes.

## Phase 3 — Business workflows

- **P3-01 Booking/agreement/inspection lifecycle** — Lead; partial model only, workflow on PR #15. Offer, expiry, confirmation/cancellation, agreement versions, occupants, right-to-rent, check-in/out and inspection history. Depends P2-02 and P3-02 contract. Tests: transitions, conflicts, expiry, versions, inspection records.
- **P3-02 Availability and rent calculations** — Younes; partial helpers exist. Exclude booking and maintenance unavailability; select valid rate by residence/type/period/date and explicit billing unit. Depends P1-02; publish `is_available(accommodation, start, end)` contract. Tests: boundaries, overlaps, rate selection and weekly/monthly calculations.
- **P3-03 Application completeness/transitions** — Serine; partial PR #15. Define required choices/docs/guarantors and legal transitions/decision reasons/notifications. Depends P2-02. Tests: completeness matrix and transition table.
- **P3-04 Finance and deposits** — Firas; models only, services stubs. Generate invoice schedule, allocate partial payments transactionally, balance/receipt, deposits/refunds/deductions preserving history. Depends on lead billing/agreement contract. Tests: decimal arithmetic, over-allocation, cancellation/refund and rollback.
- **P3-05 Maintenance and complaints lifecycle** — Firas; models only. Assign/resolve work orders, complaint transitions, audit and availability link. Depends P3-02 interface. Tests: role/state/audit and availability integration.

**Gate 3:** Valid and invalid workflow tests pass, including overlapping booking, unavailable room, partial payment, deposit and retained history.

## Phase 4 — Reporting and hardening

- **P4-01 Property inventory/availability/occupancy reports** — Younes; implemented. Depends P3-02. Tests: totals against fixtures, filters, role access.
- **P4-02 Application pipeline reports** — Serine; not started. Depends P3-03/P3-01. Tests: status totals, conversion, student data isolation.
- **P4-03 Finance/operations reports** — Firas; implemented on `feature/P4-03-finance-operations-reports`. Finance and operations summaries include invoice balances/overdue invoices, payments, deposits, maintenance SLAs/work orders, and complaint status/type summaries. Finance is restricted to finance/manager; maintenance staff do not receive complaint summaries. Tests cover ledger reconciliation and role access; run in the project environment before merge. Work orders are overdue when scheduled in the past with no recorded work and an open parent request, because the current model has no separate work-order due date or completion status.
- **P4-04 Authorization/audit review** — Lead; helpers exist but coverage unknown. Trace every sensitive action, standardize audit events/errors, verify document and financial access. Tests: cross-module permission/audit assertions.

**Gate 4:** Reports reconcile with fixtures; sensitive data access and audit coverage reviewed.

## Phase 5 — Integration and demonstration

- **P5-01 End-to-end demo validation** — Lead coordinates; all owners execute their module paths. Scenario: student submits; officer decides; offer is confirmed; agreement/check-in recorded; invoice/payment/balance correct; maintenance assigned/resolved. Depends all previous gates. Tests: integrated test on clean PostgreSQL.
- **P5-02 Clean setup, seed and report documentation** — Lead coordinates, all owners contribute. Evidence: README exists; seed/demo coverage not verified. Acceptance: new checkout can install, migrate, seed, test and run demo; contribution report matches merged work. Tests: follow docs on clean environment.

**Gate 5:** Full demo passes on disposable clean environment; critical/high issues closed; submission report is evidence-based.

## Tomorrow’s starting assignments

1. **Lead:** verify the schema constraint migrations on a clean Python 3.12/PostgreSQL 16 environment; coordinate the Phase 1 migration reset and booking/agreement boundary.
2. **Younes:** begin property-vs-SQL model review; PR #14 is merged.
3. **Serine:** begin student-vs-SQL model review; PR #15 is merged.
4. **Firas:** begin finance/operations-vs-SQL model review; hold any migration regeneration until the lead starts the coordinated reset.

Use feature branches named `feature/<app>-<workflow>` and PRs into protected `main`; require CI and a different reviewer. Parallelize within phases, integrate at the gate, and do not start the next phase until its acceptance checklist passes.
