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


def _with_percent(rows, total):
    return [
        {**row, "percent": round(100 * row["count"] / total) if total else 0}
        for row in rows
    ]


def operations_report(
    *,
    now=None,
    include_complaints=True,
    residence_id=None,
    category_id=None,
    urgency=None,
    date_from=None,
    date_to=None,
):
    """Return active request, work-order, and optionally complaint summaries.

    Optional filters:
    - ``residence_id`` filters maintenance requests, work orders, and complaints.
    - ``category_id`` and ``urgency`` filter maintenance requests and work orders.
    - ``date_from`` / ``date_to`` filter requests and complaints by ``created_at`` date.
    """
    now = now or timezone.now()
    active_requests = requests_with_deadline().filter(status__in=OPEN_STATUSES)
    if residence_id is not None:
        active_requests = active_requests.filter(residence_id=residence_id)
    if category_id is not None:
        active_requests = active_requests.filter(category_id=category_id)
    if urgency:
        active_requests = active_requests.filter(urgency=urgency)
    if date_from is not None:
        active_requests = active_requests.filter(created_at__date__gte=date_from)
    if date_to is not None:
        active_requests = active_requests.filter(created_at__date__lte=date_to)

    open_count = active_requests.count()
    overdue_requests = active_requests.filter(deadline__lt=now)
    by_status = list(
        active_requests.values("status")
        .annotate(count=Count("pk"))
        .order_by("status")
    )
    by_urgency = list(
        active_requests.values("urgency")
        .annotate(count=Count("pk"))
        .order_by("urgency")
    )
    request_summary = {
        "open_count": open_count,
        "overdue_count": overdue_requests.count(),
        "unassigned_count": active_requests.filter(work_orders__isnull=True).count(),
        "by_status": _with_percent(by_status, open_count),
        "by_urgency": _with_percent(by_urgency, open_count),
    }

    active_work_orders = WorkOrder.objects.filter(
        request__in=active_requests,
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
        if residence_id is not None:
            complaints = complaints.filter(residence_id=residence_id)
        if date_from is not None:
            complaints = complaints.filter(created_at__date__gte=date_from)
        if date_to is not None:
            complaints = complaints.filter(created_at__date__lte=date_to)

        total_complaints = complaints.count()
        open_complaints = complaints.exclude(status__in=TERMINAL_STATUSES)
        open_complaints_count = open_complaints.count()
        complaint_by_status = list(
            complaints.values("status")
            .annotate(count=Count("pk"))
            .order_by("status")
        )
        complaint_by_type = list(
            open_complaints.values("type__name")
            .annotate(count=Count("pk"))
            .order_by("type__name")
        )
        complaint_summary = {
            "total_count": total_complaints,
            "open_count": open_complaints_count,
            "by_status": _with_percent(complaint_by_status, total_complaints),
            "by_type": _with_percent(complaint_by_type, open_complaints_count),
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
