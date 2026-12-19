
import itertools
from datetime import date

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.properties.models import AccommodationType, Residence

from .models import (
    AcademicPeriod,
    Application,
    ApplicationChoice,
    ApplicationGuarantor,
    ApplicationStatus,
    CheckStatus,
    Document,
    Guarantor,
    Student,
    University,
)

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
            student=student, doc_type="admission letter", file_path="docs/a.pdf"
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
        Document.objects.create(student=student, doc_type="ID", file_path="docs/id.pdf")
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
            doc_type="admission letter",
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
            student=student, guarantor=guarantor, doc_type="payslip", file_path="docs/p.pdf"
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
