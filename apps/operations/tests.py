"""Schema reconciliation tests for the operations app (task P1-04).

Companion to apps/finance/tests.py. These assert the database behaviour claimed in
docs/schema-finance-operations.md §2: enum check constraints, rating ranges,
deletion policy, and the retention rules for messages and audit entries.

Phase 1 scope only — no triage, assignment or complaint workflow, which is P3-05.
Constraint violations are database-level, so each is wrapped in its own
``transaction.atomic`` block. Run on PostgreSQL, not SQLite.
"""

from unittest import expectedFailure

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.properties.models import (
    Accommodation,
    AccommodationType,
    Building,
    Facility,
    Floor,
    Residence,
    SharedFacility,
)
from apps.students.services import register_student

from .models import (
    AuditLog,
    Complaint,
    ComplaintType,
    Favourite,
    IncidentCategory,
    MaintenanceRequest,
    Message,
    RequestStatus,
    UrgencyLevel,
    WorkOrder,
)


User = get_user_model()


class FavouritePrimaryKeyTests(TestCase):
    def test_user_and_feature_key_form_the_primary_key(self):
        user = get_user_model().objects.create_user(email="student@example.com")
        favourite = Favourite.objects.create(
            user=user, feature_key="maintenance", position=1
        )

        self.assertEqual(favourite.pk, (user.pk, "maintenance"))
        self.assertEqual(Favourite.objects.get(pk=favourite.pk), favourite)


class OperationsFixtureMixin:
    """Residence, room and category graph needed to create requests and complaints."""

    @classmethod
    def setUpTestData(cls):
        cls.student = register_student(
            email="ops_student@example.com",
            password="StrongPass123!",
            first_name="Omar",
            last_name="Reid",
        )
        cls.residence = Residence.objects.create(
            code="OPS1",
            name="Islington Court",
            address="5 Islington Row",
            borough="Islington",
            postcode="N1 1AA",
        )
        building = Building.objects.create(residence=cls.residence, name="Block C")
        cls.floor = Floor.objects.create(building=building, floor_number=3)
        cls.room_type = AccommodationType.objects.create(name="Single", capacity=1)
        cls.room = Accommodation.objects.create(
            code="OPS1-C-301",
            floor=cls.floor,
            type=cls.room_type,
            room_number="301",
            capacity=1,
        )
        cls.category = IncidentCategory.objects.create(name="Plumbing", target_hours=48)
        cls.complaint_type = ComplaintType.objects.create(name="Noise")

    _request_sequence = 0

    def make_request(self, **overrides):
        type(self)._request_sequence += 1
        values = {
            "request_number": f"MR-{type(self)._request_sequence:04d}",
            "student": self.student,
            "residence": self.residence,
            "accommodation": self.room,
            "category": self.category,
            "description": "Tap is leaking.",
            "urgency": UrgencyLevel.MEDIUM,
        }
        values.update(overrides)
        return MaintenanceRequest.objects.create(**values)

    def make_complaint(self, **overrides):
        values = {
            "student": self.student,
            "residence": self.residence,
            "type": self.complaint_type,
            "description": "Corridor noise after midnight.",
        }
        values.update(overrides)
        return Complaint.objects.create(**values)


class MaintenanceRequestConstraintTests(OperationsFixtureMixin, TestCase):
    """SQL uses native enums; the approved mapping uses varchar + CHECK (§6.3)."""

    def test_status_outside_the_enum_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_request(status="archived")

    def test_urgency_outside_the_enum_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_request(urgency="catastrophic")

    def test_every_declared_status_is_accepted(self):
        for status in RequestStatus.values:
            with self.subTest(status=status):
                request = self.make_request(status=status)
                self.assertEqual(request.status, status)

    def test_every_declared_urgency_is_accepted(self):
        for urgency in UrgencyLevel.values:
            with self.subTest(urgency=urgency):
                request = self.make_request(urgency=urgency)
                self.assertEqual(request.urgency, urgency)

    def test_status_defaults_to_new(self):
        self.assertEqual(self.make_request().status, RequestStatus.NEW)

    def test_rating_must_be_between_one_and_five(self):
        for rating in (0, 6):
            with self.subTest(rating=rating):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        self.make_request(rating=rating)

    def test_rating_may_be_null_or_within_range(self):
        self.assertIsNone(self.make_request().rating)
        self.assertEqual(self.make_request(rating=5).rating, 5)

    def test_request_number_is_unique(self):
        self.make_request(request_number="MR-DUP")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_request(request_number="MR-DUP")


class ComplaintConstraintTests(OperationsFixtureMixin, TestCase):
    def test_status_outside_the_enum_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_complaint(status="escalated")

    def test_complaint_reuses_the_maintenance_status_set(self):
        """Documents O-03: 'scheduled' and 'waiting' are accepted for complaints.

        SQL reuses request_status for complaints too, so this mirrors the baseline
        rather than contradicting it. If the team narrows the set for complaints,
        this test should be replaced by one asserting the narrowed values.
        """
        complaint = self.make_complaint(status=RequestStatus.SCHEDULED)
        self.assertEqual(complaint.status, RequestStatus.SCHEDULED)

    def test_rating_must_be_between_one_and_five(self):
        for rating in (0, 6):
            with self.subTest(rating=rating):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        self.make_complaint(rating=rating)


class MaintenanceRequestTargetTests(OperationsFixtureMixin, TestCase):
    """Finding O-01: nothing constrains which location a request points at."""

    def test_request_with_no_location_is_currently_allowed(self):
        """Documents O-01. Should start failing once the constraint is added."""
        request = self.make_request(accommodation=None, shared_facility=None)
        self.assertIsNone(request.accommodation)
        self.assertIsNone(request.shared_facility)

    def test_request_with_both_locations_is_currently_allowed(self):
        """Documents O-01: a request can name a room and a shared facility at once."""
        facility = Facility.objects.create(name="Laundry")
        shared = SharedFacility.objects.create(
            residence=self.residence, facility=facility, name="Laundry room"
        )
        request = self.make_request(accommodation=self.room, shared_facility=shared)
        self.assertIsNotNone(request.accommodation)
        self.assertIsNotNone(request.shared_facility)


class OperationsDeletionPolicyTests(OperationsFixtureMixin, TestCase):
    def test_student_with_requests_is_protected(self):
        self.make_request()
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                self.student.delete()

    def test_category_in_use_is_protected(self):
        self.make_request()
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                self.category.delete()

    def test_accommodation_with_requests_is_protected(self):
        self.make_request()
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                self.room.delete()

    def test_residence_with_requests_is_protected(self):
        # A residence with no buildings, so the request is the only protecting row.
        residence = Residence.objects.create(
            code="OPS2",
            name="Greenwich Point",
            address="9 Greenwich Way",
            borough="Greenwich",
            postcode="SE10 1AA",
        )
        self.make_request(residence=residence, accommodation=None)
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                residence.delete()

    def test_student_with_complaints_is_protected(self):
        self.make_complaint()
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                self.student.delete()

    def test_complaint_type_in_use_is_protected(self):
        self.make_complaint()
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                self.complaint_type.delete()

    def test_deleting_request_cascades_to_work_orders(self):
        """Documents finding O-02: intervention history is erased, not retained."""
        request = self.make_request()
        WorkOrder.objects.create(
            request=request, diagnosis="Worn washer", work_done="Replaced washer"
        )
        request.delete()
        self.assertEqual(WorkOrder.objects.count(), 0)

    def test_technician_removal_keeps_the_work_order(self):
        technician = User.objects.create_user(
            email="tech@example.com", password="StrongPass123!"
        )
        work_order = WorkOrder.objects.create(
            request=self.make_request(), technician=technician
        )
        technician.delete()
        work_order.refresh_from_db()
        self.assertIsNone(work_order.technician)


class FavouriteKeyIntegrityTests(TestCase):
    """Finding O-11: operations_favourite has no primary key in the database.

    Migration 0003 dropped ``unique_favourite_per_user`` and the ``id`` column, then
    emitted ``-- (no-op)`` for the CompositePrimaryKey field, leaving the table with
    no key at all. The test below is the behaviour the SQL baseline requires, so it
    is marked as an expected failure until a migration restores the constraint.

    When that migration lands this test will report an unexpected success, which the
    runner treats as a failure: remove the decorator at that point.
    """

    @expectedFailure
    def test_duplicate_feature_key_for_one_user_is_rejected(self):
        user = User.objects.create_user(
            email="favourite_owner@example.com", password="StrongPass123!"
        )
        Favourite.objects.create(user=user, feature_key="maintenance", position=1)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Favourite.objects.create(
                    user=user, feature_key="maintenance", position=2
                )

    def test_deleting_a_user_removes_their_favourites(self):
        user = User.objects.create_user(
            email="favourite_cascade@example.com", password="StrongPass123!"
        )
        Favourite.objects.create(user=user, feature_key="availability", position=1)
        user.delete()
        self.assertEqual(Favourite.objects.count(), 0)


class MessagingAndAuditRetentionTests(TestCase):
    """§2.5 and §2.7: who survives a user deletion, and who does not."""

    @classmethod
    def setUpTestData(cls):
        cls.sender = User.objects.create_user(
            email="ops_sender@example.com", password="StrongPass123!"
        )
        cls.recipient = User.objects.create_user(
            email="ops_recipient@example.com", password="StrongPass123!"
        )

    def test_deleting_the_sender_keeps_the_message_as_a_system_message(self):
        message = Message.objects.create(
            sender=self.sender, recipient=self.recipient, body="Your rent is due."
        )
        self.sender.delete()
        message.refresh_from_db()
        self.assertIsNone(message.sender)

    def test_deleting_the_recipient_removes_the_message(self):
        Message.objects.create(
            sender=self.sender, recipient=self.recipient, body="Your rent is due."
        )
        self.recipient.delete()
        self.assertEqual(Message.objects.count(), 0)

    def test_audit_entries_survive_deletion_of_the_actor(self):
        entry = AuditLog.objects.create(
            user=self.sender,
            action="payment_recorded",
            entity="finance.Payment",
            entity_id=1,
            details={"amount": "250.00"},
        )
        self.sender.delete()
        entry.refresh_from_db()
        self.assertIsNone(entry.user)
        self.assertEqual(entry.action, "payment_recorded")
        self.assertEqual(entry.details, {"amount": "250.00"})

    def test_audit_entity_reference_is_untyped_and_survives_its_object(self):
        """entity/entity_id is a generic reference with no FK, by design."""
        entry = AuditLog.objects.create(
            action="request_closed", entity="operations.MaintenanceRequest", entity_id=99
        )
        self.assertEqual(entry.entity_id, 99)
        self.assertIsNone(entry.user)
