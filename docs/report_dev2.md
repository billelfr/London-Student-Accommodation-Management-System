# Dev 2 Report — Students, Applications, Offers, and Bookings

## 1. Scope
Owned modules in the London Student Accommodation Management System:

- **Models (completed & merged earlier)**:
  - `apps/students`: `University`, `AcademicPeriod`, `Student`, `Guarantor`, `Application`, `ApplicationChoice`, `ApplicationGuarantor`, `Document`.
  - `apps/bookings`: `Booking` (with `CheckConstraint` for `end_date > start_date` and PostgreSQL `ExclusionConstraint` preventing overlapping `offered`/`confirmed` bookings per accommodation).
- **Features**:
  1. Student sign-up
  2. Student profile (view & edit)
  3. Guarantors (CRUD, search, printable list)
  4. Applications & documents (draft, edit, choices, guarantor links, document upload, submit, withdraw, staff review & decision)
  5. Offers (create, expiry check, accept, decline)
  6. Bookings (student & staff lists, cancellation, search/filters, printable list)

---

## 2. Architecture
Following `docs/architecture.md`:

- **Business logic in `services.py`**:
  - `apps/students/services.py`: `register_student`, `get_or_create_student_profile`, `update_student_profile`, `create_guarantor`, `update_guarantor`, `delete_guarantor`, `create_application`, `update_application`, `add_application_choice`, `remove_application_choice`, `attach_guarantor_to_application`, `upload_document`, `submit_application`, `withdraw_application`, `decide_application`, `review_document`, `review_application_guarantor`.
  - `apps/bookings/services.py`: `create_offer` (catches PostgreSQL `ExclusionConstraint` `IntegrityError` and raises `ValidationError`), `confirm` (checks expiry and marks expired if past due), `decline`, `cancel`.
- **Validation in `forms.py`**:
  - `apps/students/forms.py`: `StudentSignUpForm`, `UserContactForm`, `StudentProfileForm`, `GuarantorForm`, `ApplicationForm`, `ApplicationChoiceForm`, `ApplicationGuarantorForm`, `DocumentUploadForm`, `ApplicationDecisionForm`, `CheckStatusReviewForm`.
  - `apps/bookings/forms.py`: `OfferForm`.
- **Thin HTTP handlers in `views.py`** with namespaced URLs:
  - `students:*` mounted under `/students/` (`apps/students/urls.py`).
  - `bookings:*` mounted under `/bookings/` (`apps/bookings/urls.py`).
- **Role-aware navigation** in `templates/base.html` with flash messages.

---

## 3. "Done Means" Checklist

### Role checks
- `@login_required` + `@role_required("student")` on student profile, guarantors, student applications, and student bookings.
- Ownership scoping (`get_object_or_404(..., student=student)`) prevents students from viewing or modifying another student's guarantors, applications, or bookings.
- `@login_required` + `@role_required("accommodation_officer", "residence_manager", "manager")` on staff student directory, staff application review, offer creation, and staff booking management.
- Public sign-up forces `role = "student"` server-side and redirects already-authenticated users.

### Search and filters
- **Guarantors** (`/students/guarantors/`): search by name, email, relationship, or phone (`?q=`).
- **Student directory** (`/students/directory/`): search by name, email, student number, or course; filter by university and academic period.
- **Student applications** (`/students/applications/`): filter by status.
- **Staff applications** (`/students/staff/applications/`): search by student name, email, or student number; filter by status and academic period.
- **Student bookings** (`/bookings/mine/`): filter by status.
- **Staff bookings** (`/bookings/staff/`): search by student name, email, room code, or room number; filter by status.

### Printable lists
All list views include a **Print list** button (`window.print()`) with clean table markup:
- `templates/students/guarantor_list.html`
- `templates/students/student_list.html`
- `templates/students/application_list.html`
- `templates/students/staff_application_list.html`
- `templates/bookings/my_bookings.html`
- `templates/bookings/booking_list.html`

### Automated tests
- `apps/students/tests.py`:
  - `StudentSignUpTests`: successful sign-up (creates `student` role, `Student` profile, auto-login), duplicate email (case-insensitive) & mismatched password rejection.
  - `StudentProfileTests`: login required, profile edit updates both `User` and `Student`, non-student denied (`403`).
  - `GuarantorTests`: full CRUD + search, ownership isolation (`404` for other student's guarantor).
  - `StudentDirectoryTests`: student forbidden (`403`), officer search & university filter.
  - `ApplicationAndDocumentTests`: submit requires ≥1 choice, draft creation, choice/guarantor/document upload, staff review of guarantor & document, decision workflow, student forbidden from staff pages (`403`).
- `apps/bookings/tests.py`:
  - `BookingServiceAndViewTests`: offer creation, PostgreSQL no-overlap enforcement (`ValidationError`), confirm workflow, expired offer handling, decline/cancel freeing the room, role checks (`403` / `404`), and staff search/filter.

Run locally after setting up `.venv`, `.env`, and Docker PostgreSQL:
```powershell
python manage.py check
python manage.py test apps.students apps.bookings
```

### Screenshots for the manual (capture after starting the server)
1. Student sign-up (`/students/signup/`)
2. Student profile view (`/students/profile/`)
3. Guarantors list with search & print button (`/students/guarantors/`)
4. Student application detail with choices, guarantor link, and document upload (`/students/applications/<id>/`)
5. Staff application review & decision page (`/students/staff/applications/<id>/`)
6. Offer creation form (`/bookings/staff/applications/<id>/offer/`)
7. Student bookings/offers page (`/bookings/mine/`)
8. Staff bookings list with search, status filter & print button (`/bookings/staff/`)

---

## 4. Security Observations & Recommended Future Improvements
1. **Configure `AUTH_PASSWORD_VALIDATORS` in `config/settings.py`**: `StudentSignUpForm.clean()` calls Django's `validate_password()`, but `AUTH_PASSWORD_VALIDATORS` is not yet defined in `config/settings.py`, so Django currently runs no password strength validators. Adding the standard Django validators will enforce minimum length, common-password, and numeric-only checks project-wide.
2. **Pass `user` context to `validate_password()`**: Constructing a temporary `User(email=..., first_name=..., last_name=...)` and passing it as `validate_password(password1, user=...)` enables `UserAttributeSimilarityValidator` to reject passwords too similar to the student's name or email.
3. **Handle simultaneous duplicate-email `IntegrityError`**: While `clean_email()` prevents normal duplicate registrations, catching `IntegrityError` inside `register_student()` protects against race conditions if two concurrent requests submit the same email simultaneously.
4. **Already enforced**: PBKDF2 password hashing via `create_user()`, server-side `student` role assignment (no privilege escalation), CSRF tokens on all state-changing forms, ORM query parameterization (SQL injection protection), template auto-escaping (XSS protection), and UUID-based filenames for uploaded documents.
