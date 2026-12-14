from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role
from apps.properties.models import AccommodationType

from .models import (
    AcademicPeriod,
    Application,
    ApplicationGuarantor,
    ApplicationStatus,
    CheckStatus,
    Document,
    Guarantor,
    University,
)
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

    def test_submit_requires_at_least_one_choice(self):
        app = create_application(
            self.student,
            academic_period=self.period,
            arrival_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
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
        upload = SimpleUploadedFile("passport.txt", b"sample passport content")
        self.client.post(
            reverse("students:application_upload_document", args=[app.pk]),
            {"doc_type": "Passport", "file": upload},
        )
        self.assertTrue(Document.objects.filter(application=app).exists())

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

        doc = Document.objects.get(application=app)
        self.client.post(
            reverse("students:staff_review_document", args=[doc.pk]),
            {"status": CheckStatus.ACCEPTED},
        )
        doc.refresh_from_db()
        self.assertEqual(doc.status, CheckStatus.ACCEPTED)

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
        submit_application(app)
        upload = SimpleUploadedFile("late.txt", b"late document")

        with self.assertRaises(ValidationError):
            upload_document(
                self.student,
                uploaded_file=upload,
                doc_type="Late evidence",
                application=app,
            )

        self.client.force_login(self.student.user)
        response = self.client.post(
            reverse("students:application_upload_document", args=[app.pk]),
            {
                "doc_type": "Late evidence",
                "file": SimpleUploadedFile("late2.txt", b"late document"),
            },
        )
        self.assertRedirects(
            response, reverse("students:application_detail", args=[app.pk])
        )
        self.assertFalse(Document.objects.filter(application=app).exists())

        app.status = ApplicationStatus.ACCEPTED
        app.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            upload_document(
                self.student,
                uploaded_file=SimpleUploadedFile("after-decision.txt", b"evidence"),
                doc_type="Post-decision evidence",
                application=app,
            )
        self.assertFalse(Document.objects.filter(application=app).exists())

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
