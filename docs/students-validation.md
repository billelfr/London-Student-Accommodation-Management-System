# Students app validation against the baseline (task P1-03)

**Owner:** Serine · **Scope:** `apps/students` only · **Baseline:** the SQL schema (PostgreSQL)
**Compared:** `apps/students/models.py` and `apps/students/migrations/0001_initial.py`
**Baseline file path:** `docs/schema.dbml` 


## 1. Summary

- All 8 students-related tables of the baseline exist as Django models, with the same columns, the same foreign keys and the same unique rules.
- Both enums (`application_status`, `check_status`) have identical values.
- The differences are conventions (section 3) and decisions the baseline leaves open (section 5).
- The baseline has **no ON DELETE rules and no status rules**. Everything in sections 5 and 6 is a decision that needs the team leader's confirmation.
- 21 tests cover the constraints, defaults and deletion behaviour (section 8).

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

## 6. Status rules (to confirm with the leader)

The baseline has no transition rules. This is the proposed set, taken from the project brief (to complete, under review, accepted, refused, wait-listed, withdrawn).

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

**Field rules per status:**

| Status | Must be set |
|---|---|
| submitted and later | `submitted_at` |
| accepted, rejected, wait_listed | `decided_by`, `decided_at` |
| rejected | `decision_reason` (the brief says a refusal keeps its date and reason) |

`check_status` (documents and guarantor checks): `pending` can go to `more_info`, `accepted` or `rejected`; `more_info` goes back to `pending` when the student replies.

## 7. Gaps and decisions needed

| # | Gap | Proposed decision |
|---|---|---|
| G1 | A rejected application can be saved without `decision_reason` or `decided_at` | enforce in a `services.py` function, or add a check constraint |
| G2 | `decided_by`/`decided_at` are not tied to the status | same function as G1 |
| G3 | Status transitions are not enforced anywhere | one `change_status()` service applying the table in section 6 |
| G4 | `submitted` does not require `submitted_at` | set it in the same service when the status becomes `submitted` |
| G5 | `channel` is free text | add choices: online, reception, email |
| G6 | The database does not reject unknown enum values (D5) | acceptable if all writes go through the model; otherwise add `CheckConstraint`s on `status` |
| G7 | `ApplicationGuarantor.reviewed_by` deletion is not tested | add one test |

I did not change any model or migration. If G1 to G6 are accepted, they are code changes and possibly a migration, which only the team leader merges.

## 8. Cross-app coordination

`booking.application_id` is a nullable foreign key in the baseline. The Booking model should decide its `on_delete` for `application`. Since a deleted application leaves its documents (`SET_NULL`), use `SET_NULL` or `PROTECT` consistently, and agree with the person who owns bookings before their PR.

## 9. Migration check

Command: `python manage.py makemigrations --check --dry-run`
Result: No changes detected

## 10. Tests

File: `apps/students/tests.py`. Run: `python manage.py test apps.students`.

| Group | Count | What it proves |
|---|---|---|
| Constraints | 7 | date checks, one profile per user, unique rank, unique guarantor check |
| Defaults | 3 | draft, pending, upload time |
| Deletion behaviour | 11 | the table in section 5 |
