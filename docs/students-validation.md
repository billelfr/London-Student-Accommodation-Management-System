# Students app validation and application rules (tasks P1-03 and P3-03)

**Owner:** Serine · **Scope:** `apps/students` only · **Baseline:** the SQL schema (PostgreSQL)
**Compared:** `apps/students/models.py` and `apps/students/migrations/0001_initial.py`
**Baseline file path:** `docs/schema.dbml`

Sections 1–5 and 8–9 are the P1-03 schema validation. Sections 6, 6b, 7 and 11 are the P3-03 transition table and completeness matrix, which turn the P1-03 proposals into enforced rules.


## 1. Summary

- All 8 students-related tables of the baseline exist as Django models, with the same columns, the same foreign keys and the same unique rules.
- Both enums (`application_status`, `check_status`) have identical values.
- The differences are conventions (section 3) and decisions the baseline leaves open (section 5).
- The baseline has **no ON DELETE rules and no status rules**. Section 5 is still a set of decisions for the team leader; section 6 is no longer a proposal — P3-03 implements it.
- 121 tests cover the constraints, defaults, deletion behaviour, endpoints, the transition table and the completeness matrix (section 10).

## 2. Table mapping

Legend: NN = NOT NULL. "Django" shows the field type and its `on_delete` where it is a foreign key.

### university
| SQL column | Django field | Match |
|---|---|---|
| id | automatic id | yes |
| name varchar NN | `CharField(200)` | yes |
| address varchar | `CharField(500, blank)` | yes |
| website varchar | `URLField(blank)` | yes |

### academic_period
| SQL column | Django field | Match |
|---|---|---|
| name varchar NN | `CharField(100)` | yes |
| start_date, end_date date NN | `DateField` | yes |
| (no check) | `CheckConstraint end_date >= start_date` | extra rule added in Django |

### student
| SQL column | Django field | Match |
|---|---|---|
| user_id int unique NN, FK app_user | `OneToOneField(User, CASCADE)` | yes |
| university_id FK, nullable | `ForeignKey(University, SET_NULL, null)` | yes |
| academic_period_id FK, nullable | `ForeignKey(AcademicPeriod, SET_NULL, null)` | yes |
| current_address, student_number, course, study_level, emergency_name, emergency_phone, emergency_relation (varchar) | `CharField(blank)` | yes, see D1 |
| course_start_date, intended_arrival_date (date) | `DateField(null)` | yes |

### guarantor
| SQL column | Django field | Match |
|---|---|---|
| student_id FK NN | `ForeignKey(Student, CASCADE)` | yes |
| full_name varchar NN | `CharField(200)` | yes |
| relationship, address, phone (varchar) | `CharField(blank)` | yes, see D1 |
| email varchar | `EmailField(blank)` | yes (adds email validation) |

### document
| SQL column | Django field | Match |
|---|---|---|
| student_id FK NN | `ForeignKey(Student, CASCADE)` | yes |
| application_id FK, nullable | `ForeignKey(Application, SET_NULL, null)` | yes |
| guarantor_id FK, nullable | `ForeignKey(Guarantor, SET_NULL, null)` | yes |
| doc_type, file_path varchar NN | `CharField(100)`, `CharField(500)` | yes |
| status check_status default 'pending' | `CharField(choices, default pending)` | yes, see D2 |
| uploaded_at timestamp | `DateTimeField(auto_now_add)` | filled automatically |

### application
| SQL column | Django field | Match |
|---|---|---|
| student_id FK NN | `ForeignKey(Student, PROTECT)` | yes |
| academic_period_id FK, nullable | `ForeignKey(AcademicPeriod, SET_NULL, null)` | yes |
| arrival_date, end_date date NN | `DateField` | yes |
| (no check) | `CheckConstraint end_date > arrival_date` | extra rule added in Django |
| max_budget decimal | `DecimalField(10, 2, null)` | yes |
| preferences, officer_notes, decision_reason text | `TextField(blank)` | yes, see D1 |
| channel varchar (comment: online, reception, email) | `CharField(30, blank)` | no choices defined, see G5 |
| status application_status default 'draft' | `CharField(choices, default draft)` | yes, see D2 |
| decided_by FK app_user, nullable | `ForeignKey(User, SET_NULL, null)` | yes |
| decided_at, submitted_at timestamp | `DateTimeField(null)` | yes |

### application_choice
| SQL column | Django field | Match |
|---|---|---|
| application_id FK NN | `ForeignKey(Application, CASCADE)` | yes |
| choice_rank int NN | `PositiveIntegerField` | yes (also blocks negatives) |
| type_id FK NN | `ForeignKey(AccommodationType, PROTECT)` | yes |
| residence_id FK, nullable | `ForeignKey(Residence, SET_NULL, null)` | yes |
| borough varchar | `CharField(100, blank)` | yes |
| UNIQUE (application_id, choice_rank) | `UniqueConstraint` | yes |

### application_guarantor
| SQL column | Django field | Match |
|---|---|---|
| PK (application_id, guarantor_id) | own `id` plus `UniqueConstraint` on the pair | same meaning, see D3 |
| application_id, guarantor_id FK | `ForeignKey(..., CASCADE)` | yes |
| status check_status default 'pending' | `CharField(choices, default pending)` | yes, see D2 |
| reviewed_by FK app_user, nullable | `ForeignKey(User, SET_NULL, null)` | yes |
| reviewed_at timestamp, note text | `DateTimeField(null)`, `TextField(blank)` | yes |

## 3. Differences that come from Django conventions (no action needed)

| # | Baseline | Django | Why it is acceptable |
|---|---|---|---|
| D1 | Optional text columns are nullable | `blank=True`, stored as an empty string, never NULL | Django convention for text fields |
| D2 | `status` columns are nullable with a default | NOT NULL with a default | stricter, and the default still applies |
| D3 | Composite primary key on `application_guarantor` | surrogate `id` plus a unique pair | same rule, simpler for Django |
| D4 | `varchar` without a length | `max_length` required | lengths chosen generously |
| D5 | PostgreSQL `ENUM` types | text column with `choices` | **the database itself does not reject an unknown value**, only model and form validation does |
| D6 | `timestamp` | `DateTimeField`, timezone-aware (`USE_TZ`) | standard Django |

## 4. Constraints

| Constraint | Baseline | Django |
|---|---|---|
| One student profile per user | UNIQUE student.user_id | `OneToOneField` |
| One rank per choice per application | unique index | `unique_application_choice_rank` |
| One guarantor check per application and guarantor | composite PK | `unique_guarantor_per_application` |
| Academic period ends on or after it starts | none | `academic_period_end_on_or_after_start` |
| Application ends after arrival | none | `application_end_after_arrival` |

## 5. Ownership references and deletion behaviour

The baseline declares every foreign key without an ON DELETE rule, which means PostgreSQL refuses to delete a parent that still has children. The Django models choose a rule per field. **Each choice below is a decision to confirm.**

| Reference | Django rule | Effect | Test |
|---|---|---|---|
| Student.user | CASCADE | deleting a user deletes the profile | `test_user_with_applications_cannot_be_deleted` |
| Student.university | SET_NULL | student kept, university cleared | `test_deleting_a_university_clears_it_on_students` |
| Student.academic_period | SET_NULL | student kept, period cleared | `test_deleting_an_academic_period_clears_it_on_students_and_applications` |
| Guarantor.student | CASCADE | guarantors go with the student | `test_student_without_applications_takes_guarantors_and_documents_with_it` |
| Document.student | CASCADE | documents go with the student | same test |
| Document.application | SET_NULL | documents survive their application | `test_deleting_an_application_keeps_its_documents` |
| Document.guarantor | SET_NULL | documents survive their guarantor | `test_deleting_a_guarantor_keeps_documents_and_removes_checks` |
| Application.student | **PROTECT** | a student with applications cannot be deleted | `test_student_with_applications_cannot_be_deleted` |
| Application.academic_period | SET_NULL | application kept | academic period test above |
| Application.decided_by | SET_NULL | application kept if the officer is deleted | `test_deleting_the_deciding_officer_keeps_the_application` |
| ApplicationChoice.application | CASCADE | choices go with the application | `test_deleting_an_application_removes_choices_and_guarantor_checks` |
| ApplicationChoice.type | **PROTECT** | a type used in a choice cannot be deleted | `test_accommodation_type_used_in_a_choice_cannot_be_deleted` |
| ApplicationChoice.residence | SET_NULL | choice kept | `test_deleting_a_residence_clears_it_on_choices` |
| ApplicationGuarantor.application / guarantor | CASCADE | checks go with either side | application and guarantor deletion tests |
| ApplicationGuarantor.reviewed_by | SET_NULL | check kept | not tested yet |

**Important interaction:** `Student.user` is CASCADE but `Application.student` is PROTECT. Deleting a user who has applications therefore fails with a `ProtectedError`. That is the safe outcome (financial and history records must not disappear), and a test proves it. Users should be deactivated (`is_active = false`), not deleted.

## 6. Status rules — implemented in task P3-03

The baseline has no transition rules. The set below was proposed here in P1-03 and is now executable: `services.APPLICATION_TRANSITIONS` **is** this table, and `transition_application()` is the only supported way to change `Application.status`.

**Allowed transitions for `application.status`:**

| From | To |
|---|---|
| draft | submitted, withdrawn |
| submitted | incomplete, under_review, withdrawn |
| incomplete | submitted, withdrawn |
| under_review | accepted, rejected, wait_listed, incomplete, withdrawn |
| wait_listed | accepted, rejected, withdrawn |
| accepted | withdrawn (only while no confirmed booking exists) |
| rejected, withdrawn | none (final) |

Note the consequence of the second row: **`submitted` has no edge to a decision.** An officer takes an application `under_review` first. This is what the table said in P1-03, but the code written before P3-03 allowed `submitted → accepted` directly, so this is a behaviour change — see section 11.

**Who may drive a transition:** `submitted` and `withdrawn` express the student's own intent and may be driven by the applicant or by staff; the five staff outcomes may only be driven by a user holding `accommodation_officer`, `residence_manager` or `manager`. The service enforces this in addition to the `role_required` decorator on the views, because ownership is a business rule rather than a page-level permission.

**Field rules per status:**

| Status | Must be set | Enforced by |
|---|---|---|
| submitted and later | `submitted_at` | stamped by `transition_application` |
| accepted, rejected, wait_listed | `decided_by`, `decided_at` | stamped by `transition_application` |
| rejected | `decision_reason` | `REASON_REQUIRED_STATUSES` |
| incomplete | `decision_reason` | `REASON_REQUIRED_STATUSES` — added in P3-03, see section 11 |

`check_status` (documents and guarantor checks) is enforced by `services.CHECK_TRANSITIONS`: `pending` → `more_info`, `accepted`, `rejected`; `more_info` → `pending`, `accepted`, `rejected`; a decided check may be corrected (`accepted` ↔ `rejected`) but cannot return to an undecided state — the student uploads a replacement, which arrives as a new `pending` document.

## 6b. Completeness matrix — implemented in task P3-03

`services.APPLICATION_COMPLETENESS` is a list of rules; each one names the statuses it gates, so requirements tighten as the application advances. `validate_application_completeness(application, *, target_status=SUBMITTED)` raises a `ValidationError` carrying **every** unmet rule, so a student fixes the whole file in one pass. `completeness_report()` returns the same rules as a checklist for the application pages.

| # | Rule | submitted | accepted |
|---|---|---|---|
| 1 | `academic_period` is set | required | required |
| 2 | the stay `[arrival_date, end_date)` overlaps that period | required | required |
| 3 | at least one accommodation choice | required | required |
| 4 | choice ranks are 1..n with no gaps | required | required |
| 5 | a passport/ID and a proof of enrolment are uploaded and not rejected | required | required |
| 6 | at least one guarantor is linked | required | required |
| 7 | every linked guarantor has an identity document | required | required |
| 8 | both required documents have been **accepted** | — | required |
| 9 | at least one guarantor check has been **accepted** | — | required |

Rule 2 uses the same half-open interval as the availability contract in `conventions.md`, so the two cannot disagree about the final day of a stay.

Rules 5, 7 and 8 need `doc_type` to be a controlled vocabulary: "Passport", "passport" and "passeport" are three different requirements to a string comparison. P3-03 therefore adds `DocumentType` choices and the `document_doc_type_valid` check constraint (migration `students/0003`), which closes G6 for documents.

## 7. Gaps and decisions needed

| # | Gap | Status |
|---|---|---|
| G1 | A rejected application can be saved without `decision_reason` or `decided_at` | **Closed** in P3-03 — `REASON_REQUIRED_STATUSES` and the `decided_*` stamping in `transition_application` |
| G2 | `decided_by`/`decided_at` are not tied to the status | **Closed** in P3-03 — same function |
| G3 | Status transitions are not enforced anywhere | **Closed** in P3-03 — `APPLICATION_TRANSITIONS` + `transition_application` |
| G4 | `submitted` does not require `submitted_at` | **Closed** in P3-03 — stamped on the transition |
| G5 | `channel` is free text | **Open.** Out of scope for P3-03; still needs choices (online, reception, email) and a check constraint |
| G6 | The database does not reject unknown enum values (D5) | **Partly closed.** `application.status`, `check_status` and now `document.doc_type` all carry check constraints |
| G7 | `ApplicationGuarantor.reviewed_by` deletion is not tested | **Open** |

## 11. Behaviour changes introduced by P3-03 (for review)

These tighten rules the code previously left open. Each one is a deliberate choice, not a side effect, and the lead should confirm them.

1. **`submitted` can no longer be decided directly.** The officer takes the application `under_review` first. This is what section 6 has said since P1-03; the pre-P3-03 code disagreed with its own documentation. It also makes "nobody has looked at this yet" a distinguishable state for the P4-02 pipeline reports. Six existing tests gained an explicit under-review step.
2. **`incomplete` now requires a reason,** like `rejected`. Telling a student their file is incomplete without saying what is missing is not actionable; the reason is included in the notification.
3. **Submission now requires a complete file,** not just one accommodation choice. The nine rules are in section 6b.
4. **`doc_type` is a fixed list** (`DocumentType`) rather than free text, with a database check constraint. Existing free-text values in tests were migrated to the new values; there is no production data.
5. **A decided document or guarantor check cannot return to `pending`.** It may be corrected between `accepted` and `rejected`.
6. **Notifications are sent on commit** (`transaction.on_commit`), so a rolled-back transition can no longer tell a student about a status change that never happened.
7. **`transition_application` takes a row lock** on the application before judging it, so two officers deciding at the same moment are serialised.

**Cross-app note (P3-01):** `bookings.services.create_offer` already refuses an application that is not `accepted`, and nothing outside `apps/students` writes `Application.status`. The tightened table does not change that interface — it only changes how an application reaches `accepted`.

**Contract note:** `conventions.md` specifies `validate_application_completeness(application) -> None`. The implementation adds a keyword-only `target_status` that defaults to `submitted`, so the contracted call shape is unchanged; the extra argument is what lets one matrix serve both the submission and the acceptance gates.

## 8. Cross-app coordination

`booking.application_id` is a nullable foreign key in the baseline. The Booking model should decide its `on_delete` for `application`. Since a deleted application leaves its documents (`SET_NULL`), use `SET_NULL` or `PROTECT` consistently, and agree with the person who owns bookings before their PR.

## 9. Migration check

Command: `python manage.py makemigrations --check --dry-run`
Result: No changes detected.

P3-03 adds one migration, `students/0003_alter_document_doc_type_and_more`: `doc_type` gains `choices` and the `document_doc_type_valid` check constraint. No column is added, removed or made narrower, and no data is lost.

## 10. Tests

Run: `python manage.py test apps.students` — **121 tests, all passing**. Whole project: 326.

| Group | File | Count | What it proves |
|---|---|---|---|
| Constraints | `tests.py` | 7 | date checks, one profile per user, unique rank, unique guarantor check |
| Defaults | `tests.py` | 3 | draft, pending, upload time |
| Deletion behaviour | `tests.py` | 11 | the table in section 5 |
| Endpoints and roles | `tests.py`, `test_permissions.py`, `test_post_only_views.py`, `test_review_views.py` | 27 | ownership, role boundaries, POST-only, staff review views |
| Decisions | `test_decision_form.py`, `test_decision_service.py` | 10 | the rejection reason rule at both layers |
| **Transition table (P3-03)** | `test_transitions.py` | **33** | all 64 ordered status pairs against section 6, field rules, actor rules, locking, notification, audit, and the pages offering only legal outcomes |
| **Completeness matrix (P3-03)** | `test_completeness.py` | **30** | every rule in section 6b blocks a file when unmet, at both stages, plus a coverage guard that fails if a rule is added without a test |
