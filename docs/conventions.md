# Team conventions and implementation contract

This document is the working agreement for the four developers. The Django project uses PostgreSQL and Django templates. `docs/schema-reconciliation.md` records the approved logical mapping from `docs/schema.sql`; Django models and migrations are the executable database schema. Do not execute `docs/schema.sql` against the application database.

## Authentication

Use Django session authentication for the current server-rendered application. Evidence: `config/settings.py` configures `SessionMiddleware`, `AuthenticationMiddleware`, CSRF middleware and Django templates; `AUTH_USER_MODEL` is `accounts.User`; current routes/views use Django login and role decorators. JWT is not configured and is not part of the current implementation contract. Revisit only if the project adds a separate API client that requires token authentication, and document that change before implementing it.

Use `login_required` for authenticated pages, role checks for staff/student actions, and CSRF tokens on state-changing template forms. Never rely on hidden buttons or links for authorization; enforce permissions in the view and business rules in the service.

## Developer ownership

- **Lead:** architecture/configuration, accounts/authentication, role/permission policy, shared integration, code review, migration coordination, audit log; bookings, agreements, occupants, right-to-rent checks, inspections, check-in/check-out.
- **Younes:** residences/buildings/floors/flats, accommodation types/units/photos/facilities, rates, availability/unavailability, status history, property search.
- **Serine:** student profiles, universities/academic periods, guarantors/documents, applications/choices, completeness and review workflows, student application notifications/status.
- **Firas:** invoices/lines, payments/allocations/receipts, balances, deposits/deductions/refunds, maintenance/work orders, complaints and related reporting.

Each task has one directly responsible owner. Cross-app models and service contracts are agreed with affected owners before implementation. Do not duplicate another app's business rules in views.

## Cross-app service contracts

These signatures are the initial interface contracts. Owners may propose changes in a short design note/PR before changing callers. Services raise `django.core.exceptions.ValidationError` for invalid domain operations; views translate that into user-facing messages/forms. Services own transactions for multi-row changes.

### Properties availability and rates (Younes)

```python
is_available(accommodation, start_date, end_date, *, exclude_booking_id=None) -> bool
select_rate(accommodation, start_date, end_date, *, academic_period=None) -> Rate | None
estimate_cost(accommodation_or_rate, start_date, end_date, *, academic_period=None) -> Decimal
```

Availability uses a half-open stay interval `[start_date, end_date)`, rejects invalid/reversed ranges, and returns unavailable when an offered/confirmed booking or active `Unavailability` overlaps. The booking exclusion constraint remains the final concurrency guard. Cost uses one applicable `Rate` selected by residence, accommodation type, academic period/date validity, and its explicit week/month billing unit; the selection and partial-period rounding rule must be deterministic and tested. Return `Decimal`, never float.

Rate billing periods advance from the stay start: seven days for weekly rates and one clamped calendar month for monthly rates (for example, Jan 31 → Feb 28 → Mar 28). Full periods charge the full rate; a short final period is prorated by actual days divided by that period's full length. Each period is discounted and rounded half-up to cents independently, matching invoice generation. Accommodation is unavailable before `available_from` and while its status is `maintenance` or `unavailable`. Availability date windows are half-open. An unavailability linked to a maintenance request blocks while status is `new`, `to_assess`, `scheduled`, `in_progress`, or `waiting`; `resolved`, `closed`, and `rejected` stop blocking. A manually recorded unavailability (no request) blocks until its date range is closed or the record is removed.

### Student application readiness (Serine)

```python
validate_application_completeness(application) -> None  # raises ValidationError
transition_application(application, *, target_status, actor, reason="") -> Application
```

Serine owns the transition table and completeness matrix. The agreed rules must be written next to the implementation and tested. Booking creation may require an accepted application; the booking service enforces that requirement itself rather than trusting the staff page.

Both are implemented in `apps/students/services.py` and documented in [students-validation.md](students-validation.md) sections 6 and 6b. `APPLICATION_TRANSITIONS` is the table and `transition_application` is the only supported way to change `Application.status` — do not assign to it anywhere else. `validate_application_completeness` takes an optional keyword-only `target_status` (default `submitted`) so one matrix gates both submission and acceptance. An application reaches `accepted` only through `under_review` or `wait_listed`; `submitted` has no direct edge to a decision.

### Booking and agreement (Lead)

```python
create_offer(application, accommodation, *, start_date, end_date, expires_at, actor)
confirm_booking(booking, *, actor)
create_agreement(booking, *, actor) -> Agreement
```

Booking validates accepted application, student ownership, dates, availability, and expiration. PostgreSQL exclusion constraint `booking_no_overlap_per_accommodation` handles races. Agreement versions are append-only: create a new version rather than overwrite an issued/accepted version. Inspection records are retained for check-in and check-out.

### Finance (Firas; agreement input coordinated with Lead)

```python
generate_invoices(agreement, *, through_date) -> list[Invoice]
allocate_payment(payment, invoice_amounts, *, actor) -> list[PaymentAllocation]
outstanding_balance(student_or_agreement) -> Decimal
```

Invoice generation uses the stored agreement rate and billing unit; repeated generation must be idempotent. Payment allocation is atomic, cannot exceed unapplied payment or invoice balance, and preserves cancelled/reversed history. Deposit deductions/refunds are ledger events and cannot exceed funds received/held. Exact return types and idempotency keys are agreed before implementation.

### Maintenance and unavailability (Firas + Younes)

Firas owns request/work-order state and records; Younes owns the accommodation unavailability record used by availability. Firas calls a documented property service when a request makes a room unavailable; no direct updates to booking availability fields. Define which maintenance statuses create/end unavailability before the integration task begins.

### Shared audit and notifications (Lead + module owners)

Use `apps.accounts.services.log_action(user, action, obj)` for sensitive state changes and `notify(user, subject, body)` where student/staff notification is required. Module owners call these from transactional services after successful state changes. Audit failures must not silently leave a partial multi-row domain update; transaction behavior must be explicit and tested.

## Branches, pull requests, and integration

- Keep `main` protected. Require the CI workflow and at least one approval from someone other than the PR author before merge. Repository protection settings must be enabled by an owner; this document cannot enable them.
- Feature branches use `feature/<app>-<workflow>` (for example `feature/students-application-review`, `feature/properties-availability`, `feature/finance-payment-allocation`). Bug fixes use `fix/<app>-<issue>`.
- Branch from current `main`; open PRs into `main`. Use a temporary `integration/<phase>` branch only when multiple coordinated PRs cannot be validated against main independently; keep it short-lived and merge through reviewed PRs. Do not revive the old shared `models` branch workflow.
- PRs state scope, owner, dependencies, migration impact, and test evidence. Keep one app/workflow per PR where practical. Cross-app contract changes include affected owners as reviewers.
- Do not force-push shared branches or commit secrets. Resolve review requests before merge; do not merge solely because CI passes.

## Migration and PostgreSQL policy

- The current migration graph is coordinated and inter-app; `accounts.User` is the swappable user model. Never change `AUTH_USER_MODEL` after dependent migrations exist.
- After P0-01 mapping approval, the lead coordinates the one-time clean migration reset because the team confirmed database contents may be discarded. This applies only to disposable local/CI databases. No one drops or resets a shared database without explicit confirmation from its owner.
- App owners edit models and prepare app-specific migration changes on their feature branch, but coordinate generation so there is one migration author per app at a time. The lead reviews the complete dependency graph and orders cross-app migrations. Never hand-edit migration history or let two branches independently create the same app migration number.
- Django choices remain varchar fields with database `CheckConstraint`s that enforce allowed values. Native PostgreSQL enums are not used under the approved mapping. Update the check constraint when adding/removing a choice; include the migration in the same PR.
- Keep `BtreeGistExtension` before the booking exclusion constraint. CI and clean setup must use PostgreSQL 16 and validate extension creation and overlap behavior.
- Before merge, require `makemigrations --check`, clean `migrate`, and app tests. Review generated SQL for changes to constraints, nullability, indexes, delete behavior, or data loss.

## CI and local validation

The existing [.github/workflows/ci.yml](../.github/workflows/ci.yml) runs on Python 3.12 with PostgreSQL 16 and executes:

```bash
python manage.py check
python manage.py makemigrations --check
python manage.py migrate
python manage.py test apps
```

Run the same commands before requesting review. Any new workflow or constraint includes tests for a successful case, invalid input/state, and role/ownership boundaries. PostgreSQL-specific behavior (exclusion constraints, JSON types, indexes) is tested on PostgreSQL, not SQLite.

Local setup starts a disposable database with `docker compose up -d db`, installs `requirements.txt`, and uses `.env.example` as the configuration template. A clean setup was not verified during this contract task: Django is not installed in the current local environment. CI is the current runnable verification path; owners should verify the documented clean setup in the Python 3.12 environment before claiming Gate 0 complete.

## Commits and review

Use short imperative commits, e.g. `Add property availability service`, `Fix application status transitions`. Keep PRs focused and add tests with the implementation. Do not make broad refactors during feature work unless a concrete defect requires it.
