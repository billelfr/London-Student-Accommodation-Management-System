from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.loader import MigrationLoader
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.operations.models import AuditLog
from apps.properties.models import (
    Accommodation,
    AccommodationType,
    Building,
    Floor,
    Residence,
)
from apps.students.models import ApplicationStatus
from apps.students.services import create_application, register_student

from .models import Booking, BookingStatus
from .services import cancel, confirm, create_offer, decline


User = get_user_model()


class BookingServiceAndViewTests(TestCase):
    def setUp(self):
        self.student = register_student(
            email="henry@example.com",
            password="StrongPass123!",
            first_name="Henry",
            last_name="Clark",
        )
        self.other_student = register_student(
            email="ivy@example.com",
            password="StrongPass123!",
            first_name="Ivy",
            last_name="Young",
        )
        self.officer_role, _ = Role.objects.get_or_create(name="accommodation_officer")
        self.officer = User.objects.create_user(
            email="booking_officer@example.com",
            password="StrongPass123!",
            role=self.officer_role,
        )
        residence = Residence.objects.create(
            code="RES1",
            name="Camden House",
            address="1 Camden Road",
            borough="Camden",
            postcode="NW1 1AA",
        )
        building = Building.objects.create(residence=residence, name="Block A")
        floor = Floor.objects.create(building=building, floor_number=1)
        room_type = AccommodationType.objects.create(name="Ensuite", capacity=1)
        self.room = Accommodation.objects.create(
            code="RES1-A-101",
            floor=floor,
            type=room_type,
            room_number="101",
            capacity=1,
        )
        self.application = create_application(
            self.student,
            arrival_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        self.other_application = create_application(
            self.other_student,
            arrival_date=date(2026, 10, 1),
            end_date=date(2027, 5, 1),
        )
        self.application.status = ApplicationStatus.ACCEPTED
        self.application.save(update_fields=["status"])
        self.other_application.status = ApplicationStatus.ACCEPTED
        self.other_application.save(update_fields=["status"])

    def test_create_offer_and_confirm_and_prevent_overlap(self):
        booking = create_offer(self.application, self.room, actor=self.officer)
        self.assertEqual(booking.status, BookingStatus.OFFERED)

        # Overlapping offer for the same room must fail via ExclusionConstraint
        with self.assertRaises(ValidationError):
            create_offer(self.other_application, self.room, actor=self.officer)

        confirm(booking, actor=self.student.user)
        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.CONFIRMED)
        self.assertIsNotNone(booking.confirmed_at)

    def test_database_constraint_rejects_overlapping_active_bookings(self):
        first = Booking.objects.create(
            student=self.student,
            accommodation=self.room,
            application=self.application,
            start_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
            status=BookingStatus.OFFERED,
        )
        self.assertIsNotNone(first.pk)

        # save() does not run model validation, so this specifically proves the
        # PostgreSQL exclusion constraint protects writes at the database layer.
        with self.assertRaises(IntegrityError), transaction.atomic():
            Booking.objects.create(
                student=self.other_student,
                accommodation=self.room,
                application=self.other_application,
                start_date=date(2026, 10, 1),
                end_date=date(2027, 5, 1),
                status=BookingStatus.CONFIRMED,
            )

    def test_booking_migrations_order_dependencies_and_install_extension(self):
        self.assertEqual(connection.vendor, "postgresql")
        loader = MigrationLoader(connection)
        applied = loader.applied_migrations
        self.assertIn(("accounts", "0001_initial"), applied)
        self.assertIn(("bookings", "0002_initial"), applied)
        self.assertIn(("bookings", "0003_booking_booking_status_valid"), applied)

        booking_initial = loader.disk_migrations[("bookings", "0001_initial")]
        self.assertTrue(booking_initial.initial)
        booking_constraints = loader.disk_migrations[("bookings", "0002_initial")]
        dependencies = set(booking_constraints.dependencies)
        self.assertIn(("properties", "0001_initial"), dependencies)
        self.assertIn(("students", "0001_initial"), dependencies)

        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_extension WHERE extname = 'btree_gist'")
            self.assertIsNotNone(cursor.fetchone())

    def test_expired_offer_cannot_be_confirmed(self):
        booking = create_offer(self.application, self.room, actor=self.officer)
        booking.offer_expires_at = timezone.now() - timedelta(hours=1)
        booking.save(update_fields=["offer_expires_at"])

        with self.assertRaises(ValidationError):
            confirm(booking, actor=self.student.user)

        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.EXPIRED)
        audit = AuditLog.objects.get(
            action="booking_offer_expired", entity_id=booking.pk
        )
        self.assertIsNone(audit.user)
        self.assertEqual(
            audit.details, {"actor": "system", "source": "offer_confirmation"}
        )

    def test_creating_offer_only_sweeps_expired_offers_for_the_target_room(self):
        other_room = Accommodation.objects.create(
            code="RES1-A-102",
            floor=self.room.floor,
            type=self.room.type,
            room_number="102",
            capacity=1,
        )
        unrelated = create_offer(
            self.other_application, other_room, actor=self.officer
        )
        unrelated.offer_expires_at = timezone.now() - timedelta(hours=1)
        unrelated.save(update_fields=["offer_expires_at"])

        create_offer(self.application, self.room, actor=self.officer)

        unrelated.refresh_from_db()
        self.assertEqual(unrelated.status, BookingStatus.OFFERED)

    def test_non_accepted_application_cannot_receive_offer(self):
        self.application.status = ApplicationStatus.DRAFT
        self.application.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            create_offer(self.application, self.room, actor=self.officer)

        self.assertFalse(Booking.objects.filter(application=self.application).exists())

        self.client.force_login(self.officer)
        response = self.client.post(
            reverse("bookings:offer_create", args=[self.application.pk]),
            {
                "accommodation": self.room.pk,
                "start_date": self.application.arrival_date.isoformat(),
                "end_date": self.application.end_date.isoformat(),
                "expires_in_days": 7,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "accepted applications")
        self.assertFalse(Booking.objects.filter(application=self.application).exists())

    def test_decline_and_cancel_free_room(self):
        booking = create_offer(self.application, self.room, actor=self.officer)
        decline(booking, actor=self.student.user)
        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.DECLINED)

        new_offer = create_offer(self.other_application, self.room, actor=self.officer)
        cancel(new_offer, actor=self.officer)
        new_offer.refresh_from_db()
        self.assertEqual(new_offer.status, BookingStatus.CANCELLED)

    def test_booking_role_checks_and_student_accept_view(self):
        booking = create_offer(self.application, self.room, actor=self.officer)

        # Student forbidden from staff booking list
        self.client.force_login(self.student.user)
        self.assertEqual(
            self.client.get(reverse("bookings:booking_list")).status_code, 403
        )

        # Other student cannot see someone else's booking
        self.client.force_login(self.other_student.user)
        self.assertEqual(
            self.client.get(
                reverse("bookings:booking_detail", args=[booking.pk])
            ).status_code,
            404,
        )

        # Owning student accepts offer
        self.client.force_login(self.student.user)
        resp = self.client.post(reverse("bookings:offer_accept", args=[booking.pk]))
        self.assertRedirects(
            resp, reverse("bookings:booking_detail", args=[booking.pk])
        )
        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.CONFIRMED)

        # Officer can search bookings list
        self.client.force_login(self.officer)
        list_resp = self.client.get(
            reverse("bookings:booking_list"),
            {"q": "RES1-A-101", "status": BookingStatus.CONFIRMED},
        )
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "Henry Clark")
