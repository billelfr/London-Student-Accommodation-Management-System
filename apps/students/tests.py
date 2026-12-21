
import itertools
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.accounts.models import Role
from .services import (
    add_application_choice,
    create_application,
    create_guarantor,
    decide_application,
    register_student,
    submit_application,
    upload_document,
)

User = get_user_model()


from apps.properties.models import AccommodationType, Residence

from .models import (
    AcademicPeriod,
    Application,
    ApplicationChoice,
    ApplicationGuarantor,
    ApplicationStatus,
    CheckStatus,
    Document,
    DocumentType,
    Guarantor,
    Student,
    University,
)
from .test_support import make_acceptable, make_submittable, take_under_review

_counter = itertools.count(1)

def make_user():
    """Create a user.

    TODO: if the custom User model of `accounts` needs more required fields
    (role, first_name, last_name...), add them here, in this one place.
    """
    User = get_user_model()
    n = next(_counter)
    return User.objects.create_user(
        **{User.USERNAME_FIELD: f"user{n}@example.com"}, password="pass12345"
    )


def make_student():
    return Student.objects.create(user=make_user())


def make_application(student, **extra):
    data = {"arrival_date": date(2027, 1, 10), "end_date": date(2027, 6, 30)}
    data.update(extra)
    return Application.objects.create(student=student, **data)


def make_type():
    return AccommodationType.objects.create(name="Single room", capacity=1)


class ConstraintTests(TestCase):
    def test_academic_period_end_before_start_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            AcademicPeriod.objects.create(
                name="Bad", start_date=date(2027, 9, 1), end_date=date(2027, 1, 1)
            )

    def test_academic_period_one_day_long_is_accepted(self):
        AcademicPeriod.objects.create(
            name="One day", start_date=date(2027, 9, 1), end_date=date(2027, 9, 1)
        )

    def test_application_end_must_be_after_arrival(self):
        student = make_student()
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_application(
                student, arrival_date=date(2027, 1, 10), end_date=date(2027, 1, 10)
            )

    def test_one_student_profile_per_user(self):
        user = make_user()
        Student.objects.create(user=user)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Student.objects.create(user=user)

    def test_choice_rank_is_unique_per_application(self):
        application = make_application(make_student())
        room_type = make_type()
        ApplicationChoice.objects.create(
            application=application, choice_rank=1, type=room_type
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            ApplicationChoice.objects.create(
                application=application, choice_rank=1, type=room_type
            )

    def test_same_rank_is_allowed_on_another_application(self):
        room_type = make_type()
        for _ in range(2):
            application = make_application(make_student())
            ApplicationChoice.objects.create(
                application=application, choice_rank=1, type=room_type
            )

    def test_guarantor_can_be_checked_once_per_application(self):
        student = make_student()
        application = make_application(student)
        guarantor = Guarantor.objects.create(student=student, full_name="A. Parent")
        ApplicationGuarantor.objects.create(application=application, guarantor=guarantor)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ApplicationGuarantor.objects.create(
                application=application, guarantor=guarantor
            )

class DefaultValueTests(TestCase):
    def test_new_application_is_a_draft(self):
        application = make_application(make_student())
        self.assertEqual(application.status, ApplicationStatus.DRAFT)

    def test_new_document_is_pending_with_upload_time(self):
        student = make_student()
        document = Document.objects.create(
            student=student,
            doc_type=DocumentType.PROOF_OF_ENROLMENT,
            file_path="docs/a.pdf",
        )
        self.assertEqual(document.status, CheckStatus.PENDING)
        self.assertIsNotNone(document.uploaded_at)

    def test_new_guarantor_check_is_pending(self):
        student = make_student()
        application = make_application(student)
        guarantor = Guarantor.objects.create(student=student, full_name="A. Parent")
        check = ApplicationGuarantor.objects.create(
            application=application, guarantor=guarantor
        )
        self.assertEqual(check.status, CheckStatus.PENDING)



class DeletionBehaviourTests(TestCase):
    def test_user_with_applications_cannot_be_deleted(self):
        student = make_student()
        make_application(student)
        with self.assertRaises(ProtectedError):
            student.user.delete()
        self.assertTrue(Student.objects.filter(pk=student.pk).exists())

    def test_student_with_applications_cannot_be_deleted(self):
        student = make_student()
        make_application(student)
        with self.assertRaises(ProtectedError):
            student.delete()

    def test_student_without_applications_takes_guarantors_and_documents_with_it(self):
        student = make_student()
        Guarantor.objects.create(student=student, full_name="A. Parent")
        Document.objects.create(
            student=student, doc_type=DocumentType.PASSPORT, file_path="docs/id.pdf"
        )
        student.delete()
        self.assertEqual(Guarantor.objects.count(), 0)
        self.assertEqual(Document.objects.count(), 0)

    def test_deleting_an_application_removes_choices_and_guarantor_checks(self):
        student = make_student()
        application = make_application(student)
        guarantor = Guarantor.objects.create(student=student, full_name="A. Parent")
        ApplicationChoice.objects.create(
            application=application, choice_rank=1, type=make_type()
        )
        ApplicationGuarantor.objects.create(application=application, guarantor=guarantor)
        application.delete()
        self.assertEqual(ApplicationChoice.objects.count(), 0)
        self.assertEqual(ApplicationGuarantor.objects.count(), 0)
        self.assertTrue(Guarantor.objects.filter(pk=guarantor.pk).exists())

    def test_deleting_an_application_keeps_its_documents(self):
        student = make_student()
        application = make_application(student)
        document = Document.objects.create(
            student=student,
            application=application,
            doc_type=DocumentType.PROOF_OF_ENROLMENT,
            file_path="docs/a.pdf",
        )
        application.delete()
        document.refresh_from_db()
        self.assertIsNone(document.application)

    def test_deleting_a_guarantor_keeps_documents_and_removes_checks(self):
        student = make_student()
        application = make_application(student)
        guarantor = Guarantor.objects.create(student=student, full_name="A. Parent")
        ApplicationGuarantor.objects.create(application=application, guarantor=guarantor)
        document = Document.objects.create(
            student=student,
            guarantor=guarantor,
            doc_type=DocumentType.GUARANTOR_INCOME,
            file_path="docs/p.pdf",
        )
        guarantor.delete()
        document.refresh_from_db()
        self.assertIsNone(document.guarantor)
        self.assertEqual(ApplicationGuarantor.objects.count(), 0)

    def test_deleting_a_university_clears_it_on_students(self):
        university = University.objects.create(name="UCL")
        student = Student.objects.create(user=make_user(), university=university)
        university.delete()
        student.refresh_from_db()
        self.assertIsNone(student.university)

    def test_deleting_an_academic_period_clears_it_on_students_and_applications(self):
        period = AcademicPeriod.objects.create(
            name="2027", start_date=date(2027, 9, 1), end_date=date(2028, 6, 30)
        )
        student = Student.objects.create(user=make_user(), academic_period=period)
        application = make_application(student, academic_period=period)
        period.delete()
        student.refresh_from_db()
        application.refresh_from_db()
        self.assertIsNone(student.academic_period)
        self.assertIsNone(application.academic_period)

    def test_deleting_the_deciding_officer_keeps_the_application(self):
        officer = make_user()
        application = make_application(make_student(), decided_by=officer)
        officer.delete()
        application.refresh_from_db()
        self.assertIsNone(application.decided_by)

    def test_accommodation_type_used_in_a_choice_cannot_be_deleted(self):
        room_type = make_type()
        ApplicationChoice.objects.create(
            application=make_application(make_student()), choice_rank=1, type=room_type
        )
        with self.assertRaises(ProtectedError):
            room_type.delete()

    def test_deleting_a_residence_clears_it_on_choices(self):
        residence = Residence.objects.create(
            code="CAM01", name="Camden House", address="1 High St",
            borough="Camden", postcode="NW1 0AA",
        )
        choice = ApplicationChoice.objects.create(
            application=make_application(make_student()),
            choice_rank=1,
            type=make_type(),
            residence=residence,
        )
        residence.delete()
        choice.refresh_from_db()
        self.assertIsNone(choice.residence)


# Student-facing workflows and application lifecycle regression tests.
class StudentSignUpTests(TestCase):
    def test_signup_creates_student_role_and_profile_and_logs_in(self):
        response = self.client.post(
            reverse("students:signup"),
            {
                "first_name": "Alice",
                "last_name": "Smith",
                "email": "Alice@Example.com",
                "phone": "07700900001",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            },
        )
        self.assertRedirects(response, reverse("students:profile_edit"))

        user = User.objects.get(email="alice@example.com")
        self.assertEqual(user.role.name, "student")
        self.assertEqual(user.first_name, "Alice")
        self.assertTrue(hasattr(user, "student"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_signup_rejects_duplicate_email_and_mismatched_passwords(self):
        register_student(
            email="alice@example.com",
            password="StrongPass123!",
            first_name="Alice",
            last_name="Smith",
        )
        response = self.client.post(
            reverse("students:signup"),
            {
                "first_name": "Alice",
                "last_name": "Two",
                "email": "ALICE@example.com",
                "phone": "",
                "password1": "StrongPass123!",
                "password2": "Different123!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
        self.assertContains(response, "do not match")


class StudentProfileTests(TestCase):
    def setUp(self):
        self.student = register_student(
            email="bob@example.com",
            password="StrongPass123!",
            first_name="Bob",
            last_name="Jones",
        )
        self.university = University.objects.create(name="UCL")
        self.period = AcademicPeriod.objects.create(
            name="2026/27",
            start_date=date(2026, 9, 1),
            end_date=date(2027, 6, 30),
        )

    def test_profile_requires_login(self):
        response = self.client.get(reverse("students:profile"))
        self.assertEqual(response.status_code, 302)

    def test_profile_edit_updates_user_and_student_fields(self):
        self.client.force_login(self.student.user)
        response = self.client.post(
            reverse("students:profile_edit"),
            {
                "first_name": "Robert",
                "last_name": "Jones",
                "phone": "07700900002",
                "university": self.university.pk,
                "academic_period": self.period.pk,
                "current_address": "10 Gower Street, London",
                "student_number": "S123456",
                "course": "Computer Science",
                "study_level": "Undergraduate",
                "course_start_date": "2026-09-21",
                "intended_arrival_date": "2026-09-14",
                "emergency_name": "Jane Jones",
                "emergency_phone": "07700900003",
                "emergency_relation": "Mother",
            },
        )
        self.assertRedirects(response, reverse("students:profile"))

        self.student.refresh_from_db()
        self.student.user.refresh_from_db()
        self.assertEqual(self.student.user.first_name, "Robert")
        self.assertEqual(self.student.user.phone, "07700900002")
        self.assertEqual(self.student.university, self.university)
        self.assertEqual(self.student.academic_period, self.period)
        self.assertEqual(self.student.student_number, "S123456")

    def test_non_student_cannot_access_student_profile(self):
        officer_role, _ = Role.objects.get_or_create(name="accommodation_officer")
        officer = User.objects.create_user(
            email="officer@example.com", password="StrongPass123!", role=officer_role
        )
        self.client.force_login(officer)
        response = self.client.get(reverse("students:profile"))
        self.assertEqual(response.status_code, 403)


class GuarantorTests(TestCase):
    def setUp(self):
        self.student = register_student(
            email="carol@example.com",
            password="StrongPass123!",
            first_name="Carol",
            last_name="Lee",
        )
        self.other_student = register_student(
            email="dave@example.com",
            password="StrongPass123!",
            first_name="Dave",
            last_name="Brown",
        )
        self.client.force_login(self.student.user)

    def test_guarantor_crud_and_search(self):
        create_resp = self.client.post(
            reverse("students:guarantor_create"),
            {
                "full_name": "Mary Lee",
                "relationship": "Mother",
                "address": "1 High Street",
                "email": "mary@example.com",
                "phone": "07700900010",
            },
        )
        self.assertRedirects(create_resp, reverse("students:guarantor_list"))
        guarantor = Guarantor.objects.get(student=self.student)

        search_resp = self.client.get(reverse("students:guarantor_list"), {"q": "Mary"})
        self.assertContains(search_resp, "Mary Lee")

        miss_resp = self.client.get(reverse("students:guarantor_list"), {"q": "Zzz"})
        self.assertNotContains(miss_resp, "Mary Lee")

        edit_resp = self.client.post(
            reverse("students:guarantor_edit", args=[guarantor.pk]),
            {
                "full_name": "Mary A. Lee",
                "relationship": "Parent",
                "address": "2 High Street",
                "email": "mary@example.com",
                "phone": "07700900011",
            },
        )
        self.assertRedirects(edit_resp, reverse("students:guarantor_list"))
        guarantor.refresh_from_db()
        self.assertEqual(guarantor.full_name, "Mary A. Lee")

        delete_resp = self.client.post(
            reverse("students:guarantor_delete", args=[guarantor.pk])
        )
        self.assertRedirects(delete_resp, reverse("students:guarantor_list"))
        self.assertFalse(Guarantor.objects.filter(pk=guarantor.pk).exists())

    def test_student_cannot_modify_another_students_guarantor(self):
        other_guarantor = create_guarantor(
            self.other_student,
            full_name="Other Guarantor",
            relationship="Father",
            email="other@example.com",
        )
        response = self.client.get(
            reverse("students:guarantor_edit", args=[other_guarantor.pk])
        )
        self.assertEqual(response.status_code, 404)

        delete_resp = self.client.post(
            reverse("students:guarantor_delete", args=[other_guarantor.pk])
        )
        self.assertEqual(delete_resp.status_code, 404)
        self.assertTrue(Guarantor.objects.filter(pk=other_guarantor.pk).exists())


class StudentDirectoryTests(TestCase):
    def setUp(self):
        self.officer_role, _ = Role.objects.get_or_create(name="accommodation_officer")
        self.officer = User.objects.create_user(
            email="officer@example.com",
            password="StrongPass123!",
            role=self.officer_role,
        )
        self.ucl = University.objects.create(name="UCL")
        self.kcl = University.objects.create(name="KCL")
        self.student_ucl = register_student(
            email="ucl@example.com",
            password="StrongPass123!",
            first_name="Eva",
            last_name="Green",
        )
        self.student_ucl.university = self.ucl
        self.student_ucl.student_number = "UCL001"
        self.student_ucl.save()

        self.student_kcl = register_student(
            email="kcl@example.com",
            password="StrongPass123!",
            first_name="Frank",
            last_name="White",
        )
        self.student_kcl.university = self.kcl
        self.student_kcl.student_number = "KCL001"
        self.student_kcl.save()

    def test_student_forbidden_from_directory(self):
        self.client.force_login(self.student_ucl.user)
        response = self.client.get(reverse("students:student_list"))
        self.assertEqual(response.status_code, 403)

    def test_officer_can_search_and_filter_directory(self):
        self.client.force_login(self.officer)
        response = self.client.get(
            reverse("students:student_list"),
            {"university": self.ucl.pk, "q": "UCL001"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Eva Green")
        self.assertNotContains(response, "Frank White")


class ApplicationAndDocumentTests(TestCase):
    def setUp(self):
        self.student = register_student(
            email="gina@example.com",
            password="StrongPass123!",
            first_name="Gina",
            last_name="Taylor",
        )
        self.officer_role, _ = Role.objects.get_or_create(name="accommodation_officer")
        self.officer = User.objects.create_user(
            email="appofficer@example.com",
            password="StrongPass123!",
            role=self.officer_role,
        )
        self.period = AcademicPeriod.objects.create(
            name="2026/27",
            start_date=date(2026, 9, 1),
            end_date=date(2027, 6, 30),
        )
        self.room_type = AccommodationType.objects.create(name="Studio", capacity=1)
        self.guarantor = create_guarantor(
            self.student,
            full_name="Tom Taylor",
            relationship="Father",
            email="tom@example.com",
        )

    @patch("apps.students.services.default_storage.delete")
    @patch(
        "apps.students.services.default_storage.save",
        return_value="documents/1/audit-failure.pdf",
    )
    @patch("apps.students.services.log_action", side_effect=RuntimeError("audit failed"))
    def test_document_file_is_deleted_when_audit_write_fails(
        self, _log_action, save_file, delete_file
    ):
        with self.assertRaisesRegex(RuntimeError, "audit failed"):
            upload_document(
                self.student,
                uploaded_file=SimpleUploadedFile("identity.pdf", b"identity"),
                doc_type=DocumentType.PASSPORT,
            )

        save_file.assert_called_once()
        delete_file.assert_called_once_with("documents/1/audit-failure.pdf")
        self.assertFalse(Document.objects.filter(student=self.student).exists())

    def test_submit_requires_at_least_one_choice(self):
        app = create_application(
            self.student,
            academic_period=self.period,
            arrival_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        # Complete in every respect except the accommodation choices, so the
        # choice rule is the only thing this test can fail on.
        make_submittable(app, guarantor=self.guarantor)
        with self.assertRaises(ValidationError):
            submit_application(app)

        add_application_choice(app, choice_rank=1, type=self.room_type, borough="Camden")
        submit_application(app)
        app.refresh_from_db()
        self.assertEqual(app.status, ApplicationStatus.SUBMITTED)
        self.assertIsNotNone(app.submitted_at)

    def test_student_application_flow_and_staff_decision(self):
        self.client.force_login(self.student.user)
        create_resp = self.client.post(
            reverse("students:application_create"),
            {
                "academic_period": self.period.pk,
                "arrival_date": "2026-09-15",
                "end_date": "2027-06-15",
                "max_budget": "250.00",
                "preferences": "Quiet floor",
            },
        )
        app = Application.objects.get(student=self.student)
        self.assertRedirects(
            create_resp, reverse("students:application_detail", args=[app.pk])
        )

        self.client.post(
            reverse("students:application_add_choice", args=[app.pk]),
            {
                "choice_rank": 1,
                "type": self.room_type.pk,
                "borough": "Camden",
            },
        )
        self.client.post(
            reverse("students:application_attach_guarantor", args=[app.pk]),
            {"guarantor": self.guarantor.pk},
        )
        for doc_type in (DocumentType.PASSPORT, DocumentType.PROOF_OF_ENROLMENT):
            self.client.post(
                reverse("students:application_upload_document", args=[app.pk]),
                {
                    "doc_type": doc_type,
                    "file": SimpleUploadedFile(f"{doc_type}.txt", b"sample content"),
                },
            )
        self.assertEqual(Document.objects.filter(application=app).count(), 2)
        Document.objects.create(
            student=self.student,
            guarantor=self.guarantor,
            doc_type=DocumentType.GUARANTOR_ID,
            file_path="docs/guarantor-id.pdf",
        )

        self.client.post(reverse("students:application_submit", args=[app.pk]))
        app.refresh_from_db()
        self.assertEqual(app.status, ApplicationStatus.SUBMITTED)

        # Student cannot access staff review page
        self.assertEqual(
            self.client.get(reverse("students:staff_application_list")).status_code,
            403,
        )

        # Officer reviews guarantor, document, and accepts application
        self.client.force_login(self.officer)
        link = ApplicationGuarantor.objects.get(application=app)
        self.client.post(
            reverse("students:staff_review_guarantor", args=[link.pk]),
            {"status": CheckStatus.ACCEPTED, "note": "Verified"},
        )
        link.refresh_from_db()
        self.assertEqual(link.status, CheckStatus.ACCEPTED)

        for doc in Document.objects.filter(application=app):
            self.client.post(
                reverse("students:staff_review_document", args=[doc.pk]),
                {"status": CheckStatus.ACCEPTED},
            )
            doc.refresh_from_db()
            self.assertEqual(doc.status, CheckStatus.ACCEPTED)

        # The transition table has no submitted -> accepted edge: the officer
        # takes the application under review first.
        take_under_review(app, officer=self.officer)
        decide_application(
            app,
            staff_user=self.officer,
            status=ApplicationStatus.ACCEPTED,
            decision_reason="Complete file",
        )
        app.refresh_from_db()
        self.assertEqual(app.status, ApplicationStatus.ACCEPTED)
        self.assertEqual(app.decided_by, self.officer)

    def test_document_upload_is_rejected_after_submission_or_decision(self):
        app = create_application(
            self.student,
            academic_period=self.period,
            arrival_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        add_application_choice(app, choice_rank=1, type=self.room_type)
        make_submittable(app, guarantor=self.guarantor)
        submit_application(app)
        documents_at_submission = Document.objects.filter(application=app).count()
        upload = SimpleUploadedFile("late.txt", b"late document")

        with self.assertRaises(ValidationError):
            upload_document(
                self.student,
                uploaded_file=upload,
                doc_type=DocumentType.OTHER,
                application=app,
            )

        self.client.force_login(self.student.user)
        response = self.client.post(
            reverse("students:application_upload_document", args=[app.pk]),
            {
                "doc_type": DocumentType.OTHER,
                "file": SimpleUploadedFile("late2.txt", b"late document"),
            },
        )
        self.assertRedirects(
            response, reverse("students:application_detail", args=[app.pk])
        )
        self.assertEqual(
            Document.objects.filter(application=app).count(), documents_at_submission
        )

        app.status = ApplicationStatus.ACCEPTED
        app.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            upload_document(
                self.student,
                uploaded_file=SimpleUploadedFile("after-decision.txt", b"evidence"),
                doc_type=DocumentType.OTHER,
                application=app,
            )
        self.assertEqual(
            Document.objects.filter(application=app).count(), documents_at_submission
        )

    def test_staff_cannot_decide_draft_or_withdrawn_application(self):
        app = create_application(
            self.student,
            academic_period=self.period,
            arrival_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        with self.assertRaises(ValidationError):
            decide_application(
                app, staff_user=self.officer, status=ApplicationStatus.ACCEPTED
            )
        app.refresh_from_db()
        self.assertEqual(app.status, ApplicationStatus.DRAFT)
        self.assertIsNone(app.decided_at)

        app.status = ApplicationStatus.WITHDRAWN
        app.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            decide_application(
                app, staff_user=self.officer, status=ApplicationStatus.ACCEPTED
            )
        app.refresh_from_db()
        self.assertEqual(app.status, ApplicationStatus.WITHDRAWN)
        self.assertIsNone(app.decided_at)
