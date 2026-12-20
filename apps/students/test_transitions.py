"""Task P3-03: the application transition table.

`APPLICATION_TRANSITIONS` is the published table from section 6 of
docs/students-validation.md. These tests drive every one of the 64 ordered
status pairs through `transition_application` and assert that exactly the
pairs in the table are accepted.
"""

from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.urls import reverse
from unittest.mock import patch

from apps.accounts.models import Role
from apps.bookings.models import Booking, BookingStatus
from apps.properties.models import (
    Accommodation,
    AccommodationType,
    Building,
    Floor,
    Residence,
)

from .models import AcademicPeriod, Application, ApplicationStatus
from .services import (
    APPLICATION_TRANSITIONS,
    REASON_REQUIRED_STATUSES,
    add_application_choice,
    allowed_transitions,
    create_application,
    create_guarantor,
    register_student,
    transition_application,
)
from .test_support import make_acceptable, make_submittable

User = get_user_model()


class TransitionTableShapeTests(TestCase):
    """The table itself, before any application exists."""

    def test_every_status_has_a_row(self):
        self.assertEqual(
            set(APPLICATION_TRANSITIONS), set(ApplicationStatus.values)
        )

    def test_every_target_is_a_real_status(self):
        for source, targets in APPLICATION_TRANSITIONS.items():
            for target in targets:
                self.assertIn(target, ApplicationStatus.values, msg=source)

    def test_no_status_transitions_to_itself(self):
        for source, targets in APPLICATION_TRANSITIONS.items():
            self.assertNotIn(source, targets)

    def test_rejected_and_withdrawn_are_final(self):
        self.assertEqual(APPLICATION_TRANSITIONS[ApplicationStatus.REJECTED], ())
        self.assertEqual(APPLICATION_TRANSITIONS[ApplicationStatus.WITHDRAWN], ())

    def test_withdrawn_is_reachable_from_every_live_status(self):
        live = set(ApplicationStatus.values) - {
            ApplicationStatus.REJECTED,
            ApplicationStatus.WITHDRAWN,
        }
        for status in live:
            self.assertIn(
                ApplicationStatus.WITHDRAWN,
                APPLICATION_TRANSITIONS[status],
                msg=f"a student must always be able to withdraw from {status}",
            )

    def test_a_submitted_application_cannot_be_decided_without_a_review(self):
        # The pipeline reports in P4-02 depend on "nobody looked at it" and
        # "someone looked at it" being different states.
        for decision in (
            ApplicationStatus.ACCEPTED,
            ApplicationStatus.REJECTED,
            ApplicationStatus.WAIT_LISTED,
        ):
            self.assertNotIn(
                decision, APPLICATION_TRANSITIONS[ApplicationStatus.SUBMITTED]
            )


class TransitionBaseTests(TestCase):
    """A complete application that can be forced into any starting status."""

    def setUp(self):
        self.student = register_student(
            email="transitions@example.com",
            password="StrongPass123!",
            first_name="Tara",
            last_name="Nunes",
        )
        officer_role, _ = Role.objects.get_or_create(name="accommodation_officer")
        self.officer = User.objects.create_user(
            email="transition-officer@example.com",
            password="StrongPass123!",
            role=officer_role,
        )
        self.period = AcademicPeriod.objects.create(
            name="2026/27", start_date=date(2026, 9, 1), end_date=date(2027, 6, 30)
        )
        self.room_type = AccommodationType.objects.create(name="Studio", capacity=1)
        self.guarantor = create_guarantor(self.student, full_name="Nina Nunes")

    def make_complete_application(self):
        application = create_application(
            self.student,
            academic_period=self.period,
            arrival_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        add_application_choice(application, choice_rank=1, type=self.room_type)
        make_submittable(application, guarantor=self.guarantor)
        make_acceptable(application, officer=self.officer)
        return application

    def force_status(self, application, status):
        """Set the status without going through the service under test."""
        Application.objects.filter(pk=application.pk).update(status=status)
        application.refresh_from_db()
        return application


class TransitionMatrixTests(TransitionBaseTests):
    def test_every_status_pair_matches_the_table(self):
        for source in ApplicationStatus.values:
            application = self.make_complete_application()
            permitted = APPLICATION_TRANSITIONS[source]
            for target in ApplicationStatus.values:
                with self.subTest(source=source, target=target):
                    self.force_status(application, source)
                    reason = (
                        "Recorded for the audit trail."
                        if target in REASON_REQUIRED_STATUSES
                        else ""
                    )
                    if target in permitted:
                        transition_application(
                            application,
                            target_status=target,
                            actor=self.officer,
                            reason=reason,
                        )
                        application.refresh_from_db()
                        self.assertEqual(application.status, target)
                    else:
                        with self.assertRaises(ValidationError):
                            transition_application(
                                application,
                                target_status=target,
                                actor=self.officer,
                                reason=reason,
                            )
                        application.refresh_from_db()
                        self.assertEqual(application.status, source)

    def test_allowed_transitions_reports_the_row_for_the_current_status(self):
        application = self.make_complete_application()
        for status in ApplicationStatus.values:
            self.force_status(application, status)
            self.assertEqual(
                allowed_transitions(application), APPLICATION_TRANSITIONS[status]
            )

    def test_a_status_outside_the_enum_is_refused(self):
        application = self.make_complete_application()
        with self.assertRaises(ValidationError):
            transition_application(
                application, target_status="approved", actor=self.officer
            )
        application.refresh_from_db()
        self.assertEqual(application.status, ApplicationStatus.DRAFT)


class TransitionFieldRuleTests(TransitionBaseTests):
    """Section 6, "field rules per status"."""

    def test_submitting_stamps_submitted_at(self):
        application = self.make_complete_application()
        self.assertIsNone(application.submitted_at)
        transition_application(
            application,
            target_status=ApplicationStatus.SUBMITTED,
            actor=self.student.user,
        )
        application.refresh_from_db()
        self.assertIsNotNone(application.submitted_at)

    def test_a_decision_records_who_made_it_and_when(self):
        for decision in (
            ApplicationStatus.ACCEPTED,
            ApplicationStatus.REJECTED,
            ApplicationStatus.WAIT_LISTED,
        ):
            with self.subTest(decision=decision):
                application = self.make_complete_application()
                self.force_status(application, ApplicationStatus.UNDER_REVIEW)
                transition_application(
                    application,
                    target_status=decision,
                    actor=self.officer,
                    reason="Decided.",
                )
                application.refresh_from_db()
                self.assertEqual(application.decided_by, self.officer)
                self.assertIsNotNone(application.decided_at)

    def test_a_withdrawal_is_not_a_decision(self):
        application = self.make_complete_application()
        transition_application(
            application,
            target_status=ApplicationStatus.WITHDRAWN,
            actor=self.student.user,
        )
        application.refresh_from_db()
        self.assertIsNone(application.decided_by)
        self.assertIsNone(application.decided_at)

    def test_rejection_and_incompleteness_both_require_a_reason(self):
        for status in REASON_REQUIRED_STATUSES:
            with self.subTest(status=status):
                application = self.make_complete_application()
                self.force_status(application, ApplicationStatus.UNDER_REVIEW)
                with self.assertRaises(ValidationError):
                    transition_application(
                        application, target_status=status, actor=self.officer
                    )
                application.refresh_from_db()
                self.assertEqual(application.status, ApplicationStatus.UNDER_REVIEW)

    def test_a_reason_of_only_whitespace_is_no_reason(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.UNDER_REVIEW)
        with self.assertRaises(ValidationError):
            transition_application(
                application,
                target_status=ApplicationStatus.REJECTED,
                actor=self.officer,
                reason="   \n  ",
            )

    def test_the_reason_is_stored_trimmed(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.UNDER_REVIEW)
        transition_application(
            application,
            target_status=ApplicationStatus.REJECTED,
            actor=self.officer,
            reason="  No guarantor in the UK.  ",
        )
        application.refresh_from_db()
        self.assertEqual(application.decision_reason, "No guarantor in the UK.")

    def test_the_callers_instance_is_updated_not_just_the_database(self):
        # A service that only writes the locked copy leaves the caller holding
        # a stale object, which is how a deposit once read as unreceived.
        application = self.make_complete_application()
        transition_application(
            application,
            target_status=ApplicationStatus.SUBMITTED,
            actor=self.student.user,
        )
        self.assertEqual(application.status, ApplicationStatus.SUBMITTED)
        self.assertIsNotNone(application.submitted_at)


class TransitionActorTests(TransitionBaseTests):
    def setUp(self):
        super().setUp()
        self.other_student = register_student(
            email="other-transitions@example.com",
            password="StrongPass123!",
            first_name="Omar",
            last_name="Other",
        )

    def test_a_student_cannot_decide_their_own_application(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.UNDER_REVIEW)
        with self.assertRaises(ValidationError):
            transition_application(
                application,
                target_status=ApplicationStatus.ACCEPTED,
                actor=self.student.user,
            )
        application.refresh_from_db()
        self.assertEqual(application.status, ApplicationStatus.UNDER_REVIEW)

    def test_a_student_cannot_withdraw_someone_elses_application(self):
        application = self.make_complete_application()
        with self.assertRaises(ValidationError):
            transition_application(
                application,
                target_status=ApplicationStatus.WITHDRAWN,
                actor=self.other_student.user,
            )
        application.refresh_from_db()
        self.assertEqual(application.status, ApplicationStatus.DRAFT)

    def test_a_student_can_submit_and_withdraw_their_own_application(self):
        application = self.make_complete_application()
        transition_application(
            application,
            target_status=ApplicationStatus.SUBMITTED,
            actor=self.student.user,
        )
        transition_application(
            application,
            target_status=ApplicationStatus.WITHDRAWN,
            actor=self.student.user,
        )
        application.refresh_from_db()
        self.assertEqual(application.status, ApplicationStatus.WITHDRAWN)

    def test_a_transition_must_name_an_actor(self):
        application = self.make_complete_application()
        with self.assertRaises(ValidationError):
            transition_application(
                application,
                target_status=ApplicationStatus.SUBMITTED,
                actor=None,
            )


class WithdrawalGuardTests(TransitionBaseTests):
    def setUp(self):
        super().setUp()
        residence = Residence.objects.create(
            code="TRANS-RES",
            name="Transition Hall",
            address="1 Transition Way",
            borough="Camden",
            postcode="NW1 1AA",
        )
        building = Building.objects.create(residence=residence, name="Block A")
        floor = Floor.objects.create(building=building, floor_number=1)
        self.accommodation = Accommodation.objects.create(
            code="TRANS-A-101",
            floor=floor,
            type=self.room_type,
            room_number="101",
            capacity=1,
        )

    def test_an_accepted_application_with_a_confirmed_booking_cannot_be_withdrawn(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.ACCEPTED)
        Booking.objects.create(
            application=application,
            student=self.student,
            accommodation=self.accommodation,
            start_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
            status=BookingStatus.CONFIRMED,
        )
        with self.assertRaises(ValidationError):
            transition_application(
                application,
                target_status=ApplicationStatus.WITHDRAWN,
                actor=self.student.user,
            )
        application.refresh_from_db()
        self.assertEqual(application.status, ApplicationStatus.ACCEPTED)


class StatusPageTests(TransitionBaseTests):
    """The pages must offer only what the table allows."""

    def test_the_student_page_shows_the_completeness_checklist(self):
        application = self.make_complete_application()
        self.client.force_login(self.student.user)
        response = self.client.get(
            reverse("students:application_detail", args=[application.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Before You Submit")
        self.assertTrue(response.context["can_submit"])
        self.assertTrue(all(item["satisfied"] for item in response.context["checklist"]))

    def test_an_incomplete_file_cannot_be_submitted_from_the_page(self):
        application = create_application(
            self.student,
            academic_period=self.period,
            arrival_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        self.client.force_login(self.student.user)
        response = self.client.post(
            reverse("students:application_submit", args=[application.pk]),
            follow=True,
        )
        application.refresh_from_db()
        self.assertEqual(application.status, ApplicationStatus.DRAFT)
        # Every unmet rule is reported, not just the first one.
        errors = [str(m) for m in response.context["messages"]]
        self.assertGreater(len(errors), 1)

    def test_the_staff_page_does_not_offer_an_illegal_decision(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.SUBMITTED)
        self.client.force_login(self.officer)
        response = self.client.get(
            reverse("students:staff_application_detail", args=[application.pk])
        )
        offered = [
            value for value, _ in response.context["decision_form"].fields["status"].choices
        ]
        self.assertIn(ApplicationStatus.UNDER_REVIEW, offered)
        self.assertNotIn(ApplicationStatus.ACCEPTED, offered)

    def test_the_staff_page_offers_the_decisions_after_a_review_has_started(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.UNDER_REVIEW)
        self.client.force_login(self.officer)
        response = self.client.get(
            reverse("students:staff_application_detail", args=[application.pk])
        )
        offered = [
            value for value, _ in response.context["decision_form"].fields["status"].choices
        ]
        self.assertIn(ApplicationStatus.ACCEPTED, offered)
        self.assertIn(ApplicationStatus.REJECTED, offered)

    def test_a_final_application_offers_no_decision_at_all(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.REJECTED)
        self.client.force_login(self.officer)
        response = self.client.get(
            reverse("students:staff_application_detail", args=[application.pk])
        )
        self.assertEqual(
            list(response.context["decision_form"].fields["status"].choices), []
        )
        self.assertContains(response, "cannot change status")

    def test_posting_an_illegal_decision_is_refused_by_the_form(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.SUBMITTED)
        self.client.force_login(self.officer)
        self.client.post(
            reverse("students:staff_application_detail", args=[application.pk]),
            {"status": ApplicationStatus.ACCEPTED, "decision_reason": "", "officer_notes": ""},
        )
        application.refresh_from_db()
        self.assertEqual(application.status, ApplicationStatus.SUBMITTED)

    def test_the_staff_page_shows_the_acceptance_checklist(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.UNDER_REVIEW)
        self.client.force_login(self.officer)
        response = self.client.get(
            reverse("students:staff_application_detail", args=[application.pk])
        )
        codes = {item["code"] for item in response.context["checklist"]}
        self.assertIn("required_documents_accepted", codes)


class TransitionSideEffectTests(TransitionBaseTests):
    def test_the_student_is_notified_of_the_status_that_was_saved(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.UNDER_REVIEW)
        with patch("apps.students.services.notify") as notify:
            with self.captureOnCommitCallbacks(execute=True):
                transition_application(
                    application,
                    target_status=ApplicationStatus.WAIT_LISTED,
                    actor=self.officer,
                )
        notify.assert_called_once()
        recipient, subject, body = notify.call_args.args
        self.assertEqual(recipient, self.student.user)
        self.assertIn(str(application.pk), subject)
        self.assertIn("Wait-listed", body)

    def test_a_refused_transition_notifies_nobody(self):
        application = self.make_complete_application()
        with patch("apps.students.services.notify") as notify:
            with self.captureOnCommitCallbacks(execute=True):
                with self.assertRaises(ValidationError):
                    transition_application(
                        application,
                        target_status=ApplicationStatus.ACCEPTED,
                        actor=self.officer,
                    )
        notify.assert_not_called()

    def test_the_rejection_reason_reaches_the_student(self):
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.UNDER_REVIEW)
        with patch("apps.students.services.notify") as notify:
            with self.captureOnCommitCallbacks(execute=True):
                transition_application(
                    application,
                    target_status=ApplicationStatus.REJECTED,
                    actor=self.officer,
                    reason="No proof of funds.",
                )
        _, _, body = notify.call_args.args
        self.assertIn("No proof of funds.", body)

    def test_the_transition_is_audited(self):
        application = self.make_complete_application()
        with patch("apps.students.services.log_action") as log_action:
            transition_application(
                application,
                target_status=ApplicationStatus.SUBMITTED,
                actor=self.student.user,
            )
        log_action.assert_called_once()
        actor, action, obj = log_action.call_args.args
        self.assertEqual(actor, self.student.user)
        self.assertEqual(action, "application_submitted")
        self.assertEqual(obj.pk, application.pk)

    def test_the_application_row_is_locked_before_it_is_judged(self):
        # Two officers deciding at the same moment must be serialised, so the
        # second one is judged against the status the first one saved.
        application = self.make_complete_application()
        self.force_status(application, ApplicationStatus.UNDER_REVIEW)
        with CaptureQueriesContext(connection) as queries:
            transition_application(
                application,
                target_status=ApplicationStatus.WAIT_LISTED,
                actor=self.officer,
            )
        selects = [q["sql"] for q in queries if "FOR UPDATE" in q["sql"]]
        self.assertTrue(selects, "the application row was not locked")
        self.assertIn("students_application", selects[0])
