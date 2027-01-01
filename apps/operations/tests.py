"""Schema reconciliation and workflow tests for the operations app (P1-04, P2-04, P3-05).

Companion to apps/finance/tests.py. Asserts the database behaviour claimed in
docs/schema-finance-operations.md §2 (enum check constraints, rating ranges,
deletion policy, message/audit retention), P2-04 CRUD/permissions/filters, and
P3-05 lifecycle transitions, audit logging, and property availability sync.

Constraint violations are database-level, so each is wrapped in its own
``transaction.atomic`` block. Run on PostgreSQL, not SQLite.
"""

from datetime import date, datetime, timedelta, timezone as dt_timezone

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.properties.models import (
    Accommodation,
    AccommodationType,
    Building,
    Facility,
    Floor,
    Residence,
    SharedFacility,
    Unavailability,
)
from apps.properties.services import is_available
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
from .forms import ComplaintResponseForm
from .services import (
    create_work_order,
    respond_to_complaint,
    triage_maintenance_request,
    update_work_order,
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
    """Regression cover for finding O-11.

    Migration 0003 left the table with no key at all; migration 0005 restored the
    composite primary key, so this now asserts live behaviour rather than an
    expected failure.
    """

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


# =========================================================================== #
# Task P2-04 — CRUD, permissions and filters
# =========================================================================== #


class OperationsViewFixtureMixin(OperationsFixtureMixin):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # Seed through the real command rather than inventing names: if the roles
        # the views check ever drift from `seed_roles`, these lookups fail loudly.
        call_command("seed_roles")
        cls.manager_role = Role.objects.get(name="residence_manager")
        cls.manager = User.objects.create_user(
            email="res_manager@example.com",
            password="StrongPass123!",
            role=cls.manager_role,
        )
        cls.technician_role = Role.objects.get(name="maintenance")
        cls.technician = User.objects.create_user(
            email="plumber@example.com",
            password="StrongPass123!",
            role=cls.technician_role,
        )
        cls.finance_role = Role.objects.get(name="finance")
        cls.finance_officer = User.objects.create_user(
            email="ops_finance@example.com",
            password="StrongPass123!",
            role=cls.finance_role,
        )
        cls.facility = Facility.objects.create(name="Study room")
        cls.shared = SharedFacility.objects.create(
            residence=cls.residence, facility=cls.facility, name="Second floor study"
        )


class StudentRequestTests(OperationsViewFixtureMixin, TestCase):
    def setUp(self):
        self.client.force_login(self.student.user)

    def _payload(self, **overrides):
        payload = {
            "residence": self.residence.pk,
            "accommodation": self.room.pk,
            "shared_facility": "",
            "category": self.category.pk,
            "description": "The radiator is cold.",
            "urgency": UrgencyLevel.HIGH,
            "photo_path": "",
        }
        payload.update(overrides)
        return payload

    def test_student_reports_a_problem_and_gets_a_request_number(self):
        response = self.client.post(
            reverse("operations:request_create"), self._payload()
        )
        self.assertRedirects(response, reverse("operations:my_requests"))
        created = MaintenanceRequest.objects.get()
        self.assertEqual(created.student, self.student)
        self.assertTrue(created.request_number.startswith("MR-"))
        self.assertEqual(created.status, RequestStatus.NEW)
        audit = AuditLog.objects.get(
            action="maintenance_request_created",
            entity="operations.maintenancerequest",
            entity_id=created.pk,
        )
        self.assertEqual(audit.user, self.student.user)
        self.assertIsNotNone(audit.created_at)

    def test_request_must_name_exactly_one_location(self):
        """Mitigation for finding O-01 while the database constraint is pending."""
        neither = self.client.post(
            reverse("operations:request_create"),
            self._payload(accommodation="", shared_facility=""),
        )
        self.assertContains(neither, "Say where the problem is")

        both = self.client.post(
            reverse("operations:request_create"),
            self._payload(shared_facility=self.shared.pk),
        )
        self.assertContains(both, "not both")
        self.assertEqual(MaintenanceRequest.objects.count(), 0)

    def test_location_must_belong_to_the_chosen_residence(self):
        other_residence = Residence.objects.create(
            code="OPS9",
            name="Tower Hamlets House",
            address="1 Tower Way",
            borough="Tower Hamlets",
            postcode="E1 1AA",
        )
        response = self.client.post(
            reverse("operations:request_create"),
            self._payload(residence=other_residence.pk),
        )
        self.assertContains(response, "not in the selected residence")
        self.assertEqual(MaintenanceRequest.objects.count(), 0)

    def test_students_only_see_their_own_requests(self):
        mine = self.make_request(request_number="MR-MINE")
        other_student = register_student(
            email="ops_other@example.com",
            password="StrongPass123!",
            first_name="Lena",
            last_name="Fox",
        )
        self.make_request(request_number="MR-THEIRS", student=other_student)

        page = self.client.get(reverse("operations:my_requests"))
        self.assertContains(page, "MR-MINE")
        self.assertNotContains(page, "MR-THEIRS")

        self.assertEqual(
            self.client.get(
                reverse("operations:my_request_detail", args=[mine.pk])
            ).status_code,
            200,
        )

    def test_student_cannot_open_another_students_request(self):
        other_student = register_student(
            email="ops_other2@example.com",
            password="StrongPass123!",
            first_name="Sam",
            last_name="Ali",
        )
        theirs = self.make_request(student=other_student)
        self.assertEqual(
            self.client.get(
                reverse("operations:my_request_detail", args=[theirs.pk])
            ).status_code,
            404,
        )


class StaffRequestTests(OperationsViewFixtureMixin, TestCase):
    def setUp(self):
        self.client.force_login(self.manager)

    def test_triage_updates_category_urgency_and_status(self):
        maintenance_request = self.make_request()
        self.client.post(
            reverse("operations:request_triage", args=[maintenance_request.pk]),
            {
                "category": self.category.pk,
                "urgency": UrgencyLevel.EMERGENCY,
                "status": RequestStatus.SCHEDULED,
                "description": maintenance_request.description,
            },
        )
        maintenance_request.refresh_from_db()
        self.assertEqual(maintenance_request.urgency, UrgencyLevel.EMERGENCY)
        self.assertEqual(maintenance_request.status, RequestStatus.SCHEDULED)

    def test_marking_resolved_stamps_the_resolution_time(self):
        maintenance_request = self.make_request(status=RequestStatus.IN_PROGRESS)
        self.client.post(
            reverse("operations:request_triage", args=[maintenance_request.pk]),
            {
                "category": self.category.pk,
                "urgency": maintenance_request.urgency,
                "status": RequestStatus.RESOLVED,
                "description": maintenance_request.description,
            },
        )
        maintenance_request.refresh_from_db()
        self.assertIsNotNone(maintenance_request.resolved_at)

    def test_work_order_can_be_raised_and_edited(self):
        maintenance_request = self.make_request()
        self.client.post(
            reverse("operations:work_order_create", args=[maintenance_request.pk]),
            {
                "technician": self.technician.pk,
                "external_provider": "",
                "scheduled_at": "",
                "diagnosis": "Air in the system",
                "work_done": "",
                "duration_minutes": "",
                "observations": "",
            },
        )
        work_order = maintenance_request.work_orders.get()
        self.assertEqual(work_order.technician, self.technician)

        self.client.post(
            reverse(
                "operations:work_order_edit",
                args=[maintenance_request.pk, work_order.pk],
            ),
            {
                "technician": self.technician.pk,
                "external_provider": "",
                "scheduled_at": "",
                "diagnosis": "Air in the system",
                "work_done": "Bled the radiator",
                "duration_minutes": "30",
                "observations": "",
            },
        )
        work_order.refresh_from_db()
        self.assertEqual(work_order.work_done, "Bled the radiator")
        self.assertEqual(work_order.duration_minutes, 30)

    def test_work_cannot_go_to_a_technician_and_a_provider_at_once(self):
        maintenance_request = self.make_request()
        response = self.client.post(
            reverse("operations:work_order_create", args=[maintenance_request.pk]),
            {
                "technician": self.technician.pk,
                "external_provider": "Acme Plumbing",
                "scheduled_at": "",
                "diagnosis": "",
                "work_done": "",
                "duration_minutes": "",
                "observations": "",
            },
        )
        self.assertContains(response, "Assign exactly one")
        self.assertEqual(maintenance_request.work_orders.count(), 0)

    def test_work_order_edit_rejects_an_unrelated_request(self):
        first = self.make_request()
        second = self.make_request()
        work_order = WorkOrder.objects.create(request=first)
        self.assertEqual(
            self.client.get(
                reverse(
                    "operations:work_order_edit", args=[second.pk, work_order.pk]
                )
            ).status_code,
            404,
        )


class RequestFilterTests(OperationsViewFixtureMixin, TestCase):
    def setUp(self):
        self.client.force_login(self.manager)
        self.url = reverse("operations:request_list")

    def test_filters_by_urgency_status_and_category(self):
        self.make_request(request_number="MR-LOW", urgency=UrgencyLevel.LOW)
        self.make_request(
            request_number="MR-EMERGENCY", urgency=UrgencyLevel.EMERGENCY
        )

        page = self.client.get(self.url, {"urgency": UrgencyLevel.EMERGENCY})
        self.assertContains(page, "MR-EMERGENCY")
        self.assertNotContains(page, "MR-LOW")

        self.make_request(request_number="MR-CLOSED", status=RequestStatus.CLOSED)
        closed = self.client.get(self.url, {"status": RequestStatus.CLOSED})
        self.assertContains(closed, "MR-CLOSED")
        self.assertNotContains(closed, "MR-LOW")

        other_category = IncidentCategory.objects.create(
            name="Electrical", target_hours=24
        )
        self.make_request(request_number="MR-ELEC", category=other_category)
        electrical = self.client.get(self.url, {"category": other_category.pk})
        self.assertContains(electrical, "MR-ELEC")
        self.assertNotContains(electrical, "MR-LOW")

    def test_open_and_unassigned_states(self):
        open_request = self.make_request(request_number="MR-OPEN")
        self.make_request(request_number="MR-DONE", status=RequestStatus.CLOSED)
        assigned = self.make_request(request_number="MR-ASSIGNED")
        WorkOrder.objects.create(request=assigned, technician=self.technician)

        open_page = self.client.get(self.url, {"state": "open"})
        self.assertContains(open_page, "MR-OPEN")
        self.assertNotContains(open_page, "MR-DONE")

        unassigned = self.client.get(self.url, {"state": "unassigned"})
        self.assertContains(unassigned, "MR-OPEN")
        self.assertNotContains(unassigned, "MR-ASSIGNED")

        by_technician = self.client.get(self.url, {"technician": self.technician.pk})
        self.assertContains(by_technician, "MR-ASSIGNED")
        self.assertNotContains(by_technician, "MR-OPEN")
        self.assertTrue(open_request.pk)

    def test_overdue_state_uses_the_category_target_hours(self):
        """Finding O-06: the deadline is created_at + IncidentCategory.target_hours."""
        fresh = self.make_request(request_number="MR-FRESH")
        stale = self.make_request(request_number="MR-STALE")
        # target_hours is 48 on the fixture category.
        MaintenanceRequest.objects.filter(pk=stale.pk).update(
            created_at=timezone.now() - timedelta(hours=72)
        )

        page = self.client.get(self.url, {"state": "overdue"})
        self.assertContains(page, "MR-STALE")
        self.assertNotContains(page, "MR-FRESH")
        self.assertTrue(fresh.pk)

    def test_search_matches_number_student_and_room(self):
        self.make_request(request_number="MR-FINDME")
        self.assertContains(self.client.get(self.url, {"q": "FINDME"}), "MR-FINDME")
        self.assertContains(self.client.get(self.url, {"q": "Omar"}), "MR-FINDME")
        self.assertContains(
            self.client.get(self.url, {"q": "OPS1-C-301"}), "MR-FINDME"
        )
        self.assertNotContains(self.client.get(self.url, {"q": "zzz"}), "MR-FINDME")


class OperationsReportTests(OperationsViewFixtureMixin, TestCase):
    def test_report_summarizes_overdue_requests_work_orders_and_complaints(self):
        stale = self.make_request(request_number="MR-REPORT-STALE")
        MaintenanceRequest.objects.filter(pk=stale.pk).update(
            created_at=timezone.now() - timedelta(days=4)
        )
        fresh = self.make_request(request_number="MR-REPORT-FRESH")
        WorkOrder.objects.create(
            request=stale,
            technician=self.technician,
            scheduled_at=timezone.now() - timedelta(days=1),
        )
        self.make_complaint()
        closed = self.make_complaint(description="Resolved issue")
        closed.status = RequestStatus.CLOSED
        closed.save(update_fields=["status"])

        self.client.force_login(self.manager)
        response = self.client.get(reverse("operations:report"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["requests"]["open_count"], 2)
        self.assertEqual(response.context["requests"]["overdue_count"], 1)
        self.assertEqual(response.context["work_orders"]["open_count"], 1)
        self.assertEqual(response.context["work_orders"]["overdue_count"], 1)
        self.assertEqual(response.context["complaints"]["total_count"], 2)
        self.assertEqual(response.context["complaints"]["open_count"], 1)
        self.assertContains(response, "MR-REPORT-STALE")
        self.assertNotContains(response, "MR-REPORT-FRESH")
        self.assertContains(response, "Corridor noise after midnight")
        self.assertTrue(fresh.pk)

    def test_technician_gets_maintenance_data_without_complaint_data(self):
        self.make_complaint()
        self.client.force_login(self.technician)
        response = self.client.get(reverse("operations:report"))
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["complaints"])
        self.assertNotContains(response, "Complaints")

    def test_finance_staff_cannot_access_operations_report(self):
        self.client.force_login(self.finance_officer)
        response = self.client.get(reverse("operations:report"))
        self.assertEqual(response.status_code, 403)


class ComplaintViewTests(OperationsViewFixtureMixin, TestCase):
    def test_student_raises_a_complaint(self):
        self.client.force_login(self.student.user)
        response = self.client.post(
            reverse("operations:complaint_create"),
            {
                "residence": self.residence.pk,
                "type": self.complaint_type.pk,
                "description": "Noise from the corridor every night.",
            },
        )
        self.assertRedirects(response, reverse("operations:my_complaints"))
        complaint = Complaint.objects.get()
        self.assertEqual(complaint.student, self.student)
        self.assertEqual(complaint.status, RequestStatus.NEW)

    def test_students_only_see_their_own_complaints(self):
        self.make_complaint(description="Mine about the lift")
        other_student = register_student(
            email="ops_complainer@example.com",
            password="StrongPass123!",
            first_name="Ruth",
            last_name="Vance",
        )
        self.make_complaint(
            student=other_student, description="Theirs about the bins"
        )

        self.client.force_login(self.student.user)
        page = self.client.get(reverse("operations:my_complaints"))
        self.assertContains(page, "Mine about the lift")
        self.assertNotContains(page, "Theirs about the bins")

    def test_resolving_requires_a_response_and_records_the_handler(self):
        complaint = self.make_complaint()
        self.client.force_login(self.manager)
        url = reverse("operations:complaint_detail", args=[complaint.pk])

        refused = self.client.post(
            url, {"status": RequestStatus.RESOLVED, "response": ""}
        )
        self.assertContains(refused, "Write a response")
        complaint.refresh_from_db()
        self.assertEqual(complaint.status, RequestStatus.NEW)

        self.client.post(
            url,
            {"status": RequestStatus.RESOLVED, "response": "Quiet hours enforced."},
        )
        complaint.refresh_from_db()
        self.assertEqual(complaint.status, RequestStatus.RESOLVED)
        self.assertEqual(complaint.handled_by, self.manager)
        self.assertIsNotNone(complaint.resolved_at)

    def test_complaints_filter_by_status_and_type(self):
        self.client.force_login(self.manager)
        self.make_complaint(description="Open complaint")
        self.make_complaint(
            description="Closed complaint", status=RequestStatus.CLOSED
        )

        page = self.client.get(
            reverse("operations:complaint_list"), {"status": RequestStatus.CLOSED}
        )
        self.assertContains(page, "Closed complaint")
        self.assertNotContains(page, "Open complaint")


class OperationsPermissionTests(OperationsViewFixtureMixin, TestCase):
    MAINTENANCE_URLS = ("operations:request_list",)
    COMPLAINT_URLS = ("operations:complaint_list",)
    STUDENT_URLS = (
        "operations:my_requests",
        "operations:request_create",
        "operations:my_complaints",
        "operations:complaint_create",
    )

    def test_anonymous_users_are_redirected_to_login(self):
        for name in self.MAINTENANCE_URLS + self.COMPLAINT_URLS + self.STUDENT_URLS:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login", response.url)

    def test_students_cannot_reach_staff_pages(self):
        self.client.force_login(self.student.user)
        for name in self.MAINTENANCE_URLS + self.COMPLAINT_URLS:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_technicians_handle_maintenance_but_not_complaints(self):
        """Role separation: complaints are a residence-management matter."""
        self.client.force_login(self.technician)
        self.assertEqual(
            self.client.get(reverse("operations:request_list")).status_code, 200
        )
        self.assertEqual(
            self.client.get(reverse("operations:complaint_list")).status_code, 403
        )

    def test_operations_admin_roles_match_workflows_and_records_are_read_only(self):
        request = RequestFactory().get("/admin/operations/")
        maintenance_admin = admin.site._registry[MaintenanceRequest]
        complaint_admin = admin.site._registry[Complaint]
        audit_admin = admin.site._registry[AuditLog]
        request.user = self.technician
        self.assertTrue(maintenance_admin.has_module_permission(request))
        self.assertFalse(complaint_admin.has_module_permission(request))
        self.assertFalse(audit_admin.has_module_permission(request))
        self.assertFalse(maintenance_admin.has_change_permission(request))
        manager_role, _ = Role.objects.get_or_create(name="manager")
        audit_manager = User.objects.create_user(
            email="audit_manager@example.com",
            password="StrongPass123!",
            role=manager_role,
        )
        request.user = audit_manager
        self.assertTrue(audit_admin.has_module_permission(request))
        self.assertFalse(audit_admin.has_change_permission(request))
        request.user = self.finance_officer
        self.assertFalse(maintenance_admin.has_module_permission(request))
        self.assertFalse(complaint_admin.has_module_permission(request))

    def test_finance_officers_have_no_access_to_operations(self):
        self.client.force_login(self.finance_officer)
        for name in self.MAINTENANCE_URLS + self.COMPLAINT_URLS:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_residence_managers_reach_both(self):
        self.client.force_login(self.manager)
        for name in self.MAINTENANCE_URLS + self.COMPLAINT_URLS:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_staff_cannot_use_the_student_pages(self):
        self.client.force_login(self.manager)
        for name in self.STUDENT_URLS:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)


# =========================================================================== #
# Task P3-05 — Lifecycle transitions, audit logging, and availability sync
# =========================================================================== #


class OperationsLifecycleAndAvailabilityTests(TestCase):
    def setUp(self):
        self.student = register_student(
            email="ops_student@example.com",
            password="StrongPass123!",
            first_name="Sam",
            last_name="Lee",
        )
        maint_role, _ = Role.objects.get_or_create(name="maintenance")
        rm_role, _ = Role.objects.get_or_create(name="residence_manager")
        self.technician = User.objects.create_user(
            email="tech@example.com",
            password="StrongPass123!",
            role=maint_role,
        )
        self.residence_manager = User.objects.create_user(
            email="rm@example.com",
            password="StrongPass123!",
            role=rm_role,
        )
        self.residence = Residence.objects.create(
            code="OPS1",
            name="Ops Hall",
            address="10 Ops Street",
            borough="Camden",
            postcode="NW1 2BB",
        )
        building = Building.objects.create(residence=self.residence, name="Main")
        floor = Floor.objects.create(building=building, floor_number=1)
        room_type = AccommodationType.objects.create(name="Studio", capacity=1)
        self.room = Accommodation.objects.create(
            code="OPS1-M-101",
            floor=floor,
            type=room_type,
            room_number="101",
            capacity=1,
        )
        facility = Facility.objects.create(name="Laundry")
        self.shared_facility = SharedFacility.objects.create(
            residence=self.residence,
            facility=facility,
            name="Ground Floor Laundry",
            is_bookable=False,
        )
        self.category = IncidentCategory.objects.create(name="Plumbing", target_hours=24)
        self.complaint_type = ComplaintType.objects.create(name="Noise")
        self.request_obj = MaintenanceRequest.objects.create(
            request_number="MR-20261220-TEST01",
            student=self.student,
            residence=self.residence,
            accommodation=self.room,
            category=self.category,
            description="Burst pipe under sink",
            urgency=UrgencyLevel.HIGH,
        )

    def test_maintenance_lifecycle_updates_availability_and_writes_audit_log(self):
        today = timezone.localdate()
        self.assertTrue(is_available(self.room, today, today + timedelta(days=3)))

        # Scheduling a work order transitions NEW -> SCHEDULED and blocks availability
        wo = create_work_order(
            self.request_obj,
            technician=self.technician,
            scheduled_at=timezone.now(),
            actor=self.residence_manager,
        )
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.status, RequestStatus.SCHEDULED)
        self.assertFalse(is_available(self.room, today, today + timedelta(days=3)))
        self.assertTrue(
            Unavailability.objects.filter(
                request=self.request_obj, end_date__isnull=True
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                action="work_order_created", entity_id=wo.pk
            ).exists()
        )

        # Updating a work order persists changes and logs an audit entry
        update_work_order(
            wo,
            diagnosis="Loose valve",
            work_done="Replaced washer",
            duration_minutes=45,
            actor=self.technician,
        )
        wo.refresh_from_db()
        self.assertEqual(wo.duration_minutes, 45)
        self.assertTrue(
            AuditLog.objects.filter(
                action="work_order_updated", entity_id=wo.pk
            ).exists()
        )

        # Resolve request -> closes unavailability and restores availability from today
        triage_maintenance_request(
            self.request_obj,
            status=RequestStatus.RESOLVED,
            actor=self.technician,
        )
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.status, RequestStatus.RESOLVED)
        self.assertIsNotNone(self.request_obj.resolved_at)
        self.assertFalse(
            Unavailability.objects.filter(
                request=self.request_obj, end_date__isnull=True
            ).exists()
        )
        self.assertTrue(is_available(self.room, today, today + timedelta(days=3)))

        # Close request -> terminal; further transition must fail
        triage_maintenance_request(
            self.request_obj,
            status=RequestStatus.CLOSED,
            actor=self.residence_manager,
        )
        with self.assertRaises(ValidationError):
            triage_maintenance_request(
                self.request_obj,
                status=RequestStatus.IN_PROGRESS,
                actor=self.residence_manager,
            )

    def test_work_order_rejects_both_technician_and_external_provider(self):
        with self.assertRaises(ValidationError):
            create_work_order(
                self.request_obj,
                technician=self.technician,
                external_provider="Acme Plumbing",
                actor=self.residence_manager,
            )

    def test_work_order_requires_exactly_one_assignee(self):
        with self.assertRaises(ValidationError):
            create_work_order(self.request_obj, actor=self.residence_manager)

    def test_resolved_request_must_be_reopened_before_work_order_changes(self):
        work_order = create_work_order(
            self.request_obj,
            technician=self.technician,
            actor=self.residence_manager,
        )
        triage_maintenance_request(
            self.request_obj,
            status=RequestStatus.IN_PROGRESS,
            actor=self.residence_manager,
        )
        triage_maintenance_request(
            self.request_obj,
            status=RequestStatus.RESOLVED,
            actor=self.residence_manager,
        )

        with self.assertRaises(ValidationError):
            create_work_order(
                self.request_obj,
                technician=self.technician,
                actor=self.residence_manager,
            )
        with self.assertRaises(ValidationError):
            update_work_order(
                work_order,
                diagnosis="Late update",
                actor=self.residence_manager,
            )
        self.assertEqual(self.request_obj.work_orders.count(), 1)

    def test_complaint_form_only_offers_valid_next_statuses(self):
        complaint = Complaint.objects.create(
            student=self.student,
            residence=self.residence,
            type=self.complaint_type,
            description="Noise complaint",
            status=RequestStatus.IN_PROGRESS,
        )
        form = ComplaintResponseForm(instance=complaint)
        choices = {value for value, _label in form.fields["status"].choices}

        self.assertIn(RequestStatus.IN_PROGRESS, choices)
        self.assertIn(RequestStatus.RESOLVED, choices)
        self.assertNotIn(RequestStatus.SCHEDULED, choices)
        self.assertNotIn(RequestStatus.NEW, choices)

    def test_waiting_status_blocks_availability_and_resolve_restores_it(self):
        today = timezone.localdate()
        triage_maintenance_request(
            self.request_obj,
            status=RequestStatus.WAITING,
            actor=self.residence_manager,
        )

        self.assertFalse(is_available(self.room, today, today + timedelta(days=3)))
        self.assertTrue(
            Unavailability.objects.filter(
                request=self.request_obj,
                start_date=today,
                end_date__isnull=True,
            ).exists()
        )

        triage_maintenance_request(
            self.request_obj,
            status=RequestStatus.RESOLVED,
            actor=self.residence_manager,
        )
        self.assertTrue(is_available(self.room, today, today + timedelta(days=3)))

    def test_editing_work_order_schedule_updates_unavailability_start_date(self):
        scheduled_at = timezone.now() + timedelta(days=2)
        work_order = create_work_order(
            self.request_obj,
            technician=self.technician,
            scheduled_at=scheduled_at,
            actor=self.residence_manager,
        )
        entry = Unavailability.objects.get(request=self.request_obj)
        self.assertEqual(entry.start_date, timezone.localdate(scheduled_at))

        revised_at = timezone.now() + timedelta(days=6)
        update_work_order(
            work_order,
            scheduled_at=revised_at,
            actor=self.residence_manager,
        )
        entry.refresh_from_db()
        self.assertEqual(entry.start_date, timezone.localdate(revised_at))

    def test_utc_schedule_uses_local_calendar_date_for_availability(self):
        scheduled_at = datetime(2027, 6, 30, 23, 30, tzinfo=dt_timezone.utc)
        create_work_order(
            self.request_obj,
            technician=self.technician,
            scheduled_at=scheduled_at,
            actor=self.residence_manager,
        )

        entry = Unavailability.objects.get(request=self.request_obj)
        self.assertEqual(entry.start_date, date(2027, 7, 1))

    def test_shared_facility_request_skips_unavailability(self):
        shared_request = MaintenanceRequest.objects.create(
            request_number="MR-20261220-TEST02",
            student=self.student,
            residence=self.residence,
            shared_facility=self.shared_facility,
            category=self.category,
            description="Washing machine leak",
            urgency=UrgencyLevel.MEDIUM,
        )
        triage_maintenance_request(
            shared_request,
            status=RequestStatus.IN_PROGRESS,
            actor=self.technician,
        )
        self.assertFalse(Unavailability.objects.filter(request=shared_request).exists())

    def test_invalid_maintenance_transition_via_view_shows_error(self):
        self.client.force_login(self.residence_manager)
        response = self.client.post(
            reverse("operations:request_triage", kwargs={"pk": self.request_obj.pk}),
            {
                "category": self.category.pk,
                "urgency": UrgencyLevel.HIGH,
                "status": RequestStatus.CLOSED,  # invalid directly from NEW
                "description": self.request_obj.description,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cannot transition maintenance request")
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.status, RequestStatus.NEW)

    def test_complaint_lifecycle_roles_and_audit_log(self):
        complaint = Complaint.objects.create(
            student=self.student,
            residence=self.residence,
            type=self.complaint_type,
            description="Loud music after midnight",
        )

        # Maintenance role cannot access complaints
        self.client.force_login(self.technician)
        res = self.client.get(
            reverse("operations:complaint_detail", kwargs={"pk": complaint.pk})
        )
        self.assertEqual(res.status_code, 403)

        # Resolving without response fails
        with self.assertRaises(ValidationError):
            respond_to_complaint(
                complaint,
                status=RequestStatus.RESOLVED,
                response="",
                actor=self.residence_manager,
            )

        # Valid resolution sets handler, resolved_at, and audit entry
        respond_to_complaint(
            complaint,
            status=RequestStatus.RESOLVED,
            response="Warning issued to neighbouring flat.",
            actor=self.residence_manager,
        )
        complaint.refresh_from_db()
        self.assertEqual(complaint.status, RequestStatus.RESOLVED)
        self.assertEqual(complaint.handled_by, self.residence_manager)
        self.assertIsNotNone(complaint.resolved_at)
        self.assertTrue(
            AuditLog.objects.filter(
                action="complaint_updated", entity_id=complaint.pk
            ).exists()
        )

    def test_student_forbidden_from_staff_operations_routes(self):
        self.client.force_login(self.student.user)
        for url in (
            reverse("operations:request_triage", kwargs={"pk": self.request_obj.pk}),
            reverse("operations:work_order_create", kwargs={"pk": self.request_obj.pk}),
            reverse("operations:complaint_list"),
        ):
            self.assertEqual(self.client.get(url).status_code, 403)


class MaintenanceRequestDetailPageTests(OperationsViewFixtureMixin, TestCase):
    """Rendering and triage contract for the styled detail page (FE-18/BE-FE-05)."""

    def setUp(self):
        self.client.force_login(self.manager)

    def backdate(self, maintenance_request, hours):
        """`created_at` is auto_now_add, so the SLA clock only moves by UPDATE."""
        MaintenanceRequest.objects.filter(pk=maintenance_request.pk).update(
            created_at=timezone.now() - timedelta(hours=hours)
        )
        maintenance_request.refresh_from_db()
        return maintenance_request

    def triage_payload(self, **overrides):
        payload = {
            "category": self.category.pk,
            "status": RequestStatus.TO_ASSESS,
            "urgency": UrgencyLevel.HIGH,
            "internal_triage_note": "",
        }
        payload.update(overrides)
        return payload

    def detail_url(self, maintenance_request):
        return reverse("operations:request_detail", args=[maintenance_request.pk])

    def test_every_designed_section_is_present(self):
        maintenance_request = self.make_request()

        response = self.client.get(self.detail_url(maintenance_request))

        self.assertEqual(response.status_code, 200)
        for heading in (
            f"Request {maintenance_request.request_number}",
            "Incident Summary",
            "Description",
            "Work Orders",
            "Update Request",
        ):
            self.assertContains(response, heading)
        # The SLA target is read off the category, not hard-coded in the page.
        self.assertContains(response, "(target 48h)")

    def test_overdue_badge_shows_once_an_open_request_passes_its_target(self):
        maintenance_request = self.backdate(
            self.make_request(status=RequestStatus.SCHEDULED), hours=72
        )

        response = self.client.get(self.detail_url(maintenance_request))

        self.assertTrue(response.context["is_overdue"])
        self.assertContains(response, "Overdue")

    def test_request_inside_its_target_is_not_overdue(self):
        maintenance_request = self.backdate(
            self.make_request(status=RequestStatus.SCHEDULED), hours=2
        )

        response = self.client.get(self.detail_url(maintenance_request))

        self.assertFalse(response.context["is_overdue"])
        self.assertNotContains(response, "Overdue")

    def test_rejected_request_past_its_target_is_not_overdue(self):
        """Closed business, not a breached target.

        A rejected request never stamps `resolved_at`, so the obvious
        resolved_at-based check would have flagged it for ever.
        """
        maintenance_request = self.backdate(
            self.make_request(status=RequestStatus.REJECTED), hours=72
        )

        response = self.client.get(self.detail_url(maintenance_request))

        self.assertIsNone(maintenance_request.resolved_at)
        self.assertFalse(response.context["is_overdue"])
        self.assertNotContains(response, "Overdue")

    def test_resolved_request_past_its_target_is_not_overdue(self):
        maintenance_request = self.backdate(
            self.make_request(status=RequestStatus.RESOLVED), hours=72
        )

        response = self.client.get(self.detail_url(maintenance_request))

        self.assertFalse(response.context["is_overdue"])
        self.assertNotContains(response, "Overdue")

    def test_triage_saves_the_note_and_leaves_the_resident_description_alone(self):
        maintenance_request = self.make_request(description="Tap is leaking.")

        self.client.post(
            reverse("operations:request_triage", args=[maintenance_request.pk]),
            self.triage_payload(
                internal_triage_note="Key safe code 4417. Resident out until Friday."
            ),
        )

        maintenance_request.refresh_from_db()
        self.assertEqual(
            maintenance_request.internal_triage_note,
            "Key safe code 4417. Resident out until Friday.",
        )
        self.assertEqual(maintenance_request.description, "Tap is leaking.")

    def test_triage_cannot_overwrite_the_resident_description(self):
        """`description` was dropped from the form, so a posted value is ignored."""
        maintenance_request = self.make_request(description="Tap is leaking.")

        self.client.post(
            reverse("operations:request_triage", args=[maintenance_request.pk]),
            self.triage_payload(description="Something the resident never wrote."),
        )

        maintenance_request.refresh_from_db()
        self.assertEqual(maintenance_request.description, "Tap is leaking.")

    def test_recategorising_moves_the_sla_target(self):
        """Category stays editable because the deadline is derived from it."""
        maintenance_request = self.make_request()
        flooding = IncidentCategory.objects.create(name="Flooding", target_hours=4)

        self.client.post(
            reverse("operations:request_triage", args=[maintenance_request.pk]),
            self.triage_payload(category=flooding.pk),
        )

        response = self.client.get(self.detail_url(maintenance_request))
        self.assertContains(response, "(target 4h)")

    def test_saved_note_is_rendered_back_on_the_page(self):
        maintenance_request = self.make_request(
            internal_triage_note="Contractor booked for Tuesday."
        )

        response = self.client.get(self.detail_url(maintenance_request))

        self.assertContains(response, "Internal Triage Note")
        self.assertContains(response, "Contractor booked for Tuesday.")

    def test_note_is_never_exposed_on_the_student_facing_page(self):
        maintenance_request = self.make_request(
            internal_triage_note="Key safe code 4417."
        )
        self.client.force_login(self.student.user)

        response = self.client.get(
            reverse("operations:my_request_detail", args=[maintenance_request.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Key safe code 4417.")

    def test_work_orders_are_listed_with_an_edit_link(self):
        maintenance_request = self.make_request()
        work_order = WorkOrder.objects.create(
            request=maintenance_request,
            technician=self.technician,
            work_done="Boiler pressure valve inspection",
            duration_minutes=45,
        )

        response = self.client.get(self.detail_url(maintenance_request))

        self.assertContains(response, f"#WO-{work_order.pk}")
        self.assertContains(response, "Boiler pressure valve inspection")
        self.assertContains(response, "45 min")
        self.assertContains(
            response,
            reverse(
                "operations:work_order_edit",
                args=[maintenance_request.pk, work_order.pk],
            ),
        )

    def test_request_without_work_orders_shows_an_empty_state(self):
        maintenance_request = self.make_request()

        response = self.client.get(self.detail_url(maintenance_request))

        self.assertContains(response, "No work orders yet")
        self.assertContains(
            response,
            reverse("operations:work_order_create", args=[maintenance_request.pk]),
        )

    def test_rejected_transition_redisplays_the_page_with_its_badges(self):
        """The invalid-post re-render goes through the same context builder."""
        maintenance_request = self.make_request(status=RequestStatus.NEW)

        response = self.client.post(
            reverse("operations:request_triage", args=[maintenance_request.pk]),
            self.triage_payload(status=RequestStatus.CLOSED),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cannot transition maintenance request")
        self.assertIn("is_overdue", response.context)
        self.assertContains(response, "Incident Summary")

    def test_page_renders_no_stray_template_syntax(self):
        """A multi-line `{# #}` is not a comment in Django and leaks onto the page."""
        maintenance_request = self.make_request(
            internal_triage_note="Contractor booked."
        )

        html = self.client.get(self.detail_url(maintenance_request)).content.decode()

        for token in ("{#", "#}", "{%", "%}"):
            self.assertNotIn(token, html)
