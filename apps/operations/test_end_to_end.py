from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.agreements.models import AgreementStatus, InspectionKind, RightToRentCheck
from apps.agreements.services import (
    accept_agreement,
    create_agreement,
    record_inspection,
    send_agreement,
)
from apps.bookings.models import BookingStatus
from apps.bookings.services import confirm, create_offer
from apps.finance.models import Deposit, Invoice, Payment
from apps.finance.services import (
    allocate_payment,
    generate_invoices,
    invoice_outstanding,
    record_deposit_receipt,
    refund_deposit,
)
from apps.operations.models import (
    AuditLog,
    Complaint,
    ComplaintType,
    Favourite,
    IncidentCategory,
    MaintenanceRequest,
    Message,
    RequestStatus,
    UrgencyLevel,
)
from apps.operations.services import (
    create_work_order,
    respond_to_complaint,
    triage_maintenance_request,
)
from apps.properties.models import Accommodation, Residence, UnitStatus
from apps.students.models import (
    AcademicPeriod,
    Application,
    ApplicationStatus,
    CheckStatus,
    DocumentType,
    Guarantor,
    Student,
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


User = get_user_model()


class BackendEndToEndTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)

    def _user(self, email):
        return User.objects.get(email=email)

    def test_seed_demo_is_idempotent(self):
        before = (
            User.objects.count(),
            Residence.objects.count(),
            Accommodation.objects.count(),
            Message.objects.count(),
            Application.objects.count(),
            MaintenanceRequest.objects.count(),
            Complaint.objects.count(),
            Invoice.objects.count(),
            Payment.objects.count(),
            Deposit.objects.count(),
        )
        call_command("seed_demo", verbosity=0)
        after = (
            User.objects.count(),
            Residence.objects.count(),
            Accommodation.objects.count(),
            Message.objects.count(),
            Application.objects.count(),
            MaintenanceRequest.objects.count(),
            Complaint.objects.count(),
            Invoice.objects.count(),
            Payment.objects.count(),
            Deposit.objects.count(),
        )
        self.assertEqual(before, after)
        self.assertGreaterEqual(MaintenanceRequest.objects.count(), 1)
        self.assertGreaterEqual(Invoice.objects.count(), 1)
        self.assertGreaterEqual(Application.objects.count(), 1)

    def test_role_dashboards_favourites_and_messages(self):
        student = self._user("student@demo.lsl")
        self.client.force_login(student)

        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("student_kpis", response.context)
        self.assertGreaterEqual(response.context["unread_messages_count"], 1)

        # Pin two shortcuts, reorder, remove one
        self.client.post(
            reverse("operations:favourite_add"), {"feature_key": "new_application"}
        )
        self.client.post(
            reverse("operations:favourite_add"), {"feature_key": "my_invoices"}
        )
        self.assertEqual(
            list(
                Favourite.objects.filter(user=student)
                .order_by("position")
                .values_list("feature_key", flat=True)
            ),
            ["new_application", "my_invoices"],
        )
        self.client.post(
            reverse("operations:favourite_move", args=["my_invoices"]),
            {"direction": "up"},
        )
        self.assertEqual(
            list(
                Favourite.objects.filter(user=student)
                .order_by("position")
                .values_list("feature_key", flat=True)
            ),
            ["my_invoices", "new_application"],
        )
        self.client.post(
            reverse("operations:favourite_remove", args=["my_invoices"])
        )
        self.assertEqual(Favourite.objects.filter(user=student).count(), 1)

        # Reject shortcut not allowed for role
        self.client.post(
            reverse("operations:favourite_add"), {"feature_key": "accounts"}
        )
        self.assertFalse(
            Favourite.objects.filter(user=student, feature_key="accounts").exists()
        )

        # Messages inbox and reading marks message as read
        msg = Message.objects.get(
            recipient=student, subject="Welcome to London Student Living"
        )
        self.assertIsNone(msg.read_at)
        resp = self.client.get(reverse("operations:message_detail", args=[msg.pk]))
        self.assertEqual(resp.status_code, 200)
        msg.refresh_from_db()
        self.assertIsNotNone(msg.read_at)

        # Staff dashboards expose their role KPIs (including with open maintenance)
        for email, expected_key in (
            ("officer@demo.lsl", "officer_kpis"),
            ("residence@demo.lsl", "residence_kpis"),
            ("maintenance@demo.lsl", "residence_kpis"),
            ("finance@demo.lsl", "finance_kpis"),
            ("manager@demo.lsl", "finance_kpis"),
        ):
            self.client.force_login(self._user(email))
            res = self.client.get(reverse("home"))
            self.assertEqual(res.status_code, 200)
            self.assertIn(expected_key, res.context)

    def test_full_demo_lifecycle_end_to_end(self):
        student_user = self._user("student@demo.lsl")
        student = Student.objects.get(user=student_user)
        officer = self._user("officer@demo.lsl")
        finance_user = self._user("finance@demo.lsl")
        maint_user = self._user("maintenance@demo.lsl")
        res_mgr = self._user("residence@demo.lsl")
        period = AcademicPeriod.objects.first()
        room = Accommodation.objects.get(code="CAM-101")
        residence = room.floor.building.residence

        # 1. Application submission & officer review/acceptance
        app = Application.objects.create(
            student=student,
            academic_period=period,
            arrival_date=date(2026, 9, 15),
            end_date=date(2026, 10, 13),
            max_budget=Decimal("320.00"),
            status=ApplicationStatus.DRAFT,
        )
        add_application_choice(app, choice_rank=1, type=room.type, residence=residence)
        guarantor = Guarantor.objects.get(student=student)
        guarantor_link = attach_guarantor_to_application(app, guarantor)
        passport_doc = upload_document(
            student,
            application=app,
            doc_type=DocumentType.PASSPORT,
            uploaded_file=SimpleUploadedFile("passport.txt", b"passport-demo"),
        )
        enrol_doc = upload_document(
            student,
            application=app,
            doc_type=DocumentType.PROOF_OF_ENROLMENT,
            uploaded_file=SimpleUploadedFile("enrolment.txt", b"enrolment-demo"),
        )
        gid_doc = upload_document(
            student,
            application=app,
            guarantor=guarantor,
            doc_type=DocumentType.GUARANTOR_ID,
            uploaded_file=SimpleUploadedFile("gid.txt", b"gid-demo"),
        )
        submit_application(app, actor=student_user)
        app.refresh_from_db()
        self.assertEqual(app.status, ApplicationStatus.SUBMITTED)
        decide_application(app, status=ApplicationStatus.UNDER_REVIEW, staff_user=officer)
        review_document(passport_doc, staff_user=officer, status=CheckStatus.ACCEPTED)
        review_document(enrol_doc, staff_user=officer, status=CheckStatus.ACCEPTED)
        review_document(gid_doc, staff_user=officer, status=CheckStatus.ACCEPTED)
        review_application_guarantor(
            guarantor_link, staff_user=officer, status=CheckStatus.ACCEPTED
        )
        decide_application(app, status=ApplicationStatus.ACCEPTED, staff_user=officer)

        # 2. Offer & student booking confirmation
        booking = create_offer(
            app,
            room,
            start_date=date(2026, 9, 15),
            end_date=date(2026, 10, 13),
            expires_in_days=7,
            actor=officer,
        )
        self.assertEqual(booking.status, BookingStatus.OFFERED)
        confirm(booking, actor=student_user)
        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.CONFIRMED)

        # 3. Agreement create -> send -> accept
        agreement = create_agreement(booking, actor=officer)
        send_agreement(agreement, actor=officer)
        accept_agreement(agreement, actor=student_user)
        agreement.refresh_from_db()
        self.assertEqual(agreement.status, AgreementStatus.ACCEPTED)

        # 4. Right to Rent check via HTTP view
        self.client.force_login(officer)
        rtr_resp = self.client.post(
            reverse("agreements:right_to_rent_create", args=[agreement.pk]),
            {
                "student": student.pk,
                "check_date": "2026-09-14",
                "method": "Share code",
                "result": "Passed",
            },
        )
        self.assertEqual(rtr_resp.status_code, 302)
        self.assertTrue(
            RightToRentCheck.objects.filter(agreement=agreement, student=student).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(action="right_to_rent_checked").exists()
        )

        # 5. Check-in inspection
        record_inspection(
            booking,
            kind=InspectionKind.CHECK_IN,
            actor=officer,
            keys_count=1,
            access_card_ref="CARD-101",
            items=[{"item_name": "Desk", "item_condition": "good"}],
        )
        room.refresh_from_db()
        agreement.refresh_from_db()
        self.assertEqual(room.status, UnitStatus.OCCUPIED)
        self.assertEqual(agreement.status, AgreementStatus.ACTIVE)

        # 6. Finance: generate invoice, issue, record payment, allocate, PDF & CSV exports
        created_invoices = generate_invoices(
            agreement, through_date=date(2026, 9, 22), actor=finance_user
        )
        self.assertTrue(created_invoices)
        invoice = created_invoices[0]
        invoice.issued_at = timezone.now()
        invoice.save(update_fields=["issued_at"])
        due_before = invoice_outstanding(invoice)
        self.assertGreater(due_before, 0)

        payment = Payment.objects.create(
            student=student,
            recorded_by=finance_user,
            paid_on=date(2026, 9, 16),
            amount=due_before,
            method="bank_transfer",
            reference="REF-DEMO-1",
            receipt_number="RCPT-DEMO-001",
        )
        allocate_payment(payment, [(invoice, due_before)], actor=finance_user)
        self.assertEqual(invoice_outstanding(invoice), Decimal("0.00"))

        self.client.force_login(student_user)
        inv_pdf = self.client.get(reverse("finance:invoice_pdf", args=[invoice.pk]))
        self.assertEqual(inv_pdf.status_code, 200)
        self.assertEqual(inv_pdf["Content-Type"], "application/pdf")
        self.assertTrue(inv_pdf.content.startswith(b"%PDF-1.4"))

        pay_pdf = self.client.get(reverse("finance:payment_receipt_pdf", args=[payment.pk]))
        self.assertEqual(pay_pdf.status_code, 200)
        self.assertTrue(pay_pdf.content.startswith(b"%PDF-1.4"))

        self.client.force_login(finance_user)
        csv_resp = self.client.get(reverse("finance:invoice_export_csv"))
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn(invoice.invoice_number, csv_resp.content.decode("utf-8"))

        # 7. Maintenance request -> triage -> work order -> resolve -> student feedback
        category = IncidentCategory.objects.first()
        mr = MaintenanceRequest.objects.create(
            request_number="MR-DEMO-001",
            student=student,
            residence=residence,
            accommodation=room,
            category=category,
            description="Leaky tap in bathroom",
            urgency=UrgencyLevel.MEDIUM,
        )
        triage_maintenance_request(mr, status=RequestStatus.TO_ASSESS, actor=res_mgr)
        create_work_order(mr, technician=maint_user, actor=res_mgr)
        triage_maintenance_request(mr, status=RequestStatus.RESOLVED, actor=maint_user)

        self.client.force_login(student_user)
        fb_resp = self.client.post(
            reverse("operations:request_feedback", args=[mr.pk]),
            {"student_confirmed": "True", "rating": "5", "feedback": "Fixed fast!"},
        )
        self.assertEqual(fb_resp.status_code, 302)
        mr.refresh_from_db()
        self.assertTrue(mr.student_confirmed)
        self.assertEqual(mr.rating, 5)

        # Complaint rating after resolution
        ctype = ComplaintType.objects.first()
        complaint = Complaint.objects.create(
            student=student,
            residence=residence,
            type=ctype,
            description="Hallway noise at night",
        )
        respond_to_complaint(
            complaint,
            status=RequestStatus.RESOLVED,
            response="Security team notified.",
            actor=res_mgr,
        )
        rate_resp = self.client.post(
            reverse("operations:complaint_rate", args=[complaint.pk]),
            {"rating": "4"},
        )
        self.assertEqual(rate_resp.status_code, 302)
        complaint.refresh_from_db()
        self.assertEqual(complaint.rating, 4)

        # 8. Check-out inspection & security deposit refund
        record_inspection(
            booking,
            kind=InspectionKind.CHECK_OUT,
            actor=officer,
            keys_count=1,
            access_card_ref="CARD-101",
            items=[{"item_name": "Desk", "item_condition": "good"}],
        )
        booking.refresh_from_db()
        agreement.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.COMPLETED)
        self.assertEqual(agreement.status, AgreementStatus.COMPLETED)

        deposit = Deposit.objects.create(booking=booking, amount_required=Decimal("500.00"))
        record_deposit_receipt(
            deposit, amount=Decimal("500.00"), received_on=date(2026, 9, 15), actor=finance_user
        )
        refund_deposit(
            deposit, amount=Decimal("500.00"), refunded_on=date(2026, 10, 14), actor=finance_user
        )
        deposit.refresh_from_db()
        self.assertEqual(deposit.amount_refunded, Decimal("500.00"))

    def test_reporting_occupancy_charts_and_filters(self):
        camden = Residence.objects.get(code="CAM")
        greenwich = Residence.objects.get(code="GRN")
        plumbing = IncidentCategory.objects.get(name="Plumbing")

        # Dashboard occupancy rate
        self.client.force_login(self._user("residence@demo.lsl"))
        home_resp = self.client.get(reverse("home"))
        self.assertEqual(home_resp.status_code, 200)
        res_kpis = home_resp.context["residence_kpis"]
        self.assertEqual(res_kpis["total_rooms"], 3)
        self.assertIn("occupancy_rate", res_kpis)
        self.assertIn("lettable_rooms", res_kpis)

        # Property report occupancy rate matches dashboard for the same date
        self.client.force_login(self._user("officer@demo.lsl"))
        prop_today = self.client.get(reverse("properties:property_report"))
        self.assertEqual(prop_today.status_code, 200)
        self.assertEqual(
            prop_today.context["occupancy_rate"], res_kpis["occupancy_rate"]
        )
        prop_resp = self.client.get(
            reverse("properties:property_report"), {"as_of": "2026-09-20"}
        )
        self.assertEqual(prop_resp.status_code, 200)
        self.assertIsNotNone(prop_resp.context["occupancy_rate"])
        self.assertEqual(len(prop_resp.context["occupancy_rows"]), 3)
        self.assertContains(prop_resp, "Occupancy rate")

        # Finance report unfiltered shows received/unapplied and payment bars
        self.client.force_login(self._user("finance@demo.lsl"))
        fin_all = self.client.get(reverse("finance:report"))
        self.assertEqual(fin_all.status_code, 200)
        self.assertFalse(fin_all.context["payments"]["residence_filtered"])
        self.assertIsNotNone(fin_all.context["payments"]["received"])
        self.assertEqual(len(fin_all.context["payment_bars"]), 2)

        # Finance report residence filter reports only attributable allocations
        fin_cam = self.client.get(
            reverse("finance:report"),
            {
                "residence": camden.pk,
                "date_from": "2026-09-01",
                "date_to": "2026-10-31",
            },
        )
        self.assertEqual(fin_cam.status_code, 200)
        self.assertGreaterEqual(fin_cam.context["invoices"]["invoice_count"], 1)
        self.assertEqual(len(fin_cam.context["billing_bars"]), 3)
        self.assertTrue(fin_cam.context["payments"]["residence_filtered"])
        self.assertIsNone(fin_cam.context["payments"]["received"])
        self.assertIsNone(fin_cam.context["payments"]["unapplied"])
        self.assertEqual(fin_cam.context["payment_bars"], [])

        fin_grn = self.client.get(
            reverse("finance:report"), {"residence": greenwich.pk}
        )
        self.assertEqual(fin_grn.status_code, 200)
        self.assertEqual(fin_grn.context["invoices"]["invoice_count"], 0)

        fin_invalid = self.client.get(
            reverse("finance:report"), {"date_from": "not-a-date", "date_to": "bad"}
        )
        self.assertEqual(fin_invalid.status_code, 200)
        self.assertTrue(fin_invalid.context["invalid_date_from"])
        self.assertTrue(fin_invalid.context["invalid_date_to"])

        # Operations report filters and chart percentages
        self.client.force_login(self._user("residence@demo.lsl"))
        ops_cam = self.client.get(
            reverse("operations:report"),
            {
                "residence": camden.pk,
                "category": plumbing.pk,
                "urgency": UrgencyLevel.MEDIUM,
            },
        )
        self.assertEqual(ops_cam.status_code, 200)
        self.assertGreaterEqual(ops_cam.context["requests"]["open_count"], 1)
        self.assertIn("percent", ops_cam.context["requests"]["by_status"][0])
        self.assertIn("percent", ops_cam.context["requests"]["by_urgency"][0])

        ops_grn = self.client.get(
            reverse("operations:report"), {"residence": greenwich.pk}
        )
        self.assertEqual(ops_grn.status_code, 200)
        self.assertEqual(ops_grn.context["requests"]["open_count"], 0)
        self.assertEqual(ops_grn.context["complaints"]["total_count"], 0)

        ops_invalid = self.client.get(
            reverse("operations:report"),
            {"urgency": "bogus", "date_from": "bad-date"},
        )
        self.assertEqual(ops_invalid.status_code, 200)
        self.assertEqual(ops_invalid.context["selected_urgency"], "")
        self.assertTrue(ops_invalid.context["invalid_date_from"])
