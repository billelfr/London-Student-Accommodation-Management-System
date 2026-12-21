"""Read-only maintenance and complaint summaries for staff reports."""

from datetime import timedelta

from django.db.models import Count, DateTimeField, DurationField, ExpressionWrapper, F, Value
from django.utils import timezone

from .models import Complaint, MaintenanceRequest, RequestStatus, WorkOrder


OPEN_STATUSES = (
    RequestStatus.NEW,
    RequestStatus.TO_ASSESS,
    RequestStatus.SCHEDULED,
    RequestStatus.IN_PROGRESS,
    RequestStatus.WAITING,
)

TERMINAL_STATUSES = (
    RequestStatus.RESOLVED,
    RequestStatus.CLOSED,
    RequestStatus.REJECTED,
)


def requests_with_deadline():
    """Add the request SLA deadline: creation time plus category target hours."""
    target = ExpressionWrapper(
        F("category__target_hours") * Value(timedelta(hours=1), output_field=DurationField()),
        output_field=DurationField(),
    )
    return MaintenanceRequest.objects.annotate(
        deadline=ExpressionWrapper(
            F("created_at") + target,
            output_field=DateTimeField(),
        )
    )


def operations_report(*, now=None, include_complaints=True):
    """Return active request, work-order, and optionally complaint summaries."""
    now = now or timezone.now()
    active_requests = requests_with_deadline().filter(status__in=OPEN_STATUSES)
    overdue_requests = active_requests.filter(deadline__lt=now)
    request_summary = {
        "open_count": active_requests.count(),
        "overdue_count": overdue_requests.count(),
        "unassigned_count": active_requests.filter(work_orders__isnull=True).count(),
        "by_status": list(
            active_requests.values("status")
            .annotate(count=Count("pk"))
            .order_by("status")
        ),
        "by_urgency": list(
            active_requests.values("urgency")
            .annotate(count=Count("pk"))
            .order_by("urgency")
        ),
    }

    active_work_orders = WorkOrder.objects.filter(
        request__status__in=OPEN_STATUSES,
        work_done="",
    )
    overdue_work_orders = active_work_orders.filter(
        scheduled_at__isnull=False,
        scheduled_at__lt=now,
    ).select_related(
        "request__student__user", "request__residence", "technician"
    ).order_by("scheduled_at", "pk")
    work_order_summary = {
        "open_count": active_work_orders.count(),
        "overdue_count": overdue_work_orders.count(),
        "overdue": overdue_work_orders[:10],
    }

    complaint_summary = None
    if include_complaints:
        complaints = Complaint.objects.select_related("residence", "type")
        open_complaints = complaints.exclude(status__in=TERMINAL_STATUSES)
        complaint_summary = {
            "total_count": complaints.count(),
            "open_count": open_complaints.count(),
            "by_status": list(
                complaints.values("status")
                .annotate(count=Count("pk"))
                .order_by("status")
            ),
            "by_type": list(
                open_complaints.values("type__name")
                .annotate(count=Count("pk"))
                .order_by("type__name")
            ),
            "oldest_open": open_complaints.order_by("created_at", "pk")[:10],
        }

    return {
        "now": now,
        "requests": request_summary,
        "overdue_requests": overdue_requests.select_related(
            "student__user", "residence", "category"
        ).order_by("deadline", "pk")[:10],
        "work_orders": work_order_summary,
        "complaints": complaint_summary,
    }
