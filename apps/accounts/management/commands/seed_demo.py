from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import Role
from apps.operations.models import ComplaintType, IncidentCategory, Message
from apps.properties.models import (
    Accommodation,
    AccommodationType,
    Building,
    Facility,
    Floor,
    GuarantorPolicy,
    PeriodUnit,
    Rate,
    Residence,
    SharedFacility,
    UnitStatus,
)
from apps.students.models import AcademicPeriod, Guarantor, Student, University


DEMO_PASSWORD = "DemoPassword123!"


class Command(BaseCommand):
    help = "Seeds idempotent demo data for London Student Living."

    @transaction.atomic
    def handle(self, *args, **options):
        call_command("seed_roles", verbosity=0)
        User = get_user_model()

        def ensure_user(email, first_name, last_name, role_name):
            role = Role.objects.get(name=role_name)
            user, created = User.objects.get_or_create(
                email=email,
                defaults={
                    "first_name": first_name,
                    "last_name": last_name,
                    "role": role,
                    "is_active": True,
                },
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save(update_fields=["password"])
            return user

        manager = ensure_user("manager@demo.lsl", "Maya", "Manager", "manager")
        ensure_user("officer@demo.lsl", "Oliver", "Officer", "accommodation_officer")
        res_mgr = ensure_user("residence@demo.lsl", "Rachel", "Residence", "residence_manager")
        ensure_user("finance@demo.lsl", "Felix", "Finance", "finance")
        ensure_user("maintenance@demo.lsl", "Martin", "Maintenance", "maintenance")
        ensure_user("reception@demo.lsl", "Rita", "Reception", "reception")
        student_user = ensure_user("student@demo.lsl", "Sam", "Student", "student")

        ucl, _ = University.objects.get_or_create(
            name="University College London",
            defaults={
                "address": "Gower St, London WC1E 6BT",
                "website": "https://www.ucl.ac.uk",
            },
        )
        University.objects.get_or_create(
            name="King's College London",
            defaults={
                "address": "Strand, London WC2R 2LS",
                "website": "https://www.kcl.ac.uk",
            },
        )

        period, _ = AcademicPeriod.objects.get_or_create(
            name="2026/27 Academic Year",
            defaults={
                "start_date": date(2026, 9, 14),
                "end_date": date(2027, 6, 30),
            },
        )

        student, _ = Student.objects.get_or_create(
            user=student_user,
            defaults={
                "university": ucl,
                "academic_period": period,
                "current_address": "12 Bloomsbury Way, London",
                "student_number": "UCL-2026-0001",
                "course": "BSc Computer Science",
                "study_level": "Undergraduate",
                "course_start_date": date(2026, 9, 21),
                "intended_arrival_date": date(2026, 9, 15),
                "emergency_name": "Claire Student",
                "emergency_phone": "+442079460123",
                "emergency_relation": "Parent",
            },
        )
        Guarantor.objects.get_or_create(
            student=student,
            full_name="Claire Student",
            defaults={
                "relationship": "Parent",
                "address": "44 High Street, Oxford",
                "email": "claire.student@example.com",
                "phone": "+442079460123",
            },
        )

        camden, _ = Residence.objects.get_or_create(
            code="CAM",
            defaults={
                "name": "Camden House",
                "address": "15 Camden High St, London",
                "borough": "Camden",
                "postcode": "NW1 7JE",
                "phone": "+442079460200",
                "email": "camden@demo.lsl",
                "manager": res_mgr,
                "is_active": True,
            },
        )
        greenwich, _ = Residence.objects.get_or_create(
            code="GRN",
            defaults={
                "name": "Greenwich Wharf",
                "address": "8 Peninsula Walk, London",
                "borough": "Greenwich",
                "postcode": "SE10 0AX",
                "phone": "+442079460201",
                "email": "greenwich@demo.lsl",
                "manager": res_mgr,
                "is_active": True,
            },
        )

        ensuite, _ = AccommodationType.objects.get_or_create(
            name="En-suite Room",
            defaults={
                "capacity": 1,
                "indicative_area": Decimal("16.50"),
                "private_bathroom": True,
                "furniture": "Double bed, desk, wardrobe",
                "is_accessible": False,
                "included_services": "Wi-Fi, water, heating, electricity",
                "guarantor_rule": GuarantorPolicy.OPTIONAL,
            },
        )
        studio, _ = AccommodationType.objects.get_or_create(
            name="Independent Studio",
            defaults={
                "capacity": 1,
                "indicative_area": Decimal("24.00"),
                "private_bathroom": True,
                "furniture": "Double bed, kitchenette, desk, wardrobe",
                "is_accessible": True,
                "included_services": "Wi-Fi, water, heating, electricity",
                "guarantor_rule": GuarantorPolicy.OPTIONAL,
            },
        )

        wifi, _ = Facility.objects.get_or_create(name="High-speed Wi-Fi")
        study, _ = Facility.objects.get_or_create(name="Study Room")
        SharedFacility.objects.get_or_create(
            residence=camden,
            facility=study,
            name="Camden Study Room A",
            defaults={"is_bookable": True},
        )

        for res, prefix, acct_type, rate_amount in (
            (camden, "CAM-101", ensuite, Decimal("280.00")),
            (camden, "CAM-102", studio, Decimal("360.00")),
            (greenwich, "GRN-201", ensuite, Decimal("250.00")),
        ):
            building, _ = Building.objects.get_or_create(residence=res, name="Main Block")
            floor, _ = Floor.objects.get_or_create(building=building, floor_number=1)
            room, _ = Accommodation.objects.get_or_create(
                code=prefix,
                defaults={
                    "floor": floor,
                    "type": acct_type,
                    "room_number": prefix.split("-")[1],
                    "capacity": 1,
                    "area": acct_type.indicative_area,
                    "private_bathroom": acct_type.private_bathroom,
                    "is_accessible": acct_type.is_accessible,
                    "reference_weekly_rate": rate_amount,
                    "available_from": date(2026, 9, 1),
                    "status": UnitStatus.AVAILABLE,
                },
            )
            room.facilities.add(wifi)
            Rate.objects.get_or_create(
                residence=res,
                type=acct_type,
                academic_period=period,
                defaults={
                    "unit": PeriodUnit.WEEK,
                    "amount": rate_amount,
                    "deposit_amount": Decimal("500.00"),
                    "valid_from": date(2026, 9, 1),
                    "valid_to": date(2027, 8, 31),
                    "bills_included": True,
                    "included_bills": "Wi-Fi, water, electricity, heating",
                },
            )

        for name, target_hours in (
            ("Plumbing", 24),
            ("Electricity", 12),
            ("Heating", 24),
            ("General Repair", 72),
        ):
            IncidentCategory.objects.get_or_create(
                name=name, defaults={"target_hours": target_hours}
            )
        for name in ("Noise", "Cleanliness", "Billing", "Service Quality"):
            ComplaintType.objects.get_or_create(name=name)

        Message.objects.get_or_create(
            recipient=student_user,
            subject="Welcome to London Student Living",
            defaults={
                "sender": manager,
                "body": "Welcome! Complete your profile and submit an accommodation application to get started.",
            },
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo data seeded successfully. Password for demo users: {DEMO_PASSWORD}"
            )
        )
