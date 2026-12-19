# PostgreSQL SQL to Django schema reconciliation

**Status:** Mapping selected for this implementation: Django models and migrations are the sole executable schema authority. `schema.sql` is a logical reference, not a second schema to execute alongside migrations. Models now declare database checks for SQL enum value sets; the migration coordinator must generate the corresponding migrations.

**Inputs inspected:** `docs/schema.sql` (the provided SQL baseline), `docs/schema.dbml`, all `apps/*/models.py`, and all tracked app migrations. The SQL file was supplied as the baseline for this report. Django checks could not be run in this environment because Django is not installed; GitHub CI for PRs #14 and #15 passed, but those checks do not validate SQL equivalence.

## Executive result

The SQL file provides 44 domain tables, 9 PostgreSQL enum types, 4 named unique indexes, comments, and foreign-key declarations. The Django model set covers the same broad domains, but the schemas are **not physically interchangeable**. Current migrations create Django-default app-prefixed tables, `BigAutoField` identities, varchar-backed choices, and Django's `on_delete` behavior. SQL uses short table names, `INT` identities, native enum columns, and default PostgreSQL FK actions (`NO ACTION`, since no `ON DELETE` clause is given). The SQL user table is not the schema produced by Django's `AbstractUser` subclass.

The approved mapping intentionally preserves Django's framework conventions while retaining the SQL design's domain entities, relationships, enum values, and uniqueness rules. Differences in physical representation and Django deletion behavior are classified below rather than treated as reasons to duplicate the SQL schema.

## 1. SQL inventory and model mapping

“Mapped” means a Django model with corresponding domain fields exists; it does **not** mean table, type, nullability, or FK semantics match.

| SQL table | Django model | Mapping notes |
|---|---|---|
| `role` | `accounts.Role` | `name` unique in both. SQL `varchar` has no length; Django max 100. SQL identity int vs Django BigAutoField. Default table name differs. |
| `app_user` | `accounts.User` | Major divergence: SQL compact user columns; Django `AbstractUser` includes `password`, `last_login`, `is_superuser`, `is_staff`, `date_joined`, groups and permissions; SQL `role_id` NOT NULL vs Django role nullable; SQL password column is named `password_hash`, Django uses `password`. |
| `university` | `students.University` | Domain fields align; SQL unbounded varchar vs Django bounded lengths; Django website URL validation. Table/id differences. |
| `academic_period` | `students.AcademicPeriod` | Fields align; Django adds end >= start check absent in SQL. |
| `student` | `students.Student` | Fields broadly align; SQL varchar unbounded vs Django bounds. FK delete actions differ (SQL default NO ACTION; Django user CASCADE and university/period SET NULL). |
| `guarantor` | `students.Guarantor` | Fields align broadly; Django varchar bounds/EmailField. SQL student FK default NO ACTION; Django CASCADE. |
| `document` | `students.Document` | Fields align broadly. SQL `uploaded_at` nullable, Django auto_now_add/non-null. SQL FKs have no delete action; Django student CASCADE, application/guarantor SET NULL. |
| `residence` | `properties.Residence` | Fields align broadly; Django max lengths. Manager FK SQL default NO ACTION; Django SET NULL. |
| `building` | `properties.Building` | Fields align; SQL FK default NO ACTION; Django CASCADE. |
| `floor` | `properties.Floor` | Fields align; unique `(building_id,floor_number)` in both. SQL FK default NO ACTION; Django CASCADE. |
| `flat` | `properties.Flat` | Fields align; SQL FK default NO ACTION; Django CASCADE. |
| `accommodation_type` | `properties.AccommodationType` | Fields align broadly. SQL `guarantor_rule` native enum; Django varchar choices. SQL defaults nullable booleans; Django nullable booleans align. |
| `accommodation` | `properties.Accommodation` | Fields align broadly. SQL `status` native enum; Django varchar choices. SQL `flat_id` comment is absent from model. SQL FKs default NO ACTION; Django floor/type PROTECT and flat SET NULL. |
| `accommodation_photo` | `properties.AccommodationPhoto` | Fields align; SQL FK default NO ACTION; Django CASCADE. |
| `facility` | `properties.Facility` | Unique name aligns; lengths and table/id differ. |
| `accommodation_facility` | `properties.AccommodationFacility` / M2M through | Composite PK in SQL; Django model declares two FKs plus unique constraint, normally a unique constraint rather than the same composite-PK mapping. SQL permits nullable key columns as written; Django FKs are non-null. |
| `shared_facility` | `properties.SharedFacility` | Fields align broadly; SQL FKs default NO ACTION; Django residence CASCADE, facility PROTECT. |
| `facility_booking` | `properties.FacilityBooking` | Fields align; Django adds ends_at > starts_at check absent in SQL. SQL FKs default NO ACTION; Django PROTECT. |
| `rate` | `properties.Rate` | Fields align broadly. SQL `unit` native enum; Django varchar choices. SQL decimals have unspecified precision; Django declares precision. Django adds valid_to >= valid_from and amount >= 0 checks absent in SQL. SQL FKs default NO ACTION; Django residence CASCADE, type PROTECT, academic period SET NULL. |
| `unavailability` | `properties.Unavailability` | Fields align broadly. Django adds end date null or >= start check. SQL FKs default NO ACTION; Django accommodation CASCADE, request SET NULL. |
| `status_history` | `properties.StatusHistory` | Fields align broadly. SQL `status` native enum; Django varchar choices. SQL changed_at required; Django auto_now_add. SQL FKs default NO ACTION; Django accommodation CASCADE, changed_by SET NULL. |
| `application` | `students.Application` | Fields align broadly. SQL `status` native enum; Django varchar choices. Django adds end_date > arrival_date check. SQL FKs default NO ACTION; Django student PROTECT, period/decider SET NULL. |
| `application_choice` | `students.ApplicationChoice` | Fields align; unique `(application_id,choice_rank)` in both. SQL choice_rank integer; Django PositiveIntegerField. SQL FKs default NO ACTION; Django application CASCADE, type PROTECT, residence SET NULL. |
| `application_guarantor` | `students.ApplicationGuarantor` | SQL composite primary key; Django has surrogate BigAutoField id plus unique `(application,guarantor)`. `status` is SQL native enum vs Django varchar choices. SQL key columns nullable as written; Django FKs non-null. Delete behavior differs (SQL NO ACTION; Django CASCADE/SET NULL). |
| `booking` | `bookings.Booking` | Fields align broadly. SQL `status` native enum; Django varchar choices. Django adds end > start check and exclusion constraint preventing overlapping offered/confirmed bookings; SQL has no booking exclusion constraint in the file. SQL FKs default NO ACTION; Django application SET NULL, student/accommodation PROTECT. |
| `agreement` | `agreements.Agreement` | Fields align broadly. SQL `status` and `billing_unit` native enums; Django varchar choices. Unique booking/version aligns. Django adds rent >= 0 check absent in SQL. SQL booking FK default NO ACTION; Django PROTECT. |
| `agreement_occupant` | `agreements.AgreementOccupant` | SQL composite primary key; Django surrogate BigAutoField plus unique `(agreement,student)`. SQL FK columns nullable as written; Django non-null. Delete behavior differs (SQL NO ACTION; Django agreement CASCADE, student PROTECT). |
| `right_to_rent_check` | `agreements.RightToRentCheck` | Fields align broadly; SQL FKs default NO ACTION; Django agreement CASCADE, student PROTECT, checker/evidence SET NULL. SQL varchar has no bounds; Django sets limits. |
| `inspection` | `agreements.Inspection` | Fields align; unique `(booking_id,kind)` in both. SQL `kind` is documented varchar (`check_in`/`check_out`); Django choice varchar. SQL booking FK default NO ACTION; Django CASCADE. |
| `inspection_item` | `agreements.InspectionItem` | Fields align broadly; SQL item_condition plain varchar, Django choices. SQL FK default NO ACTION; Django CASCADE. |
| `invoice` | `finance.Invoice` | Fields align broadly; unique invoice_number aligns. SQL period_end >= period_start not stated as constraint; Django adds it. SQL agreement FK default NO ACTION; Django PROTECT. SQL comment says one row per payment due; model does not encode this as a rule. |
| `invoice_line` | `finance.InvoiceLine` | Fields align broadly; Django adds amount >= 0 check absent in SQL. SQL invoice FK default NO ACTION; Django CASCADE. |
| `payment` | `finance.Payment` | Fields align broadly; unique receipt_number aligns. Django adds amount > 0 check absent in SQL. SQL recorded_by required FK; Django PROTECT; student FK SQL NO ACTION vs Django PROTECT. |
| `payment_allocation` | `finance.PaymentAllocation` | SQL composite PK; Django surrogate BigAutoField plus unique `(payment,invoice)`. Django additionally requires allocation amount > 0; SQL has no such check. SQL FKs default NO ACTION; Django PROTECT. |
| `deposit` | `finance.Deposit` | Unique booking_id aligns via OneToOne. Django adds nonnegative amount checks absent in SQL. SQL FK default NO ACTION; Django PROTECT. |
| `deposit_deduction` | `finance.DepositDeduction` | Fields align broadly. Django adds amount >= 0 check absent in SQL. SQL optional FKs default NO ACTION; Django SET NULL; deposit FK SQL NO ACTION vs Django CASCADE. |
| `incident_category` | `operations.IncidentCategory` | Fields align; SQL target_hours is int, Django PositiveIntegerField. |
| `maintenance_request` | `operations.MaintenanceRequest` | Fields align broadly. SQL `urgency` and `status` native enums; Django varchar choices. Django rating 1..5 check and indexes are additional. SQL nullable `photo_path`, Django blank string; SQL status default new; Django same value. SQL FKs default NO ACTION; Django uses PROTECT. |
| `work_order` | `operations.WorkOrder` | Fields align broadly; SQL technician FK default NO ACTION; Django SET NULL. Request FK SQL NO ACTION; Django CASCADE. |
| `complaint_type` | `operations.ComplaintType` | Name aligns; SQL does not declare unique; Django does not declare unique. |
| `complaint` | `operations.Complaint` | Fields align broadly. SQL status reuses request_status enum; Django reuses RequestStatus choices. Django rating 1..5 check and index are extra. FKs SQL NO ACTION; Django student/residence/type PROTECT and handler SET NULL. |
| `message` | `operations.Message` | Fields align broadly; SQL sender nullable comment says null means system message. Django sender SET NULL; recipient CASCADE vs SQL NO ACTION. |
| `favourite` | `operations.Favourite` | Composite `(user_id,feature_key)` primary key aligns with Django 5.2 CompositePrimaryKey. SQL position nullable; Django PositiveIntegerField defaults NOT NULL. User FK SQL NO ACTION; Django CASCADE. |
| `audit_log` | `operations.AuditLog` | Fields align broadly. SQL entity_id int; Django PositiveBigIntegerField. SQL details `json`; Django JSONField typically PostgreSQL jsonb. User FK SQL NO ACTION; Django SET NULL. |

## 2. Enums and status values

The SQL declares these PostgreSQL enum types; current Django models represent corresponding values as `CharField(choices=...)`, so migrations create varchar columns rather than native enums:

| SQL enum | Django choices | Value comparison |
|---|---|---|
| `unit_status` | `properties.UnitStatus` | Values match. |
| `application_status` | `students.ApplicationStatus` | Values match. |
| `booking_status` | `bookings.BookingStatus` | Values match. |
| `agreement_status` | `agreements.AgreementStatus` | Values match. |
| `check_status` | `students.CheckStatus` | Values match. |
| `guarantor_policy` | `properties.GuarantorPolicy` | Values match. |
| `period_unit` | `properties.PeriodUnit`, `agreements.BillingUnit` | Both choice sets match SQL; duplicated domain concept should be intentionally shared or documented. |
| `urgency_level` | `operations.UrgencyLevel` | Values match. |
| `request_status` | `operations.RequestStatus` | Values match; SQL reuses it for complaints too. |

`InspectionKind` and `ItemCondition` are Django choice sets, while SQL uses varchar columns/comments rather than named PostgreSQL enums. Django `choices` are application validation, not database enum enforcement.

## 3. Keys, unique indexes, checks, and extension

SQL declares unique indexes for:

- `floor(building_id,floor_number)` — Django unique constraint matches.
- `application_choice(application_id,choice_rank)` — Django unique constraint matches.
- `agreement(booking_id,version)` — Django unique constraint matches.
- `inspection(booking_id,kind)` — Django unique constraint matches.

SQL composite primary keys occur on `accommodation_facility`, `application_guarantor`, `agreement_occupant`, `payment_allocation`, and `favourite`. Django uses a surrogate primary key plus a uniqueness constraint for the first four models; `Favourite` uses a composite primary key. Foreign key nullability in the SQL join tables is nullable as written, while Django relationship fields are non-null.

The Django models add several checks not declared in SQL: academic period ordering, application and booking date ordering, facility booking ordering, rate validity/nonnegative amount, unavailability date ordering, agreement rent nonnegative, invoice period ordering, invoice-line/payment/allocation/deposit/deduction amount checks, and maintenance/complaint rating range. Django models now also declare checks for enum-choice value sets, preserving the value restrictions of SQL enums while storing values as varchar. The corresponding enum check migrations have now been generated as coordinated app migrations. They still need clean PostgreSQL CI validation as part of the Phase 1 gate.

The migration `apps/bookings/migrations/0002_initial.py` installs PostgreSQL `btree_gist` before adding the exclusion constraint. The SQL reference now records the same extension and named constraint. Verify both on clean PostgreSQL 16 during coordinated migration validation.

Indexes in Django also include operational indexes on maintenance/complaint/audit records that are not declared in the SQL file. These are additional indexes, not logical mismatches, but must be called out in the final mapping decision.

## 4. Referential actions and nullability

Every SQL FK is declared `DEFERRABLE INITIALLY IMMEDIATE` without an `ON DELETE` clause. PostgreSQL therefore uses `NO ACTION` as its delete behavior. The selected mapping retains each model's explicit Django `on_delete` choice (CASCADE, PROTECT, SET_NULL) rather than treating SQL `NO ACTION` as the desired Django behavior. These semantics differ and must be considered when implementing deletion workflows, especially for financial history, documents, agreement/inspection history, and user removal.

The selected mapping retains Django's current field nullability. This means some join-table FKs and `favourite.position` are required in Django even though the SQL reference leaves them nullable; Django string fields may store an empty string where SQL permits NULL. These are intentional application-level mappings, not claims of physical SQL equivalence.

## 5. Physical naming and types

- No model declares `Meta.db_table`; Django's default table names are app-prefixed (`accounts_role`, `students_student`, `properties_accommodation`, etc.), unlike SQL short names.
- Django settings set `DEFAULT_AUTO_FIELD = BigAutoField`; SQL identities are `INT`/32-bit.
- SQL decimals generally omit precision/scale. Keep the explicit Django precision/scale, particularly money (`numeric(10,2)`); `schema.sql` is not a physical DDL contract.
- SQL timestamps are `timestamp` (without explicit time zone); keep Django `USE_TZ=True` and PostgreSQL `timestamp with time zone`.
- Keep Django `JSONField` as PostgreSQL `jsonb`; the SQL `json` type is conceptual.
- SQL varchar fields are usually unbounded; Django fields use maximum lengths. This is safer application validation but not physically identical.

## 6. Approved mapping decisions

1. Keep the Django `AbstractUser`-based custom user and Django's auth/admin fields. SQL `app_user` is the conceptual user record, not a literal table definition. The nullable Django role supports Django account creation; role assignment remains an application workflow.
2. Keep Django's app-prefixed table names and `BigAutoField` primary keys. Do not set `db_table` or change the project-wide auto field to imitate the SQL names and 32-bit IDs.
3. Keep `CharField(choices=...)` for SQL enum domains and enforce each enum's allowed values with database check constraints. Native PostgreSQL enums are intentionally not used.
4. Keep Django's current relationship nullability and deletion policies. SQL's default `NO ACTION` is not treated as the desired Django behavior. Keep the four association models' surrogate IDs plus unique pair constraints; keep `Favourite`'s composite key. Join-table FKs remain required in Django even where SQL's omitted `NOT NULL` would make them nullable.
5. Keep the existing stricter date, amount, and rating checks as application invariants. Preserve the booking exclusion constraint and `btree_gist` requirement; the SQL reference now records both.
6. Keep model-level decimal precision and `USE_TZ=True`. Treat SQL decimals without precision and timestamps without timezone as underspecified conceptual types. Django `JSONField` remains PostgreSQL `jsonb`; bounded Django strings and URL/email validation remain intentional.
7. Preserve the app-specific operational indexes and timestamp defaults. They are Django implementation choices, not missing domain entities.

These decisions authorize the model representation only. The migration coordinator must create/update migrations as a coordinated step; no developer should generate migrations independently.

## 7. Reproducible validation plan

After the migration coordinator implements the approved mapping:

1. Use the project-supported Python 3.12 environment and install `requirements.txt`.
2. Start a **disposable local** PostgreSQL 16 instance using Docker Compose; do not use a shared DB.
3. Run `python manage.py check` and `python manage.py makemigrations --check`.
4. Apply migrations from an empty database with `python manage.py migrate`.
5. Compare PostgreSQL catalog output (`\dt`, `\d+ <table>`, `pg_type`, `pg_constraint`, `pg_indexes`) with the approved mapping, including `btree_gist` and exclusion constraint.
6. Run `python manage.py test apps` and add explicit tests for constraints and deletion behavior where SQL/Django differences were resolved.

## Source references

- Baseline: `docs/schema.sql`
- Older logical diagram: `docs/schema.dbml`
- Settings: `config/settings.py`
- Models: `apps/accounts/models.py`, `apps/properties/models.py`, `apps/students/models.py`, `apps/bookings/models.py`, `apps/agreements/models.py`, `apps/finance/models.py`, `apps/operations/models.py`
- Migrations: `apps/*/migrations/`
- Booking extension/constraint: `apps/bookings/migrations/0002_initial.py`
