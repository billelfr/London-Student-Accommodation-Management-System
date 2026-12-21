"""Schema reconciliation, constraint, deletion, and migration tests for properties (P1-02).

Existing admin tests are preserved alongside Phase 1 database constraint,
referential integrity, and PostgreSQL migration verification tests.
Run against PostgreSQL per docs/conventions.md.
"""

from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal
import io
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import ProtectedError
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from apps.bookings.models import Booking
from apps.operations.models import (
    AuditLog,
    Complaint,
    ComplaintType,
    IncidentCategory,
    MaintenanceRequest,
    RequestStatus,
    UrgencyLevel,
)
from apps.students.models import AcademicPeriod, Application, ApplicationChoice, Student

from .admin import AccommodationAdmin, AccommodationFacilityInline
from .models import (
    Accommodation,
    AccommodationFacility,
    AccommodationPhoto,
    AccommodationType,
    Building,
    Facility,
    FacilityBooking,
    Flat,
    Floor,
    GuarantorPolicy,
    PeriodUnit,
    Rate,
    Residence,
    SharedFacility,
    StatusHistory,
    Unavailability,
    UnitStatus,
)
from django.core.exceptions import ValidationError
from django.urls import reverse
from apps.accounts.models import Role
from .forms import AccommodationForm, RateForm


from datetime import timedelta
from django.utils import timezone
from apps.bookings.models import BookingStatus
from .services import (
    available_accommodation_ids,
    create_residence,
    estimate_cost,
    is_available,
    select_rate,
)

User = get_user_model()


class AccommodationFacilityAdminTests(SimpleTestCase):
    def test_facility_links_are_editable_inline_on_accommodation(self):
        inline_models = {inline.model for inline in AccommodationAdmin.inlines}

        self.assertIn(AccommodationFacility, inline_models)
        self.assertEqual(AccommodationFacilityInline.model, AccommodationFacility)
        self.assertIn(Accommodation, admin.site._registry)
        self.assertTrue(
            any(
                inline.model is AccommodationFacility
                for inline in admin.site._registry[Accommodation].inlines
            )
        )

    def test_duplicate_accommodation_facility_pair_is_database_constrained(self):
        unique_pairs = {
            tuple(constraint.fields)
            for constraint in AccommodationFacility._meta.constraints
            if constraint.__class__.__name__ == "UniqueConstraint"
        }

        self.assertIn(("accommodation", "facility"), unique_pairs)


class PropertyFixtureMixin:
    """Shared property hierarchy and user fixtures for Phase 1 tests."""

    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user(
            email="prop_manager@example.com",
            password="StrongPass123!",
            first_name="Maya",
            last_name="Patel",
        )
        cls.student_user = User.objects.create_user(
            email="prop_student@example.com",
            password="StrongPass123!",
            first_name="Leo",
            last_name="Grant",
        )
        cls.student = Student.objects.create(user=cls.student_user)
        cls.period = AcademicPeriod.objects.create(
            name="2026/27",
            start_date=date(2026, 9, 1),
            end_date=date(2027, 6, 30),
        )
        cls.residence = Residence.objects.create(
            code="PROP-RES-1",
            name="Bloomsbury Hall",
            address="10 Gower Street",
            borough="Camden",
            postcode="WC1E 6DP",
            manager=cls.manager,
        )
        cls.building = Building.objects.create(
            residence=cls.residence,
            name="North Wing",
        )
        cls.floor = Floor.objects.create(
            building=cls.building,
            floor_number=1,
        )
        cls.flat = Flat.objects.create(
            floor=cls.floor,
            flat_number="1A",
        )
        cls.room_type = AccommodationType.objects.create(
            name="Ensuite Single",
            capacity=1,
        )
        cls.accommodation = Accommodation.objects.create(
            code="PROP-RES-1-101",
            floor=cls.floor,
            flat=cls.flat,
            type=cls.room_type,
            room_number="101",
            capacity=1,
        )
        cls.facility = Facility.objects.create(name="High-Speed Wi-Fi")


class PropertyHierarchyAndUniquenessTests(PropertyFixtureMixin, TestCase):
    def test_residence_code_must_be_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Residence.objects.create(
                    code="PROP-RES-1",
                    name="Duplicate Code Hall",
                    address="11 Gower Street",
                    borough="Camden",
                    postcode="WC1E 6DP",
                )

    def test_accommodation_code_must_be_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Accommodation.objects.create(
                    code="PROP-RES-1-101",
                    floor=self.floor,
                    type=self.room_type,
                    room_number="102",
                    capacity=1,
                )

    def test_facility_name_must_be_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Facility.objects.create(name="High-Speed Wi-Fi")

    def test_floor_number_unique_per_building_allows_zero_negative_and_other_buildings(self):
        basement = Floor.objects.create(building=self.building, floor_number=-1)
        ground = Floor.objects.create(building=self.building, floor_number=0)
        self.assertEqual(basement.floor_number, -1)
        self.assertEqual(ground.floor_number, 0)

        other_building = Building.objects.create(
            residence=self.residence,
            name="South Wing",
        )
        other_floor = Floor.objects.create(building=other_building, floor_number=1)
        self.assertEqual(other_floor.floor_number, 1)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Floor.objects.create(building=self.building, floor_number=1)

    def test_accommodation_facility_pair_is_unique_and_m2m_accessible(self):
        AccommodationFacility.objects.create(
            accommodation=self.accommodation,
            facility=self.facility,
        )
        self.assertEqual(list(self.accommodation.facilities.all()), [self.facility])

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AccommodationFacility.objects.create(
                    accommodation=self.accommodation,
                    facility=self.facility,
                )


class PropertyCheckConstraintTests(PropertyFixtureMixin, TestCase):
    def test_positive_capacity_constraints(self):
        zero_type = AccommodationType.objects.create(name="Zero Type", capacity=0)
        self.assertEqual(zero_type.capacity, 0)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AccommodationType.objects.create(name="Negative Type", capacity=-1)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Accommodation.objects.create(
                    code="PROP-CAP-NEG",
                    floor=self.floor,
                    type=self.room_type,
                    room_number="197",
                    capacity=-1,
                )

    def test_accommodation_type_guarantor_policy_constraint(self):
        for policy in GuarantorPolicy.values:
            created = AccommodationType.objects.create(
                name=f"Type {policy}",
                capacity=1,
                guarantor_rule=policy,
            )
            self.assertEqual(created.guarantor_rule, policy)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AccommodationType.objects.create(
                    name="Invalid Policy Type",
                    capacity=1,
                    guarantor_rule="invalid_policy",
                )

    def test_accommodation_status_constraint(self):
        for idx, status in enumerate(UnitStatus.values):
            unit = Accommodation.objects.create(
                code=f"PROP-STATUS-{idx}",
                floor=self.floor,
                type=self.room_type,
                room_number=f"20{idx}",
                capacity=1,
                status=status,
            )
            self.assertEqual(unit.status, status)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Accommodation.objects.create(
                    code="PROP-STATUS-BAD",
                    floor=self.floor,
                    type=self.room_type,
                    room_number="299",
                    capacity=1,
                    status="invalid_status",
                )

    def test_status_history_status_constraint(self):
        for status in UnitStatus.values:
            entry = StatusHistory.objects.create(
                accommodation=self.accommodation,
                status=status,
                changed_by=self.manager,
            )
            self.assertEqual(entry.status, status)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                StatusHistory.objects.create(
                    accommodation=self.accommodation,
                    status="invalid_status",
                    changed_by=self.manager,
                )

    def test_rate_constraints(self):
        for unit in PeriodUnit.values:
            rate = Rate.objects.create(
                residence=self.residence,
                type=self.room_type,
                academic_period=self.period,
                unit=unit,
                amount=Decimal("0.00"),
                valid_from=date(2026, 9, 1),
                valid_to=date(2026, 9, 1),
            )
            self.assertEqual(rate.unit, unit)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Rate.objects.create(
                    residence=self.residence,
                    type=self.room_type,
                    unit="day",
                    amount=Decimal("250.00"),
                    valid_from=date(2026, 9, 1),
                    valid_to=date(2027, 6, 30),
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Rate.objects.create(
                    residence=self.residence,
                    type=self.room_type,
                    unit=PeriodUnit.WEEK,
                    amount=Decimal("-1.00"),
                    valid_from=date(2026, 9, 1),
                    valid_to=date(2027, 6, 30),
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Rate.objects.create(
                    residence=self.residence,
                    type=self.room_type,
                    unit=PeriodUnit.WEEK,
                    amount=Decimal("250.00"),
                    valid_from=date(2026, 9, 10),
                    valid_to=date(2026, 9, 9),
                )

    def test_facility_booking_end_after_start_constraint(self):
        shared = SharedFacility.objects.create(
            residence=self.residence,
            facility=self.facility,
            name="Study Room 1",
            is_bookable=True,
        )
        start = datetime(2026, 10, 1, 10, 0, tzinfo=dt_timezone.utc)
        end = datetime(2026, 10, 1, 11, 0, tzinfo=dt_timezone.utc)

        booking = FacilityBooking.objects.create(
            shared_facility=shared,
            student=self.student,
            starts_at=start,
            ends_at=end,
        )
        self.assertEqual(booking.ends_at, end)

        for bad_end in (start, datetime(2026, 10, 1, 9, 0, tzinfo=dt_timezone.utc)):
            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    FacilityBooking.objects.create(
                        shared_facility=shared,
                        student=self.student,
                        starts_at=start,
                        ends_at=bad_end,
                    )

    def test_unavailability_end_on_or_after_start_constraint(self):
        open_ended = Unavailability.objects.create(
            accommodation=self.accommodation,
            start_date=date(2026, 11, 1),
            end_date=None,
            reason="Ongoing repair",
        )
        self.assertIsNone(open_ended.end_date)

        single_day = Unavailability.objects.create(
            accommodation=self.accommodation,
            start_date=date(2026, 11, 5),
            end_date=date(2026, 11, 5),
            reason="Inspection",
        )
        self.assertEqual(single_day.start_date, single_day.end_date)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Unavailability.objects.create(
                    accommodation=self.accommodation,
                    start_date=date(2026, 11, 10),
                    end_date=date(2026, 11, 9),
                )


class PropertyDeletionPolicyTests(PropertyFixtureMixin, TestCase):
    def test_deleting_flat_sets_accommodation_flat_null(self):
        self.flat.delete()
        self.accommodation.refresh_from_db()
        self.assertIsNone(self.accommodation.flat)

    def test_accommodation_protects_floor_building_residence_and_type(self):
        with self.assertRaises(ProtectedError):
            self.floor.delete()
        with self.assertRaises(ProtectedError):
            self.building.delete()
        with self.assertRaises(ProtectedError):
            self.residence.delete()
        with self.assertRaises(ProtectedError):
            self.room_type.delete()

    def test_residence_cascades_empty_hierarchy_shared_facility_and_rates(self):
        empty_res = Residence.objects.create(
            code="PROP-EMPTY",
            name="Empty Hall",
            address="20 Gower Street",
            borough="Camden",
            postcode="WC1E 6DP",
        )
        building = Building.objects.create(residence=empty_res, name="Annex")
        floor = Floor.objects.create(building=building, floor_number=0)
        flat = Flat.objects.create(floor=floor, flat_number="G1")
        shared = SharedFacility.objects.create(
            residence=empty_res,
            facility=self.facility,
            name="Laundry",
        )
        rate = Rate.objects.create(
            residence=empty_res,
            type=self.room_type,
            unit=PeriodUnit.WEEK,
            amount=Decimal("220.00"),
            valid_from=date(2026, 9, 1),
            valid_to=date(2027, 6, 30),
        )

        empty_res.delete()

        self.assertFalse(Building.objects.filter(pk=building.pk).exists())
        self.assertFalse(Floor.objects.filter(pk=floor.pk).exists())
        self.assertFalse(Flat.objects.filter(pk=flat.pk).exists())
        self.assertFalse(SharedFacility.objects.filter(pk=shared.pk).exists())
        self.assertFalse(Rate.objects.filter(pk=rate.pk).exists())

    def test_facility_deletion_protected_by_shared_facility_but_cascades_room_link(self):
        extra_facility = Facility.objects.create(name="Balcony")
        link = AccommodationFacility.objects.create(
            accommodation=self.accommodation,
            facility=extra_facility,
        )
        extra_facility.delete()
        self.assertFalse(AccommodationFacility.objects.filter(pk=link.pk).exists())

        SharedFacility.objects.create(
            residence=self.residence,
            facility=self.facility,
            name="Common Room",
        )
        with self.assertRaises(ProtectedError):
            self.facility.delete()

    def test_facility_booking_protects_shared_facility_and_student(self):
        shared = SharedFacility.objects.create(
            residence=self.residence,
            facility=self.facility,
            name="Gym",
            is_bookable=True,
        )
        FacilityBooking.objects.create(
            shared_facility=shared,
            student=self.student,
            starts_at=datetime(2026, 10, 2, 14, 0, tzinfo=dt_timezone.utc),
            ends_at=datetime(2026, 10, 2, 15, 0, tzinfo=dt_timezone.utc),
        )
        with self.assertRaises(ProtectedError):
            shared.delete()
        with self.assertRaises(ProtectedError):
            self.student.delete()

    def test_set_null_edges_on_user_academic_period_and_maintenance_request(self):
        temp_user = User.objects.create_user(
            email="temp_staff@example.com",
            password="StrongPass123!",
            first_name="Temp",
            last_name="Staff",
        )
        temp_period = AcademicPeriod.objects.create(
            name="Summer 2027",
            start_date=date(2027, 7, 1),
            end_date=date(2027, 8, 31),
        )
        category = IncidentCategory.objects.create(name="Plumbing", target_hours=24)
        maint_req = MaintenanceRequest.objects.create(
            request_number="MR-PROP-1",
            student=self.student,
            residence=self.residence,
            accommodation=self.accommodation,
            category=category,
            description="Tap leak",
            urgency=UrgencyLevel.MEDIUM,
        )

        self.residence.manager = temp_user
        self.residence.save()
        history = StatusHistory.objects.create(
            accommodation=self.accommodation,
            status=UnitStatus.MAINTENANCE,
            changed_by=temp_user,
        )
        rate = Rate.objects.create(
            residence=self.residence,
            type=self.room_type,
            academic_period=temp_period,
            unit=PeriodUnit.WEEK,
            amount=Decimal("240.00"),
            valid_from=date(2027, 7, 1),
            valid_to=date(2027, 8, 31),
        )
        unavail = Unavailability.objects.create(
            accommodation=self.accommodation,
            request=maint_req,
            start_date=date(2026, 10, 5),
            end_date=date(2026, 10, 7),
        )

        temp_user.delete()
        temp_period.delete()
        maint_req.delete()

        self.residence.refresh_from_db()
        history.refresh_from_db()
        rate.refresh_from_db()
        unavail.refresh_from_db()

        self.assertIsNone(self.residence.manager)
        self.assertIsNone(history.changed_by)
        self.assertIsNone(rate.academic_period)
        self.assertIsNone(unavail.request)

    def test_accommodation_cascades_children_and_is_protected_by_booking_and_maintenance(self):
        disposable = Accommodation.objects.create(
            code="PROP-DISP-1",
            floor=self.floor,
            type=self.room_type,
            room_number="199",
            capacity=1,
        )
        photo = AccommodationPhoto.objects.create(
            accommodation=disposable,
            file_path="rooms/199.jpg",
        )
        link = AccommodationFacility.objects.create(
            accommodation=disposable,
            facility=self.facility,
        )
        unavail = Unavailability.objects.create(
            accommodation=disposable,
            start_date=date(2026, 12, 1),
        )
        history = StatusHistory.objects.create(
            accommodation=disposable,
            status=UnitStatus.AVAILABLE,
        )

        disposable.delete()

        self.assertFalse(AccommodationPhoto.objects.filter(pk=photo.pk).exists())
        self.assertFalse(AccommodationFacility.objects.filter(pk=link.pk).exists())
        self.assertFalse(Unavailability.objects.filter(pk=unavail.pk).exists())
        self.assertFalse(StatusHistory.objects.filter(pk=history.pk).exists())

        Booking.objects.create(
            student=self.student,
            accommodation=self.accommodation,
            start_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        with self.assertRaises(ProtectedError):
            self.accommodation.delete()

        category = IncidentCategory.objects.create(name="Electrical", target_hours=12)
        other_room = Accommodation.objects.create(
            code="PROP-MAINT-1",
            floor=self.floor,
            type=self.room_type,
            room_number="198",
            capacity=1,
        )
        MaintenanceRequest.objects.create(
            request_number="MR-PROP-2",
            student=self.student,
            residence=self.residence,
            accommodation=other_room,
            category=category,
            description="Socket issue",
            urgency=UrgencyLevel.HIGH,
        )
        with self.assertRaises(ProtectedError):
            other_room.delete()

    def test_cross_app_residence_references_protect_operations_and_set_null_application_choice(self):
        res = Residence.objects.create(
            code="PROP-XAPP",
            name="Cross App Hall",
            address="30 Gower Street",
            borough="Camden",
            postcode="WC1E 6DP",
        )
        application = Application.objects.create(
            student=self.student,
            arrival_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        choice = ApplicationChoice.objects.create(
            application=application,
            choice_rank=1,
            type=self.room_type,
            residence=res,
        )
        res.delete()
        choice.refresh_from_db()
        self.assertIsNone(choice.residence)

        res_ops = Residence.objects.create(
            code="PROP-OPS",
            name="Ops Protected Hall",
            address="31 Gower Street",
            borough="Camden",
            postcode="WC1E 6DP",
        )
        complaint_type = ComplaintType.objects.create(name="Noise")
        Complaint.objects.create(
            student=self.student,
            residence=res_ops,
            type=complaint_type,
            description="Late night noise",
        )
        with self.assertRaises(ProtectedError):
            res_ops.delete()

        res_maint = Residence.objects.create(
            code="PROP-OPS-MR",
            name="Maint Protected Hall",
            address="32 Gower Street",
            borough="Camden",
            postcode="WC1E 6DP",
        )
        shared = SharedFacility.objects.create(
            residence=res_maint,
            facility=self.facility,
            name="Bike Shed",
        )
        category = IncidentCategory.objects.create(name="Security", target_hours=6)
        MaintenanceRequest.objects.create(
            request_number="MR-PROP-3",
            student=self.student,
            residence=res_maint,
            shared_facility=shared,
            category=category,
            description="Gate lock broken",
            urgency=UrgencyLevel.HIGH,
        )
        with self.assertRaises(ProtectedError):
            shared.delete()
        with self.assertRaises(ProtectedError):
            res_maint.delete()


class PropertyPostgreSQLMigrationTests(TestCase):
    def test_properties_migrations_applied_and_no_model_drift(self):
        applied = set(
            MigrationRecorder.Migration.objects.filter(app="properties").values_list(
                "name", flat=True
            )
        )
        self.assertEqual(
            applied,
            {
                "0001_initial",
                "0002_initial",
                "0003_accommodation_accommodation_status_valid_and_more",
            },
        )

        out = io.StringIO()
        call_command("makemigrations", check=True, dry_run=True, stdout=out, verbosity=0)

    def test_postgresql_catalog_contains_expected_property_constraints(self):
        expected_constraints = {
            ("properties_residence", "properties_residence_code_key"),
            ("properties_floor", "unique_floor_per_building"),
            ("properties_accommodationtype", "accommodation_type_guarantor_policy_valid"),
            ("properties_accommodationtype", "properties_accommodationtype_capacity_check"),
            ("properties_accommodation", "properties_accommodation_code_key"),
            ("properties_accommodation", "accommodation_status_valid"),
            ("properties_accommodation", "properties_accommodation_capacity_check"),
            ("properties_facility", "properties_facility_name_key"),
            ("properties_accommodationfacility", "unique_facility_per_accommodation"),
            ("properties_facilitybooking", "facility_booking_end_after_start"),
            ("properties_rate", "rate_valid_to_on_or_after_valid_from"),
            ("properties_rate", "rate_amount_nonnegative"),
            ("properties_rate", "rate_period_unit_valid"),
            ("properties_unavailability", "unavailability_end_on_or_after_start"),
            ("properties_statushistory", "status_history_status_valid"),
        }

        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT t.relname, c.conname
                FROM pg_constraint c
                JOIN pg_class t ON c.conrelid = t.oid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE n.nspname = 'public' AND t.relname LIKE 'properties_%';
                """
            )
            found = set(cur.fetchall())

        missing = expected_constraints - found
        self.assertEqual(missing, set(), f"Missing PostgreSQL constraints: {missing}")



class PropertyManagementViewAndFormTests(PropertyFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        officer_role, _ = Role.objects.get_or_create(name="accommodation_officer")
        student_role, _ = Role.objects.get_or_create(name="student")
        cls.officer = User.objects.create_user(
            email="prop_officer@example.com",
            password="StrongPass123!",
            role=officer_role,
        )
        cls.student_user.role = student_role
        cls.student_user.save(update_fields=["role"])

    def test_staff_required_for_property_management_views(self):
        # Anonymous redirects to login
        self.assertEqual(
            self.client.get(reverse("properties:residence_list")).status_code, 302
        )
        # Student denied (403)
        self.client.force_login(self.student_user)
        for name in (
            "properties:residence_list",
            "properties:residence_create",
            "properties:accommodation_list",
            "properties:accommodation_create",
            "properties:rate_list",
            "properties:property_report",
        ):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_property_admin_requires_a_property_role(self):
        property_admin = admin.site._registry[Residence]
        request = RequestFactory().get("/admin/properties/residence/")
        request.user = self.student_user
        self.assertFalse(property_admin.has_module_permission(request))
        request.user = self.officer
        self.assertTrue(property_admin.has_module_permission(request))

    def test_accommodation_form_rejects_mismatched_flat_and_zero_capacity(self):
        other_floor = Floor.objects.create(building=self.building, floor_number=2)
        other_flat = Flat.objects.create(floor=other_floor, flat_number="2A")

        form = AccommodationForm(
            data={
                "code": "PROP-BAD-1",
                "floor": self.floor.pk,
                "flat": other_flat.pk,
                "type": self.room_type.pk,
                "room_number": "109",
                "capacity": 0,
                "status": UnitStatus.AVAILABLE,
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("flat", form.errors)
        self.assertIn("capacity", form.errors)

    def test_rate_form_rejects_invalid_discount_and_negative_deposit(self):
        form = RateForm(
            data={
                "residence": self.residence.pk,
                "type": self.room_type.pk,
                "unit": PeriodUnit.WEEK,
                "amount": "250.00",
                "deposit_amount": "-10.00",
                "discount_percent": "120.00",
                "valid_from": "2026-09-01",
                "valid_to": "2027-06-30",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("deposit_amount", form.errors)
        self.assertIn("discount_percent", form.errors)

    @patch("apps.properties.services.log_action", side_effect=RuntimeError("audit unavailable"))
    def test_residence_creation_rolls_back_when_audit_write_fails(self, _log_action):
        with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
            create_residence(
                actor=self.officer,
                code="AUDIT-FAIL",
                name="Unaudited Residence",
                address="1 Test Road",
                borough="Camden",
                postcode="NW1 1AA",
            )
        self.assertFalse(Residence.objects.filter(code="AUDIT-FAIL").exists())

    def test_officer_can_search_and_filter_accommodations_and_update_status(self):
        self.client.force_login(self.officer)
        resp = self.client.get(
            reverse("properties:accommodation_list"),
            {"q": "PROP-RES-1-101", "status": UnitStatus.AVAILABLE},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "PROP-RES-1-101")

        status_resp = self.client.post(
            reverse("properties:accommodation_change_status", args=[self.accommodation.pk]),
            {"status": UnitStatus.MAINTENANCE},
        )
        self.assertRedirects(
            status_resp,
            reverse("properties:accommodation_detail", args=[self.accommodation.pk]),
        )
        self.accommodation.refresh_from_db()
        self.assertEqual(self.accommodation.status, UnitStatus.MAINTENANCE)
        self.assertTrue(
            StatusHistory.objects.filter(
                accommodation=self.accommodation,
                status=UnitStatus.MAINTENANCE,
                changed_by=self.officer,
            ).exists()
        )
        audit = AuditLog.objects.get(
            action=f"accommodation_status_{UnitStatus.MAINTENANCE}",
            entity="properties.accommodation",
            entity_id=self.accommodation.pk,
        )
        self.assertEqual(audit.user, self.officer)
        self.assertIsNotNone(audit.created_at)


class PropertyReportTests(PropertyFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        officer_role, _ = Role.objects.get_or_create(name="accommodation_officer")
        cls.officer = User.objects.create_user(
            email="property_report_officer@example.com",
            password="StrongPass123!",
            role=officer_role,
        )

        cls.second_accommodation = Accommodation.objects.create(
            code="PROP-RES-1-102",
            floor=cls.floor,
            flat=cls.flat,
            type=cls.room_type,
            room_number="102",
            capacity=1,
            status=UnitStatus.AVAILABLE,
        )
        cls.occupied_accommodation = cls.accommodation
        cls.occupied_accommodation.status = UnitStatus.OCCUPIED
        cls.occupied_accommodation.save(update_fields=["status"])

        cls.confirmed_booking = Booking.objects.create(
            student=cls.student,
            accommodation=cls.occupied_accommodation,
            start_date=date(2026, 9, 1),
            end_date=date(2027, 7, 1),
            status=BookingStatus.CONFIRMED,
        )
        cls.low_rate = Rate.objects.create(
            residence=cls.residence,
            type=cls.room_type,
            academic_period=cls.period,
            unit=PeriodUnit.WEEK,
            amount=Decimal("200.00"),
            valid_from=date(2026, 9, 1),
            valid_to=date(2027, 6, 30),
        )
        cls.high_rate = Rate.objects.create(
            residence=cls.residence,
            type=cls.room_type,
            academic_period=cls.period,
            unit=PeriodUnit.WEEK,
            amount=Decimal("300.00"),
            valid_from=date(2026, 9, 1),
            valid_to=date(2027, 6, 30),
        )

    def test_report_reconciles_inventory_availability_occupancy_and_rates(self):
        self.client.force_login(self.officer)
        response = self.client.get(
            reverse("properties:property_report"),
            {"as_of": "2026-10-01"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["inventory_count"], 2)
        self.assertEqual(response.context["occupied_count"], 1)
        self.assertEqual(response.context["available_count"], 1)
        self.assertEqual(response.context["rate_summary"]["count"], 2)
        self.assertEqual(response.context["rate_summary"]["minimum"], Decimal("200.00"))
        self.assertEqual(response.context["rate_summary"]["maximum"], Decimal("300.00"))

    def test_report_shows_offered_and_maintenance_rooms_in_residual(self):
        self.second_accommodation.status = UnitStatus.MAINTENANCE
        self.second_accommodation.save(update_fields=["status"])
        third = Accommodation.objects.create(
            code="PROP-RES-1-103",
            floor=self.floor,
            flat=self.flat,
            type=self.room_type,
            room_number="103",
            capacity=1,
        )
        Booking.objects.create(
            student=self.student,
            accommodation=third,
            start_date=date(2026, 9, 1),
            end_date=date(2027, 7, 1),
            status=BookingStatus.OFFERED,
            offer_expires_at=timezone.now() + timedelta(days=1),
        )

        self.client.force_login(self.officer)
        response = self.client.get(
            reverse("properties:property_report"), {"as_of": "2026-10-01"}
        )

        self.assertEqual(response.context["inventory_count"], 3)
        self.assertEqual(response.context["occupied_count"], 1)
        self.assertEqual(response.context["available_count"], 0)
        self.assertEqual(
            response.context["neither_available_nor_occupied_count"], 2
        )

    def test_report_occupancy_and_rates_use_inclusive_end_boundaries(self):
        self.client.force_login(self.officer)
        response = self.client.get(
            reverse("properties:property_report"), {"as_of": "2027-06-30"}
        )
        self.assertEqual(response.context["occupied_count"], 1)
        self.assertEqual(response.context["rate_summary"]["count"], 2)

        response = self.client.get(
            reverse("properties:property_report"), {"as_of": "2027-07-01"}
        )
        self.assertEqual(response.context["occupied_count"], 0)
        self.assertEqual(response.context["rate_summary"]["count"], 0)

    def test_report_filters_residence_and_type(self):
        other_residence = Residence.objects.create(
            code="PROP-REPORT-OTHER",
            name="Other Hall",
            address="5 Other Street",
            borough="Westminster",
            postcode="SW1A 1AA",
        )
        other_building = Building.objects.create(
            residence=other_residence,
            name="Main",
        )
        other_floor = Floor.objects.create(
            building=other_building,
            floor_number=1,
        )
        Accommodation.objects.create(
            code="PROP-OTHER-101",
            floor=other_floor,
            type=self.room_type,
            room_number="101",
            capacity=1,
        )

        self.client.force_login(self.officer)
        response = self.client.get(
            reverse("properties:property_report"),
            {
                "as_of": "2026-10-01",
                "residence": str(other_residence.pk),
                "type": str(self.room_type.pk),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["inventory_count"], 1)
        self.assertEqual(response.context["available_count"], 1)
        self.assertEqual(response.context["occupied_count"], 0)
        self.assertEqual(response.context["rate_summary"]["count"], 0)

    def test_report_is_role_protected(self):
        url = reverse("properties:property_report")
        self.assertEqual(self.client.get(url).status_code, 302)

        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 403)


class PropertyAvailabilityAndPricingTests(PropertyFixtureMixin, TestCase):
    def test_set_based_availability_uses_constant_query_count(self):
        accommodations = Accommodation.objects.filter(floor__building__residence=self.residence)
        with CaptureQueriesContext(connection) as queries:
            available = available_accommodation_ids(
                accommodations, date(2026, 10, 1), date(2026, 10, 2)
            )

        self.assertEqual(available, {self.accommodation.pk})
        self.assertEqual(len(queries), 3)

    def test_available_from_and_unit_status_are_respected(self):
        self.accommodation.available_from = date(2026, 10, 1)
        self.accommodation.save(update_fields=["available_from"])
        self.assertFalse(
            is_available(self.accommodation, date(2026, 9, 30), date(2026, 10, 2))
        )
        self.assertTrue(
            is_available(self.accommodation, date(2026, 10, 1), date(2026, 10, 2))
        )

        self.accommodation.status = UnitStatus.MAINTENANCE
        self.accommodation.save(update_fields=["status"])
        self.assertFalse(
            is_available(self.accommodation, date(2026, 10, 1), date(2026, 10, 2))
        )
        self.accommodation.status = UnitStatus.UNAVAILABLE
        self.accommodation.save(update_fields=["status"])
        self.assertFalse(
            is_available(self.accommodation, date(2026, 10, 1), date(2026, 10, 2))
        )

    def test_invalid_date_ranges_raise_validation_error(self):
        d = date(2026, 9, 10)
        for bad_start, bad_end in ((d, d), (d, d - timedelta(days=1))):
            with self.assertRaises(ValidationError):
                is_available(self.accommodation, bad_start, bad_end)
            with self.assertRaises(ValidationError):
                select_rate(self.accommodation, bad_start, bad_end)
            with self.assertRaises(ValidationError):
                estimate_cost(self.accommodation, bad_start, bad_end)

    def test_adjacent_bookings_allowed_and_overlap_blocked(self):
        booking = Booking.objects.create(
            student=self.student,
            accommodation=self.accommodation,
            start_date=date(2026, 9, 10),
            end_date=date(2026, 9, 20),
            status=BookingStatus.CONFIRMED,
        )
        # Adjacent half-open ranges [Sep 1, Sep 10) and [Sep 20, Sep 30) are free
        self.assertTrue(is_available(self.accommodation, date(2026, 9, 1), date(2026, 9, 10)))
        self.assertTrue(is_available(self.accommodation, date(2026, 9, 20), date(2026, 9, 30)))
        # Overlapping is blocked
        self.assertFalse(is_available(self.accommodation, date(2026, 9, 15), date(2026, 9, 25)))
        # Excluding self allows re-checking the same booking
        self.assertTrue(
            is_available(
                self.accommodation,
                date(2026, 9, 10),
                date(2026, 9, 20),
                exclude_booking_id=booking.pk,
            )
        )

    def test_expired_offer_does_not_block_and_is_not_mutated(self):
        expired = Booking.objects.create(
            student=self.student,
            accommodation=self.accommodation,
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 15),
            status=BookingStatus.OFFERED,
            offer_expires_at=timezone.now() - timedelta(minutes=5),
        )
        self.assertTrue(is_available(self.accommodation, date(2026, 10, 5), date(2026, 10, 10)))
        expired.refresh_from_db()
        self.assertEqual(expired.status, BookingStatus.OFFERED)

    def test_unavailability_bounded_and_open_ended(self):
        Unavailability.objects.create(
            accommodation=self.accommodation,
            start_date=date(2026, 11, 10),
            end_date=date(2026, 11, 15),
            reason="Refurbishment",
        )
        self.assertTrue(is_available(self.accommodation, date(2026, 11, 1), date(2026, 11, 10)))
        self.assertFalse(is_available(self.accommodation, date(2026, 11, 14), date(2026, 11, 20)))
        self.assertTrue(is_available(self.accommodation, date(2026, 11, 15), date(2026, 11, 20)))

        Unavailability.objects.create(
            accommodation=self.accommodation,
            start_date=date(2026, 12, 1),
            end_date=None,
            reason="Indefinite closure",
        )
        self.assertTrue(is_available(self.accommodation, date(2026, 11, 20), date(2026, 12, 1)))
        self.assertFalse(is_available(self.accommodation, date(2026, 12, 1), date(2026, 12, 5)))
        self.assertFalse(is_available(self.accommodation, date(2027, 3, 1), date(2027, 3, 10)))

    def test_request_linked_unavailability_tracks_active_maintenance_status(self):
        category = IncidentCategory.objects.create(name="Plumbing", target_hours=24)
        request = MaintenanceRequest.objects.create(
            request_number="MAINT-AVAIL-1",
            student=self.student,
            residence=self.residence,
            accommodation=self.accommodation,
            category=category,
            description="Leaking pipe",
            urgency=UrgencyLevel.HIGH,
            status=RequestStatus.IN_PROGRESS,
        )
        Unavailability.objects.create(
            accommodation=self.accommodation,
            request=request,
            start_date=date(2026, 11, 1),
            reason="Repair in progress",
        )
        stay = (date(2026, 11, 10), date(2026, 11, 12))
        self.assertFalse(is_available(self.accommodation, *stay))

        request.status = RequestStatus.RESOLVED
        request.save(update_fields=["status"])
        self.assertTrue(is_available(self.accommodation, *stay))

    def test_rate_selection_boundaries_missing_and_overlapping(self):
        general = Rate.objects.create(
            residence=self.residence,
            type=self.room_type,
            unit=PeriodUnit.WEEK,
            amount=Decimal("250.00"),
            valid_from=date(2026, 9, 1),
            valid_to=date(2027, 6, 30),
        )
        narrow_period = Rate.objects.create(
            residence=self.residence,
            type=self.room_type,
            academic_period=self.period,
            unit=PeriodUnit.WEEK,
            amount=Decimal("230.00"),
            valid_from=date(2026, 9, 1),
            valid_to=date(2026, 12, 31),
        )
        # Exact boundary: last night is 2026-12-31 for [2026-09-01, 2027-01-01)
        self.assertEqual(
            select_rate(
                self.accommodation,
                date(2026, 9, 1),
                date(2027, 1, 1),
                academic_period=self.period,
            ),
            narrow_period,
        )
        # Without academic_period, general rate wins
        self.assertEqual(
            select_rate(self.accommodation, date(2026, 9, 1), date(2026, 10, 1)),
            general,
        )
        # Stay extending past all rates returns None
        self.assertIsNone(
            select_rate(self.accommodation, date(2026, 9, 1), date(2027, 7, 2))
        )
        with self.assertRaises(ValidationError):
            estimate_cost(self.accommodation, date(2026, 9, 1), date(2027, 7, 2))

    def test_estimate_cost_weekly_monthly_partial_and_discount(self):
        weekly = Rate.objects.create(
            residence=self.residence,
            type=self.room_type,
            unit=PeriodUnit.WEEK,
            amount=Decimal("210.00"),
            valid_from=date(2026, 9, 1),
            valid_to=date(2027, 6, 30),
        )
        # 10 nights at 210/week = 300.00
        self.assertEqual(
            estimate_cost(weekly, date(2026, 9, 1), date(2026, 9, 11)),
            Decimal("300.00"),
        )
        monthly = Rate.objects.create(
            residence=self.residence,
            type=self.room_type,
            unit=PeriodUnit.MONTH,
            amount=Decimal("1000.00"),
            discount_percent=Decimal("10.00"),
            valid_from=date(2026, 9, 1),
            valid_to=date(2027, 6, 30),
        )
        # 15 nights at 1000/30 = 500.00, minus 10% = 450.00
        self.assertEqual(
            estimate_cost(monthly, date(2026, 9, 1), date(2026, 9, 16)),
            Decimal("450.00"),
        )
        # Full calendar month is billed at the full amount, matching finance.
        self.assertEqual(
            estimate_cost(monthly, date(2027, 2, 1), date(2027, 3, 1)),
            Decimal("900.00"),
        )
        # The short final period is prorated against February's 28 days.
        self.assertEqual(
            estimate_cost(monthly, date(2027, 2, 1), date(2027, 2, 15)),
            Decimal("450.00"),
        )
