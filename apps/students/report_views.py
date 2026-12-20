from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.accounts.permissions import role_required
from apps.properties.models import AccommodationType, Residence

from . import reports
from .models import AcademicPeriod, ApplicationStatus
from .services import get_or_create_student_profile
from .views import STAFF_ROLES


def _parse_pk(value):
    return int(value) if value.isdigit() else None


def _bars(pairs, total):
    """Rows for a table with a share-of-total bar."""
    return [
        {
            "label": label,
            "count": count,
            "percent": round(100 * count / total) if total else 0,
        }
        for label, count in pairs
    ]


@login_required
@role_required(*STAFF_ROLES)
def application_report(request):
    status = request.GET.get("status", "")
    if status not in ApplicationStatus.values:
        status = ""
    period_pk = _parse_pk(request.GET.get("academic_period", ""))
    residence_pk = _parse_pk(request.GET.get("residence", ""))
    type_pk = _parse_pk(request.GET.get("type", ""))
    borough = request.GET.get("borough", "").strip()

    report = reports.application_report(
        academic_period=AcademicPeriod.objects.filter(pk=period_pk).first(),
        status=status or None,
        borough=borough or None,
        residence=Residence.objects.filter(pk=residence_pk).first(),
        accommodation_type=AccommodationType.objects.filter(pk=type_pk).first(),
    )
    total = report["total"]
    return render(
        request,
        "students/application_report.html",
        {
            "report": report,
            "status_rows": _bars(
                [(label, count) for _, label, count in report["by_status"]], total
            ),
            "type_rows": _bars(report["by_type"], total),
            "borough_rows": _bars(report["by_borough"], total),
            "residence_rows": _bars(report["by_residence"], total),
            "statuses": ApplicationStatus.choices,
            "academic_periods": AcademicPeriod.objects.order_by("-start_date"),
            "residences": Residence.objects.order_by("name"),
            "types": AccommodationType.objects.order_by("name"),
            "selected_status": status,
            "selected_period": str(period_pk) if period_pk else "",
            "selected_residence": str(residence_pk) if residence_pk else "",
            "selected_type": str(type_pk) if type_pk else "",
            "borough": borough,
        },
    )


@login_required
@role_required("student")
def my_application_status(request):
    student = get_or_create_student_profile(request.user)
    return render(
        request,
        "students/my_application_status.html",
        {"summary": reports.student_status_summary(student)},
    )
