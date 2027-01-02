from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.bookings.models import Booking, BookingStatus
from apps.finance.models import Payment
from apps.finance.reporting import invoices_with_totals
from apps.operations.models import Complaint, Favourite, MaintenanceRequest, Message, RequestStatus
from apps.operations.reporting import requests_with_deadline
from apps.properties.models import Accommodation, UnitStatus
from apps.properties.services import occupancy_summary
from apps.students.models import Application, ApplicationStatus
from apps.students.services import get_or_create_student_profile


# Role-scoped shortcut catalog used by the Section 0 Favourites feature.
# Keys are stored in operations.Favourite.feature_key.
FEATURE_CATALOG = {
    "new_application": {
        "label": "New application",
        "url_name": "students:application_create",
        "roles": ("student",),
    },
    "my_applications": {
        "label": "My applications",
        "url_name": "students:application_list",
        "roles": ("student",),
    },
    "my_bookings": {
        "label": "My bookings",
        "url_name": "bookings:my_bookings",
        "roles": ("student",),
    },
    "my_invoices": {
        "label": "My invoices",
        "url_name": "finance:my_invoices",
        "roles": ("student",),
    },
    "new_maintenance_request": {
        "label": "Report maintenance issue",
        "url_name": "operations:request_create",
        "roles": ("student",),
    },
    "my_complaints": {
        "label": "My complaints",
        "url_name": "operations:my_complaints",
        "roles": ("student",),
    },
    "messages": {
        "label": "Messages",
        "url_name": "operations:message_list",
        "roles": (
            "student",
            "accommodation_officer",
            "residence_manager",
            "finance",
            "maintenance",
            "reception",
            "manager",
        ),
    },
    "staff_applications": {
        "label": "Applications queue",
        "url_name": "students:staff_application_list",
        "roles": ("accommodation_officer", "residence_manager", "manager"),
    },
    "bookings": {
        "label": "Bookings",
        "url_name": "bookings:booking_list",
        "roles": ("accommodation_officer", "residence_manager", "manager"),
    },
    "agreements": {
        "label": "Agreements",
        "url_name": "agreements:list",
        "roles": ("accommodation_officer", "residence_manager", "manager"),
    },
    "add_accommodation": {
        "label": "Add accommodation unit",
        "url_name": "properties:accommodation_create",
        "roles": ("accommodation_officer", "residence_manager", "manager"),
    },
    "check_availability": {
        "label": "Check availability",
        "url_name": "properties:accommodation_list",
        "roles": ("accommodation_officer", "residence_manager", "manager"),
    },
    "property_report": {
        "label": "Property report",
        "url_name": "properties:property_report",
        "roles": ("accommodation_officer", "residence_manager", "manager"),
    },
    "application_report": {
        "label": "Application report",
        "url_name": "students:application_report",
        "roles": ("accommodation_officer", "residence_manager", "manager"),
    },
    "invoices": {
        "label": "Invoices",
        "url_name": "finance:invoice_list",
        "roles": ("finance", "manager"),
    },
    "payments": {
        "label": "Payments",
        "url_name": "finance:payment_list",
        "roles": ("finance", "manager"),
    },
    "deposits": {
        "label": "Deposits",
        "url_name": "finance:deposit_list",
        "roles": ("finance", "manager"),
    },
    "finance_report": {
        "label": "Finance report",
        "url_name": "finance:report",
        "roles": ("finance", "manager"),
    },
    "maintenance_queue": {
        "label": "Maintenance queue",
        "url_name": "operations:request_list",
        "roles": ("maintenance", "residence_manager", "manager"),
    },
    "complaints": {
        "label": "Complaints",
        "url_name": "operations:complaint_list",
        "roles": ("residence_manager", "manager"),
    },
    "operations_report": {
        "label": "Operations report",
        "url_name": "operations:report",
        "roles": ("maintenance", "residence_manager", "manager"),
    },
    "accounts": {
        "label": "Manage accounts",
        "url_name": "accounts:account_list",
        "roles": ("manager",),
    },
    "roles": {
        "label": "Manage roles",
        "url_name": "accounts:role_list",
        "roles": ("manager",),
    },
}

OPEN_REQUEST_STATUSES = (
    RequestStatus.NEW,
    RequestStatus.TO_ASSESS,
    RequestStatus.SCHEDULED,
    RequestStatus.IN_PROGRESS,
    RequestStatus.WAITING,
)


def available_features_for_user(user):
    if user.is_superuser:
        return {key: meta for key, meta in FEATURE_CATALOG.items()}
    role_name = user.role.name if user.role_id else None
    return {
        key: meta
        for key, meta in FEATURE_CATALOG.items()
        if role_name in meta["roles"]
    }


def _finance_kpis(today):
    live_issued = (
        invoices_with_totals()
        .filter(is_cancelled=False, issued_at__isnull=False)
        .values("due_date", "balance")
    )
    upcoming_cutoff = today + timedelta(days=14)
    unpaid_count = 0
    overdue_count = 0
    upcoming_due_count = 0
    total_outstanding = Decimal("0.00")

    for inv in live_issued:
        bal = inv["balance"]
        if bal > 0:
            unpaid_count += 1
            total_outstanding += bal
            if inv["due_date"] < today:
                overdue_count += 1
            elif inv["due_date"] <= upcoming_cutoff:
                upcoming_due_count += 1

    month_start = today.replace(day=1)
    payments_month = Payment.objects.filter(
        cancelled_at__isnull=True, paid_on__gte=month_start
    )
    payments_received_total = payments_month.aggregate(
        total=Sum("amount")
    )["total"] or Decimal("0.00")

    return {
        "upcoming_due_count": upcoming_due_count,
        "payments_received_count": payments_month.count(),
        "payments_received_total": payments_received_total,
        "unpaid_invoices_count": unpaid_count,
        "overdue_invoices_count": overdue_count,
        "total_outstanding_balance": total_outstanding,
    }


def _officer_kpis():
    return {
        "new_applications": Application.objects.filter(
            status=ApplicationStatus.SUBMITTED
        ).count(),
        "incomplete_files": Application.objects.filter(
            status__in=(ApplicationStatus.DRAFT, ApplicationStatus.INCOMPLETE)
        ).count(),
        "awaiting_decision": Application.objects.filter(
            status=ApplicationStatus.UNDER_REVIEW
        ).count(),
        "bookings_to_confirm": Booking.objects.filter(
            status=BookingStatus.OFFERED
        ).count(),
    }


def _residence_kpis(today, now):
    next_week = today + timedelta(days=7)
    open_requests = requests_with_deadline().filter(status__in=OPEN_REQUEST_STATUSES)
    overdue_count = sum(
        1 for req in open_requests if req.deadline and req.deadline < now
    )
    all_rooms = Accommodation.objects.all()
    occupancy = occupancy_summary(all_rooms, today)
    return {
        "total_rooms": all_rooms.count(),
        "lettable_rooms": occupancy["lettable_count"],
        "occupied_rooms": occupancy["occupied_lettable_count"],
        "occupancy_rate": occupancy["occupancy_rate"],
        "available_rooms": all_rooms.filter(
            status=UnitStatus.AVAILABLE
        ).count(),
        "unavailable_rooms": all_rooms.filter(
            status__in=(UnitStatus.MAINTENANCE, UnitStatus.UNAVAILABLE)
        ).count(),
        "scheduled_arrivals": Booking.objects.filter(
            status=BookingStatus.CONFIRMED,
            start_date__range=(today, next_week),
        ).count(),
        "scheduled_departures": Booking.objects.filter(
            status=BookingStatus.CONFIRMED,
            end_date__range=(today, next_week),
        ).count(),
        "open_incidents": open_requests.count(),
        "overdue_maintenance": overdue_count,
        "open_complaints": Complaint.objects.filter(
            status__in=OPEN_REQUEST_STATUSES
        ).count(),
    }


def _student_kpis(user):
    student = get_or_create_student_profile(user)
    latest_app = (
        Application.objects.filter(student=student).order_by("-id").first()
    )
    active_booking = (
        Booking.objects.filter(
            student=student,
            status__in=(BookingStatus.OFFERED, BookingStatus.CONFIRMED),
        )
        .select_related("accommodation")
        .order_by("-start_date")
        .first()
    )
    issued_invoices = (
        invoices_with_totals()
        .filter(
            agreement__booking__student=student,
            is_cancelled=False,
            issued_at__isnull=False,
            balance__gt=0,
        )
        .order_by("due_date")
    )
    upcoming_invoices = []
    student_balance = Decimal("0.00")
    for inv in issued_invoices:
        student_balance += inv.balance
        if len(upcoming_invoices) < 5:
            upcoming_invoices.append({"invoice": inv, "balance": inv.balance})

    ongoing_requests = (
        MaintenanceRequest.objects.filter(
            student=student, status__in=OPEN_REQUEST_STATUSES
        )
        .select_related("category")
        .order_by("-created_at")
    )
    return {
        "latest_application": latest_app,
        "active_booking": active_booking,
        "upcoming_invoices": upcoming_invoices,
        "student_balance": student_balance,
        "ongoing_requests_count": ongoing_requests.count(),
        "ongoing_requests": list(ongoing_requests[:5]),
    }


def build_dashboard_context(user):
    now = timezone.now()
    today = timezone.localdate()
    role_name = "superuser" if user.is_superuser else (user.role.name if user.role_id else None)

    allowed = available_features_for_user(user)
    favourites_qs = Favourite.objects.filter(user=user).order_by("position", "feature_key")
    favourites = [
        {
            "feature_key": fav.feature_key,
            "position": fav.position,
            "label": allowed[fav.feature_key]["label"],
            "url_name": allowed[fav.feature_key]["url_name"],
        }
        for fav in favourites_qs
        if fav.feature_key in allowed
    ]
    pinned_keys = {fav["feature_key"] for fav in favourites}
    available_to_add = [
        {"feature_key": key, "label": meta["label"]}
        for key, meta in allowed.items()
        if key not in pinned_keys
    ]

    recent_messages = list(
        Message.objects.filter(recipient=user).select_related("sender").order_by("-sent_at")[:5]
    )
    unread_messages_count = Message.objects.filter(
        recipient=user, read_at__isnull=True
    ).count()

    dashboard = {
        "dashboard_role": role_name,
        "dashboard_date": today,
        "favourites": favourites,
        "available_to_add": available_to_add,
        "recent_messages": recent_messages,
        "unread_messages_count": unread_messages_count,
    }

    if user.is_superuser or role_name == "manager":
        dashboard["officer_kpis"] = _officer_kpis()
        dashboard["residence_kpis"] = _residence_kpis(today, now)
        dashboard["finance_kpis"] = _finance_kpis(today)
    elif role_name == "accommodation_officer":
        dashboard["officer_kpis"] = _officer_kpis()
    elif role_name == "residence_manager":
        dashboard["residence_kpis"] = _residence_kpis(today, now)
    elif role_name == "finance":
        dashboard["finance_kpis"] = _finance_kpis(today)
    elif role_name == "maintenance":
        dashboard["residence_kpis"] = _residence_kpis(today, now)
    elif role_name == "student":
        dashboard["student_kpis"] = _student_kpis(user)

    return dashboard
