from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.services import log_action
from apps.properties.services import (
    clear_maintenance_unavailability,
    set_maintenance_unavailability,
)

from .models import Complaint, MaintenanceRequest, RequestStatus, WorkOrder


ACTIVE_MAINTENANCE_STATUSES = {
    RequestStatus.NEW,
    RequestStatus.TO_ASSESS,
    RequestStatus.SCHEDULED,
    RequestStatus.IN_PROGRESS,
    RequestStatus.WAITING,
}

TERMINAL_MAINTENANCE_STATUSES = {
    RequestStatus.RESOLVED,
    RequestStatus.CLOSED,
    RequestStatus.REJECTED,
}

MAINTENANCE_TRANSITIONS = {
    RequestStatus.NEW: {
        RequestStatus.TO_ASSESS,
        RequestStatus.SCHEDULED,
        RequestStatus.IN_PROGRESS,
        RequestStatus.WAITING,
        RequestStatus.REJECTED,
    },
    RequestStatus.TO_ASSESS: {
        RequestStatus.SCHEDULED,
        RequestStatus.IN_PROGRESS,
        RequestStatus.WAITING,
        RequestStatus.RESOLVED,
        RequestStatus.REJECTED,
    },
    RequestStatus.SCHEDULED: {
        RequestStatus.IN_PROGRESS,
        RequestStatus.WAITING,
        RequestStatus.RESOLVED,
        RequestStatus.REJECTED,
    },
    RequestStatus.IN_PROGRESS: {
        RequestStatus.WAITING,
        RequestStatus.RESOLVED,
        RequestStatus.CLOSED,
        RequestStatus.REJECTED,
    },
    RequestStatus.WAITING: {
        RequestStatus.SCHEDULED,
        RequestStatus.IN_PROGRESS,
        RequestStatus.RESOLVED,
        RequestStatus.REJECTED,
    },
    RequestStatus.RESOLVED: {
        RequestStatus.CLOSED,
        RequestStatus.IN_PROGRESS,
    },
    RequestStatus.CLOSED: set(),
    RequestStatus.REJECTED: set(),
}

COMPLAINT_TRANSITIONS = {
    RequestStatus.NEW: {
        RequestStatus.TO_ASSESS,
        RequestStatus.IN_PROGRESS,
        RequestStatus.WAITING,
        RequestStatus.RESOLVED,
        RequestStatus.REJECTED,
    },
    RequestStatus.TO_ASSESS: {
        RequestStatus.IN_PROGRESS,
        RequestStatus.WAITING,
        RequestStatus.RESOLVED,
        RequestStatus.REJECTED,
    },
    RequestStatus.IN_PROGRESS: {
        RequestStatus.WAITING,
        RequestStatus.RESOLVED,
        RequestStatus.CLOSED,
        RequestStatus.REJECTED,
    },
    RequestStatus.WAITING: {
        RequestStatus.IN_PROGRESS,
        RequestStatus.RESOLVED,
        RequestStatus.REJECTED,
    },
    RequestStatus.RESOLVED: {
        RequestStatus.CLOSED,
        RequestStatus.IN_PROGRESS,
    },
    RequestStatus.CLOSED: set(),
    RequestStatus.REJECTED: set(),
}


def _validate_transition(current_status, new_status, allowed_map, label):
    if new_status == current_status:
        return
    allowed = allowed_map.get(current_status, set())
    if new_status not in allowed:
        raise ValidationError(
            f"Cannot transition {label} from '{current_status}' to '{new_status}'."
        )


def _sync_unavailability(request_obj, *, actor=None, start_date=None):
    """Keep properties.Unavailability aligned with a MaintenanceRequest's status."""
    if request_obj.accommodation_id is None:
        return
    if request_obj.status in (
        RequestStatus.SCHEDULED,
        RequestStatus.IN_PROGRESS,
        RequestStatus.WAITING,
    ):
        set_maintenance_unavailability(
            request_obj.accommodation,
            request=request_obj,
            start_date=start_date or timezone.localdate(),
            end_date=None,
            reason=f"Maintenance {request_obj.request_number}: {request_obj.category.name}",
            actor=actor,
        )
    elif request_obj.status in TERMINAL_MAINTENANCE_STATUSES:
        clear_maintenance_unavailability(request_obj, actor=actor)


def _validate_work_order_assignment(technician, external_provider):
    if bool(technician) == bool((external_provider or "").strip()):
        raise ValidationError("Assign exactly one technician or external provider.")


@transaction.atomic
def triage_maintenance_request(
    request_obj: MaintenanceRequest,
    *,
    category=None,
    urgency=None,
    status=None,
    description=None,
    internal_triage_note=None,
    actor,
    block_start_date=None,
) -> MaintenanceRequest:
    old_status = request_obj.status
    new_status = status if status is not None else old_status
    _validate_transition(old_status, new_status, MAINTENANCE_TRANSITIONS, "maintenance request")

    if category is not None:
        request_obj.category = category
    if urgency is not None:
        request_obj.urgency = urgency
    if description is not None:
        request_obj.description = description
    if internal_triage_note is not None:
        request_obj.internal_triage_note = internal_triage_note
    request_obj.status = new_status

    if new_status in (RequestStatus.RESOLVED, RequestStatus.CLOSED):
        if request_obj.resolved_at is None:
            request_obj.resolved_at = timezone.now()
    elif new_status in ACTIVE_MAINTENANCE_STATUSES and old_status in TERMINAL_MAINTENANCE_STATUSES:
        request_obj.resolved_at = None

    request_obj.save()
    _sync_unavailability(request_obj, actor=actor, start_date=block_start_date)
    log_action(
        actor,
        "maintenance_request_triaged",
        request_obj,
        details={"old_status": old_status, "new_status": new_status},
    )
    return request_obj


@transaction.atomic
def create_work_order(
    request_obj: MaintenanceRequest,
    *,
    technician=None,
    external_provider="",
    scheduled_at=None,
    diagnosis="",
    work_done="",
    duration_minutes=None,
    observations="",
    actor,
) -> WorkOrder:
    _validate_work_order_assignment(technician, external_provider)
    if request_obj.status in TERMINAL_MAINTENANCE_STATUSES:
        raise ValidationError("Reopen the maintenance request before creating a work order.")

    work_order = WorkOrder.objects.create(
        request=request_obj,
        technician=technician,
        external_provider=(external_provider or "").strip(),
        scheduled_at=scheduled_at,
        diagnosis=diagnosis,
        work_done=work_done,
        duration_minutes=duration_minutes,
        observations=observations,
    )

    if scheduled_at and request_obj.status in (RequestStatus.NEW, RequestStatus.TO_ASSESS):
        triage_maintenance_request(
            request_obj,
            status=RequestStatus.SCHEDULED,
            actor=actor,
            block_start_date=timezone.localdate(scheduled_at),
        )
    log_action(actor, "work_order_created", work_order)
    return work_order


@transaction.atomic
def update_work_order(
    work_order: WorkOrder,
    *,
    actor,
    **fields,
) -> WorkOrder:
    technician = fields.get("technician", work_order.technician)
    provider = fields.get("external_provider", work_order.external_provider) or ""
    _validate_work_order_assignment(technician, provider)
    if work_order.request.status in TERMINAL_MAINTENANCE_STATUSES:
        raise ValidationError("Reopen the maintenance request before editing its work order.")

    for key, value in fields.items():
        setattr(work_order, key, value)
    work_order.save()

    if work_order.scheduled_at and work_order.request.status in (
        RequestStatus.NEW,
        RequestStatus.TO_ASSESS,
    ):
        triage_maintenance_request(
            work_order.request,
            status=RequestStatus.SCHEDULED,
            actor=actor,
            block_start_date=timezone.localdate(work_order.scheduled_at),
        )
    elif work_order.scheduled_at and work_order.request.status in (
        RequestStatus.SCHEDULED,
        RequestStatus.IN_PROGRESS,
        RequestStatus.WAITING,
    ) and work_order.request.accommodation_id is not None:
        set_maintenance_unavailability(
            work_order.request.accommodation,
            request=work_order.request,
            start_date=timezone.localdate(work_order.scheduled_at),
            reason=(
                f"Maintenance {work_order.request.request_number}: "
                f"{work_order.request.category.name}"
            ),
            actor=actor,
        )
    log_action(actor, "work_order_updated", work_order)
    return work_order


@transaction.atomic
def respond_to_complaint(
    complaint: Complaint,
    *,
    status,
    response="",
    actor,
) -> Complaint:
    old_status = complaint.status
    _validate_transition(old_status, status, COMPLAINT_TRANSITIONS, "complaint")

    cleaned_response = (response or "").strip()
    if status in (RequestStatus.RESOLVED, RequestStatus.CLOSED) and not cleaned_response:
        raise ValidationError("Write a response before resolving or closing a complaint.")

    complaint.status = status
    complaint.response = cleaned_response
    if actor is not None and complaint.handled_by_id is None:
        complaint.handled_by = actor

    if status in (RequestStatus.RESOLVED, RequestStatus.CLOSED):
        if complaint.resolved_at is None:
            complaint.resolved_at = timezone.now()
    elif status in ACTIVE_MAINTENANCE_STATUSES and old_status in TERMINAL_MAINTENANCE_STATUSES:
        complaint.resolved_at = None

    complaint.save()
    log_action(
        actor,
        "complaint_updated",
        complaint,
        details={"old_status": old_status, "new_status": status},
    )
    return complaint
