from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role
from apps.agreements.models import InspectionKind, RightToRentCheck
from apps.agreements.services import (
    accept_agreement,
    create_agreement,
    record_inspection,
    record_right_to_rent_check,
    send_agreement,
)
from apps.bookings.services import confirm, create_offer
from apps.finance.models import Deposit, Payment
from apps.finance.services import (
    allocate_payment,
    generate_invoices,
    invoice_outstanding,
    record_deposit_receipt,
)
from apps.operations.models import (
    Complaint,
    ComplaintType,
    IncidentCategory,
    MaintenanceRequest,
    Message,
    RequestStatus,
    UrgencyLevel,
)
from apps.operations.services import create_work_order, triage_maintenance_request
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
from apps.students.models import (
    AcademicPeriod,
    Application,
    ApplicationStatus,
    CheckStatus,
    DocumentType,
    Guarantor,
    Student,
    University,
)
from apps.students.services import (
    add_application_choice,
    attach_guarantor_to_application,
    decide_application,
    review_application_guarantor,
    review_document,
    submit_application,
    upload_document,
)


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
        officer = ensure_user("officer@demo.lsl", "Oliver", "Officer", "accommodation_officer")
        res_mgr = ensure_user("residence@demo.lsl", "Rachel", "Residence", "residence_manager")
        finance_user = ensure_user("finance@demo.lsl", "Felix", "Finance", "finance")
        maint_user = ensure_user("maintenance@demo.lsl", "Martin", "Maintenance", "maintenance")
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
        guarantor, _ = Guarantor.objects.get_or_create(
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

        # Seed a representative end-to-end lifecycle on CAM-102 so dashboards
        # and reports show live data immediately after seeding (leaving CAM-101
        # available for fresh walkthroughs and end-to-end tests).
        if not Application.objects.filter(student=student, academic_period=period).exists():
            studio_room = Accommodation.objects.get(code="CAM-102")
            app = Application.objects.create(
                student=student,
                academic_period=period,
                arrival_date=date(2026, 9, 15),
                end_date=date(2027, 6, 30),
                max_budget=Decimal("400.00"),
                status=ApplicationStatus.DRAFT,
            )
            add_application_choice(
                app, choice_rank=1, type=studio_room.type, residence=camden
            )
            guarantor_link = attach_guarantor_to_application(app, guarantor)
            passport_doc = upload_document(
                student,
                application=app,
                doc_type=DocumentType.PASSPORT,
                uploaded_file=SimpleUploadedFile("demo_passport.txt", b"demo-passport"),
            )
            enrol_doc = upload_document(
                student,
                application=app,
                doc_type=DocumentType.PROOF_OF_ENROLMENT,
                uploaded_file=SimpleUploadedFile("demo_enrolment.txt", b"demo-enrolment"),
            )
            gid_doc = upload_document(
                student,
                application=app,
                guarantor=guarantor,
                doc_type=DocumentType.GUARANTOR_ID,
                uploaded_file=SimpleUploadedFile("demo_gid.txt", b"demo-gid"),
            )
            submit_application(app, actor=student_user)
            decide_application(
                app, status=ApplicationStatus.UNDER_REVIEW, staff_user=officer
            )
            review_document(
                passport_doc, staff_user=officer, status=CheckStatus.ACCEPTED
            )
            review_document(
                enrol_doc, staff_user=officer, status=CheckStatus.ACCEPTED
            )
            review_document(gid_doc, staff_user=officer, status=CheckStatus.ACCEPTED)
            review_application_guarantor(
                guarantor_link, staff_user=officer, status=CheckStatus.ACCEPTED
            )
            decide_application(
                app, status=ApplicationStatus.ACCEPTED, staff_user=officer
            )

            booking = create_offer(
                app,
                studio_room,
                start_date=date(2026, 9, 15),
                end_date=date(2027, 6, 30),
                expires_in_days=14,
                actor=officer,
            )
            confirm(booking, actor=student_user)
            agreement = create_agreement(booking, actor=officer)
            send_agreement(agreement, actor=officer)
            accept_agreement(agreement, actor=student_user)

            if not RightToRentCheck.objects.filter(
                agreement=agreement, student=student
            ).exists():
                record_right_to_rent_check(
                    agreement,
                    student=student,
                    actor=officer,
                    check_date=date(2026, 9, 14),
                    method="Share code",
                    result="Passed",
                    evidence=passport_doc,
                )

            record_inspection(
                booking,
                kind=InspectionKind.CHECK_IN,
                actor=officer,
                keys_count=1,
                access_card_ref="CARD-102",
                items=[{"item_name": "Desk", "item_condition": "good"}],
            )

            deposit, _ = Deposit.objects.get_or_create(
                booking=booking,
                defaults={"amount_required": Decimal("500.00")},
            )
            if deposit.amount_received is None:
                record_deposit_receipt(
                    deposit,
                    amount=Decimal("500.00"),
                    received_on=date(2026, 9, 15),
                    actor=finance_user,
                )

            created_invoices = generate_invoices(
                agreement, through_date=date(2026, 9, 29), actor=finance_user
            )
            for inv in created_invoices:
                inv.issued_at = timezone.now()
                inv.save(update_fields=["issued_at"])
            if created_invoices:
                first_inv = created_invoices[0]
                due = invoice_outstanding(first_inv)
                if due > 0 and not Payment.objects.filter(
                    receipt_number="RCPT-SEED-001"
                ).exists():
                    payment = Payment.objects.create(
                        student=student,
                        recorded_by=finance_user,
                        paid_on=date(2026, 9, 16),
                        amount=due,
                        method="bank_transfer",
                        reference="SEED-TRANSFER-1",
                        receipt_number="RCPT-SEED-001",
                    )
                    allocate_payment(
                        payment, [(first_inv, due)], actor=finance_user
                    )

        if not MaintenanceRequest.objects.filter(
            request_number="MR-SEED-001"
        ).exists():
            plumbing = IncidentCategory.objects.get(name="Plumbing")
            studio_room = Accommodation.objects.get(code="CAM-102")
            mr = MaintenanceRequest.objects.create(
                request_number="MR-SEED-001",
                student=student,
                residence=camden,
                accommodation=studio_room,
                category=plumbing,
                description="Slow drain in bathroom sink.",
                urgency=UrgencyLevel.MEDIUM,
                status=RequestStatus.NEW,
            )
            triage_maintenance_request(
                mr, status=RequestStatus.TO_ASSESS, actor=res_mgr
            )
            create_work_order(mr, technician=maint_user, actor=res_mgr)

        if not Complaint.objects.filter(
            student=student, description="Evening noise near the main stairwell."
        ).exists():
            noise_type = ComplaintType.objects.get(name="Noise")
            Complaint.objects.create(
                student=student,
                residence=camden,
                type=noise_type,
                description="Evening noise near the main stairwell.",
                status=RequestStatus.NEW,
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo data seeded successfully. Password for demo users: {DEMO_PASSWORD}"
            )
        )
