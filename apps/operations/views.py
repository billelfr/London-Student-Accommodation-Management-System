from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.dashboard import available_features_for_user
from apps.accounts.decorators import atomic_post
from apps.accounts.permissions import role_required
from apps.accounts.services import log_action
from apps.students.services import get_or_create_student_profile

from .forms import (
    ComplaintForm,
    ComplaintRatingForm,
    ComplaintResponseForm,
    MaintenanceFeedbackForm,
    MaintenanceRequestForm,
    MaintenanceTriageForm,
    WorkOrderForm,
    request_number,
)
from .models import (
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
from .reporting import OPEN_STATUSES, operations_report, requests_with_deadline
from .services import (
    create_work_order,
    respond_to_complaint,
    triage_maintenance_request,
    update_work_order,
)


# Must match the names created by `manage.py seed_roles`. The maintenance role
# deliberately has no access to complaints; those are a residence-management matter.
MAINTENANCE_ROLES = ("maintenance", "residence_manager", "manager")
COMPLAINT_ROLES = ("residence_manager", "manager")


def _parse_iso_date(value):
    if not value:
        return None
    from datetime import date as date_cls

    try:
        return date_cls.fromisoformat(value)
    except ValueError:
        return None


@login_required
@role_required(*MAINTENANCE_ROLES)
def report(request):
    from apps.properties.models import Residence

    role_name = getattr(getattr(request.user, "role", None), "name", None)
    include_complaints = request.user.is_superuser or role_name in COMPLAINT_ROLES

    residence_text = request.GET.get("residence", "").strip()
    residence_id = int(residence_text) if residence_text.isdigit() else None
    category_text = request.GET.get("category", "").strip()
    category_id = int(category_text) if category_text.isdigit() else None
    urgency = request.GET.get("urgency", "").strip()
    if urgency not in UrgencyLevel.values:
        urgency = ""
    date_from_text = request.GET.get("date_from", "").strip()
    date_to_text = request.GET.get("date_to", "").strip()
    date_from = _parse_iso_date(date_from_text)
    date_to = _parse_iso_date(date_to_text)

    context = operations_report(
        include_complaints=include_complaints,
        residence_id=residence_id,
        category_id=category_id,
        urgency=urgency or None,
        date_from=date_from,
        date_to=date_to,
    )
    context.update(
        {
            "residences": Residence.objects.order_by("name"),
            "categories": IncidentCategory.objects.order_by("name"),
            "urgencies": UrgencyLevel.choices,
            "selected_residence": str(residence_id) if residence_id is not None else "",
            "selected_category": str(category_id) if category_id is not None else "",
            "selected_urgency": urgency,
            "date_from_text": date_from.isoformat() if date_from else "",
            "date_to_text": date_to.isoformat() if date_to else "",
            "invalid_date_from": bool(date_from_text and date_from is None),
            "invalid_date_to": bool(date_to_text and date_to is None),
        }
    )
    return render(request, "operations/report.html", context)

# --------------------------------------------------------------------------- #
# Maintenance requests — student
# --------------------------------------------------------------------------- #


@login_required
@role_required("student")
def my_requests(request):
    student = get_or_create_student_profile(request.user)
    requests = (
        requests_with_deadline()
        .filter(student=student)
        .select_related("residence", "accommodation", "shared_facility", "category")
        .order_by("-created_at")
    )
    return render(
        request,
        "operations/my_requests.html",
        {"requests": requests, "now": timezone.now()},
    )


@login_required
@role_required("student")
@atomic_post
def request_create(request):
    student = get_or_create_student_profile(request.user)
    if request.method == "POST":
        form = MaintenanceRequestForm(request.POST)
        if form.is_valid():
            maintenance_request = form.save(commit=False)
            maintenance_request.student = student
            maintenance_request.request_number = request_number()
            maintenance_request.save()
            log_action(request.user, "maintenance_request_created", maintenance_request)
            messages.success(
                request,
                f"Request {maintenance_request.request_number} submitted.",
            )
            return redirect("operations:my_requests")
    else:
        form = MaintenanceRequestForm()
    return render(request, "operations/request_form.html", {"form": form})


@login_required
@role_required("student")
def my_request_detail(request, pk):
    student = get_or_create_student_profile(request.user)
    maintenance_request = get_object_or_404(
        requests_with_deadline().select_related(
            "residence", "accommodation", "shared_facility", "category"
        ),
        pk=pk,
        student=student,
    )
    can_give_feedback = maintenance_request.status in (
        RequestStatus.RESOLVED,
        RequestStatus.CLOSED,
    )
    feedback_form = (
        MaintenanceFeedbackForm(instance=maintenance_request)
        if can_give_feedback
        else None
    )
    return render(
        request,
        "operations/my_request_detail.html",
        {
            "request_obj": maintenance_request,
            "now": timezone.now(),
            "can_give_feedback": can_give_feedback,
            "feedback_form": feedback_form,
        },
    )


@login_required
@role_required("student")
@require_POST
@atomic_post
def request_feedback(request, pk):
    student = get_or_create_student_profile(request.user)
    maintenance_request = get_object_or_404(
        MaintenanceRequest, pk=pk, student=student
    )
    if maintenance_request.status not in (
        RequestStatus.RESOLVED,
        RequestStatus.CLOSED,
    ):
        messages.error(
            request,
            "You can confirm or rate a maintenance request only after it is resolved.",
        )
        return redirect("operations:my_request_detail", pk=maintenance_request.pk)

    form = MaintenanceFeedbackForm(request.POST, instance=maintenance_request)
    if form.is_valid():
        updated = form.save()
        log_action(
            request.user,
            "maintenance_request_feedback",
            updated,
            details={
                "student_confirmed": updated.student_confirmed,
                "rating": updated.rating,
            },
        )
        messages.success(request, "Thank you, your feedback has been saved.")
    else:
        messages.error(request, "Please check your feedback submission.")
    return redirect("operations:my_request_detail", pk=maintenance_request.pk)


@login_required
@role_required("student")
@require_POST
@atomic_post
def complaint_rate(request, pk):
    student = get_or_create_student_profile(request.user)
    complaint = get_object_or_404(Complaint, pk=pk, student=student)
    if complaint.status not in (RequestStatus.RESOLVED, RequestStatus.CLOSED):
        messages.error(
            request,
            "You can rate a complaint only after it is resolved or closed.",
        )
        return redirect("operations:my_complaints")
    form = ComplaintRatingForm(request.POST, instance=complaint)
    if form.is_valid():
        updated = form.save()
        log_action(
            request.user,
            "complaint_rated",
            updated,
            details={"rating": updated.rating},
        )
        messages.success(request, "Thank you for rating how your complaint was handled.")
    else:
        messages.error(request, "Enter a rating between 1 and 5.")
    return redirect("operations:my_complaints")


# --------------------------------------------------------------------------- #
# Maintenance requests — staff
# --------------------------------------------------------------------------- #


@login_required
@role_required(*MAINTENANCE_ROLES)
def request_list(request):
    query = request.GET.get("q", "").strip()
    residence = request.GET.get("residence", "").strip()
    category = request.GET.get("category", "").strip()
    urgency = request.GET.get("urgency", "").strip()
    status = request.GET.get("status", "").strip()
    technician = request.GET.get("technician", "").strip()
    state = request.GET.get("state", "").strip()

    now = timezone.now()
    requests = (
        requests_with_deadline()
        .select_related(
            "student__user", "residence", "accommodation", "category"
        )
        .order_by("-created_at")
    )

    if query:
        requests = requests.filter(
            Q(request_number__icontains=query)
            | Q(description__icontains=query)
            | Q(student__user__first_name__icontains=query)
            | Q(student__user__last_name__icontains=query)
            | Q(student__user__email__icontains=query)
            | Q(accommodation__code__icontains=query)
        )
    if residence:
        requests = requests.filter(residence_id=residence)
    if category:
        requests = requests.filter(category_id=category)
    if urgency in UrgencyLevel.values:
        requests = requests.filter(urgency=urgency)
    if status in RequestStatus.values:
        requests = requests.filter(status=status)
    if technician:
        requests = requests.filter(work_orders__technician_id=technician).distinct()
    if state == "open":
        requests = requests.filter(status__in=OPEN_STATUSES)
    elif state == "overdue":
        requests = requests.filter(status__in=OPEN_STATUSES, deadline__lt=now)
    elif state == "unassigned":
        requests = requests.filter(status__in=OPEN_STATUSES, work_orders__isnull=True)

    return render(
        request,
        "operations/request_list.html",
        {
            "requests": requests,
            "now": now,
            "query": query,
            "selected_residence": residence,
            "selected_category": category,
            "selected_urgency": urgency,
            "selected_status": status,
            "selected_technician": technician,
            "selected_state": state,
            "residences": _residence_choices(),
            "categories": IncidentCategory.objects.order_by("name"),
            "urgencies": UrgencyLevel.choices,
            "statuses": RequestStatus.choices,
            "technicians": _technician_choices(),
            "states": (
                ("open", "Open"),
                ("overdue", "Past target time"),
                ("unassigned", "No work order yet"),
            ),
        },
    )


def _residence_choices():
    from apps.properties.models import Residence

    return Residence.objects.order_by("name").values_list("id", "name")


def _technician_choices():
    from django.contrib.auth import get_user_model

    from .forms import TECHNICIAN_ROLE

    return (
        get_user_model()
        .objects.filter(role__name=TECHNICIAN_ROLE)
        .order_by("email")
        .values_list("id", "email")
    )


@login_required
@role_required(*MAINTENANCE_ROLES)
def request_detail(request, pk):
    maintenance_request = get_object_or_404(
        requests_with_deadline().select_related(
            "student__user",
            "residence",
            "accommodation",
            "shared_facility",
            "category",
        ),
        pk=pk,
    )
    return render(
        request,
        "operations/request_detail.html",
        {
            "request_obj": maintenance_request,
            "work_orders": maintenance_request.work_orders.select_related(
                "technician"
            ).order_by("id"),
            "triage_form": MaintenanceTriageForm(instance=maintenance_request),
            "now": timezone.now(),
        },
    )


@login_required
@role_required(*MAINTENANCE_ROLES)
def request_triage(request, pk):
    maintenance_request = get_object_or_404(
        requests_with_deadline().select_related(
            "student__user",
            "residence",
            "accommodation",
            "shared_facility",
            "category",
        ),
        pk=pk,
    )
    if request.method == "POST":
        form = MaintenanceTriageForm(request.POST, instance=maintenance_request)
        if form.is_valid():
            deadline = maintenance_request.deadline
            maintenance_request.refresh_from_db()
            maintenance_request.deadline = deadline
            try:
                triage_maintenance_request(
                    maintenance_request,
                    category=form.cleaned_data["category"],
                    urgency=form.cleaned_data["urgency"],
                    status=form.cleaned_data["status"],
                    description=form.cleaned_data["description"],
                    actor=request.user,
                )
            except ValidationError as exc:
                form.add_error("status", exc.message)
            else:
                messages.success(request, "Request updated.")
                return redirect("operations:request_detail", pk=maintenance_request.pk)


        return render(
            request,
            "operations/request_detail.html",
            {
                "request_obj": maintenance_request,
                "work_orders": maintenance_request.work_orders.select_related(
                    "technician"
                ).order_by("id"),
                "triage_form": form,
                "now": timezone.now(),
            },
        )
    return redirect("operations:request_detail", pk=maintenance_request.pk)


@login_required
@role_required(*MAINTENANCE_ROLES)
def work_order_create(request, pk):
    maintenance_request = get_object_or_404(MaintenanceRequest, pk=pk)
    if request.method == "POST":
        form = WorkOrderForm(request.POST)
        if form.is_valid():
            try:
                create_work_order(
                    maintenance_request,
                    actor=request.user,
                    **form.cleaned_data,
                )
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, "Work order created.")
                return redirect("operations:request_detail", pk=maintenance_request.pk)

    else:
        form = WorkOrderForm()
    return render(
        request,
        "operations/work_order_form.html",
        {"form": form, "request_obj": maintenance_request, "work_order": None},
    )


@login_required
@role_required(*MAINTENANCE_ROLES)
def work_order_edit(request, pk, work_order_pk):
    maintenance_request = get_object_or_404(MaintenanceRequest, pk=pk)
    work_order = get_object_or_404(
        WorkOrder, pk=work_order_pk, request=maintenance_request
    )
    if request.method == "POST":
        form = WorkOrderForm(request.POST, instance=work_order)
        if form.is_valid():
            work_order.refresh_from_db()
            try:
                update_work_order(
                    work_order,
                    actor=request.user,
                    **form.cleaned_data,
                )
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, "Work order updated.")
                return redirect("operations:request_detail", pk=maintenance_request.pk)
    else:
        form = WorkOrderForm(instance=work_order)
    return render(
        request,
        "operations/work_order_form.html",
        {
            "form": form,
            "request_obj": maintenance_request,
            "work_order": work_order,
        },
    )


# --------------------------------------------------------------------------- #
# Complaints
# --------------------------------------------------------------------------- #


@login_required
@role_required("student")
def my_complaints(request):
    student = get_or_create_student_profile(request.user)
    complaints = (
        student.complaints.select_related("residence", "type")
        .order_by("-created_at")
    )
    return render(
        request, "operations/my_complaints.html", {"complaints": complaints}
    )


@login_required
@role_required("student")
@atomic_post
def complaint_create(request):
    student = get_or_create_student_profile(request.user)
    if request.method == "POST":
        form = ComplaintForm(request.POST)
        if form.is_valid():
            complaint = form.save(commit=False)
            complaint.student = student
            complaint.save()
            log_action(request.user, "complaint_created", complaint)
            messages.success(request, "Complaint submitted.")
            return redirect("operations:my_complaints")
    else:
        form = ComplaintForm()
    return render(request, "operations/complaint_form.html", {"form": form})


@login_required
@role_required(*COMPLAINT_ROLES)
def complaint_list(request):
    query = request.GET.get("q", "").strip()
    residence = request.GET.get("residence", "").strip()
    complaint_type = request.GET.get("type", "").strip()
    status = request.GET.get("status", "").strip()

    complaints = Complaint.objects.select_related(
        "student__user", "residence", "type", "handled_by"
    ).order_by("-created_at")

    if query:
        complaints = complaints.filter(
            Q(description__icontains=query)
            | Q(student__user__first_name__icontains=query)
            | Q(student__user__last_name__icontains=query)
            | Q(student__user__email__icontains=query)
        )
    if residence:
        complaints = complaints.filter(residence_id=residence)
    if complaint_type:
        complaints = complaints.filter(type_id=complaint_type)
    if status in RequestStatus.values:
        complaints = complaints.filter(status=status)

    return render(
        request,
        "operations/complaint_list.html",
        {
            "complaints": complaints,
            "query": query,
            "selected_residence": residence,
            "selected_type": complaint_type,
            "selected_status": status,
            "residences": _residence_choices(),
            "types": ComplaintType.objects.order_by("name"),
            "statuses": RequestStatus.choices,
        },
    )


@login_required
@role_required(*COMPLAINT_ROLES)
def complaint_detail(request, pk):
    complaint = get_object_or_404(
        Complaint.objects.select_related(
            "student__user", "residence", "type", "handled_by"
        ),
        pk=pk,
    )
    if request.method == "POST":
        form = ComplaintResponseForm(request.POST, instance=complaint)
        if form.is_valid():
            complaint.refresh_from_db()
            try:
                respond_to_complaint(
                    complaint,
                    status=form.cleaned_data["status"],
                    response=form.cleaned_data["response"],
                    actor=request.user,
                )
            except ValidationError as exc:
                form.add_error("status", exc.message)
            else:
                messages.success(request, "Complaint updated.")
                return redirect("operations:complaint_detail", pk=complaint.pk)
    else:
        form = ComplaintResponseForm(instance=complaint)

    return render(
        request,
        "operations/complaint_detail.html",
        {"complaint": complaint, "form": form},
    )


# --------------------------------------------------------------------------- #
# Messages & Favourites (Section 0)
# --------------------------------------------------------------------------- #


@login_required
def message_list(request):
    inbox = Message.objects.filter(recipient=request.user).select_related("sender").order_by("-sent_at")
    unread_count = inbox.filter(read_at__isnull=True).count()
    selected_message = inbox.first()
    return render(
        request,
        "operations/message_list.html",
        {
            "inbox": inbox,
            "unread_count": unread_count,
            "message_obj": selected_message,
            "is_detail_view": False,
        },
    )


@login_required
def message_detail(request, pk):
    msg = get_object_or_404(
        Message.objects.select_related("sender"), pk=pk, recipient=request.user
    )
    if msg.read_at is None:
        msg.read_at = timezone.now()
        msg.save(update_fields=["read_at"])
    inbox = Message.objects.filter(recipient=request.user).select_related("sender").order_by("-sent_at")
    unread_count = inbox.filter(read_at__isnull=True).count()
    return render(
        request,
        "operations/message_detail.html",
        {
            "message_obj": msg,
            "inbox": inbox,
            "unread_count": unread_count,
            "is_detail_view": True,
        },
    )


@login_required
@require_POST
def message_mark_read(request, pk):
    msg = get_object_or_404(Message, pk=pk, recipient=request.user)
    if msg.read_at is None:
        msg.read_at = timezone.now()
        msg.save(update_fields=["read_at"])
    return redirect("operations:message_list")


@login_required
@require_POST
def favourite_add(request):
    feature_key = request.POST.get("feature_key", "").strip()
    allowed = available_features_for_user(request.user)
    if feature_key not in allowed:
        messages.error(request, "That shortcut is not available for your role.")
        return redirect("home")

    if not Favourite.objects.filter(user=request.user, feature_key=feature_key).exists():
        max_pos = Favourite.objects.filter(user=request.user).aggregate(
            max_pos=Max("position")
        )["max_pos"]
        next_pos = 1 if max_pos is None else max_pos + 1
        Favourite.objects.create(
            user=request.user, feature_key=feature_key, position=next_pos
        )
        messages.success(request, f"Pinned '{allowed[feature_key]['label']}'.")
    return redirect("home")


@login_required
@require_POST
def favourite_remove(request, feature_key):
    Favourite.objects.filter(user=request.user, feature_key=feature_key).delete()
    return redirect("home")


@login_required
@require_POST
def favourite_move(request, feature_key):
    direction = request.POST.get("direction", "").strip()
    favs = list(
        Favourite.objects.filter(user=request.user).order_by("position", "feature_key")
    )
    idx = next((i for i, f in enumerate(favs) if f.feature_key == feature_key), None)
    if idx is None:
        return redirect("home")
    if direction == "up" and idx > 0:
        favs[idx - 1], favs[idx] = favs[idx], favs[idx - 1]
    elif direction == "down" and idx < len(favs) - 1:
        favs[idx + 1], favs[idx] = favs[idx], favs[idx + 1]
    else:
        return redirect("home")

    for pos, fav in enumerate(favs, start=1):
        if fav.position != pos:
            fav.position = pos
            fav.save(update_fields=["position"])
    return redirect("home")
