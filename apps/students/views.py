from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import role_required

from .forms import (
    ApplicationChoiceForm,
    ApplicationDecisionForm,
    ApplicationForm,
    ApplicationGuarantorForm,
    CheckStatusReviewForm,
    DocumentUploadForm,
    GuarantorForm,
    StudentProfileForm,
    StudentSignUpForm,
    UserContactForm,
)
from .models import (
    AcademicPeriod,
    Application,
    ApplicationChoice,
    ApplicationGuarantor,
    ApplicationStatus,
    Document,
    Guarantor,
    Student,
    University,
)
from .services import (
    EDITABLE_APPLICATION_STATUSES,
    add_application_choice,
    attach_guarantor_to_application,
    create_application,
    create_guarantor,
    decide_application,
    delete_guarantor,
    get_or_create_student_profile,
    register_student,
    remove_application_choice,
    review_application_guarantor,
    review_document,
    submit_application,
    update_application,
    update_guarantor,
    update_student_profile,
    upload_document,
    withdraw_application,
)


STAFF_ROLES = ("accommodation_officer", "residence_manager", "manager")


from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import role_required

from .forms import (
    ApplicationChoiceForm,
    ApplicationDecisionForm,
    ApplicationForm,
    ApplicationGuarantorForm,
    CheckStatusReviewForm,
    DocumentUploadForm,
    GuarantorForm,
    StudentProfileForm,
    StudentSignUpForm,
    UserContactForm,
)
from .models import (
    AcademicPeriod,
    Application,
    ApplicationChoice,
    ApplicationGuarantor,
    ApplicationStatus,
    Document,
    Guarantor,
    Student,
    University,
)
from .services import (
    EDITABLE_APPLICATION_STATUSES,
    add_application_choice,
    attach_guarantor_to_application,
    create_application,
    create_guarantor,
    decide_application,
    delete_guarantor,
    get_or_create_student_profile,
    register_student,
    remove_application_choice,
    review_application_guarantor,
    review_document,
    submit_application,
    update_application,
    update_guarantor,
    update_student_profile,
    upload_document,
    withdraw_application,
)


STAFF_ROLES = ("accommodation_officer", "residence_manager", "manager")


def signup(request):
    if request.user.is_authenticated:
        return redirect("home")

    if request.method == "POST":
        form = StudentSignUpForm(request.POST)
        if form.is_valid():
            student = register_student(
                email=form.cleaned_data["email"],
                password=form.cleaned_data["password1"],
                first_name=form.cleaned_data["first_name"],
                last_name=form.cleaned_data["last_name"],
                phone=form.cleaned_data["phone"],
            )
            login(request, student.user)
            messages.success(
                request, "Your student account has been created. Complete your profile."
            )
            return redirect("students:profile_edit")
    else:
        form = StudentSignUpForm()

    return render(request, "students/signup.html", {"form": form})


@login_required
@role_required("student")
def profile(request):
    student = get_or_create_student_profile(request.user)
    guarantors = student.guarantors.all().order_by("full_name")
    return render(
        request,
        "students/profile.html",
        {"student": student, "guarantors": guarantors},
    )


@login_required
@role_required("student")
def profile_edit(request):
    student = get_or_create_student_profile(request.user)
    if request.method == "POST":
        user_form = UserContactForm(request.POST, instance=request.user)
        profile_form = StudentProfileForm(request.POST, instance=student)
        if user_form.is_valid() and profile_form.is_valid():
            update_student_profile(
                student,
                user_data=user_form.cleaned_data,
                profile_data=profile_form.cleaned_data,
            )
            messages.success(request, "Profile updated.")
            return redirect("students:profile")
    else:
        user_form = UserContactForm(instance=request.user)
        profile_form = StudentProfileForm(instance=student)

    return render(
        request,
        "students/profile_edit.html",
        {"user_form": user_form, "profile_form": profile_form, "student": student},
    )


@login_required
@role_required("student")
def guarantor_list(request):
    student = get_or_create_student_profile(request.user)
    query = request.GET.get("q", "").strip()
    guarantors = student.guarantors.all().order_by("full_name")
    if query:
        guarantors = guarantors.filter(
            Q(full_name__icontains=query)
            | Q(email__icontains=query)
            | Q(relationship__icontains=query)
            | Q(phone__icontains=query)
        )
    return render(
        request,
        "students/guarantor_list.html",
        {"guarantors": guarantors, "query": query},
    )


@login_required
@role_required("student")
def guarantor_create(request):
    student = get_or_create_student_profile(request.user)
    if request.method == "POST":
        form = GuarantorForm(request.POST)
        if form.is_valid():
            create_guarantor(student, **form.cleaned_data)
            messages.success(request, "Guarantor added.")
            return redirect("students:guarantor_list")
    else:
        form = GuarantorForm()

    return render(
        request,
        "students/guarantor_form.html",
        {"form": form, "title": "Add Guarantor"},
    )


@login_required
@role_required("student")
def guarantor_edit(request, pk):
    student = get_or_create_student_profile(request.user)
    guarantor = get_object_or_404(Guarantor, pk=pk, student=student)
    if request.method == "POST":
        form = GuarantorForm(request.POST, instance=guarantor)
        if form.is_valid():
            update_guarantor(guarantor, **form.cleaned_data)
            messages.success(request, "Guarantor updated.")
            return redirect("students:guarantor_list")
    else:
        form = GuarantorForm(instance=guarantor)

    return render(
        request,
        "students/guarantor_form.html",
        {"form": form, "title": "Edit Guarantor", "guarantor": guarantor},
    )


@login_required
@role_required("student")
def guarantor_delete(request, pk):
    student = get_or_create_student_profile(request.user)
    guarantor = get_object_or_404(Guarantor, pk=pk, student=student)
    if request.method == "POST":
        delete_guarantor(guarantor)
        messages.success(request, "Guarantor removed.")
        return redirect("students:guarantor_list")

    return render(
        request,
        "students/guarantor_confirm_delete.html",
        {"guarantor": guarantor},
    )


@login_required
@role_required(*STAFF_ROLES)
def student_list(request):
    query = request.GET.get("q", "").strip()
    university_id = request.GET.get("university", "").strip()
    period_id = request.GET.get("academic_period", "").strip()

    students = Student.objects.select_related(
        "user", "university", "academic_period"
    ).order_by("user__last_name", "user__first_name", "user__email")

    if query:
        students = students.filter(
            Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(user__email__icontains=query)
            | Q(student_number__icontains=query)
            | Q(course__icontains=query)
        )
    if university_id.isdigit():
        students = students.filter(university_id=int(university_id))
    if period_id.isdigit():
        students = students.filter(academic_period_id=int(period_id))

    context = {
        "students": students,
        "universities": University.objects.order_by("name"),
        "academic_periods": AcademicPeriod.objects.order_by("-start_date"),
        "query": query,
        "selected_university": university_id,
        "selected_period": period_id,
    }
    return render(request, "students/student_list.html", context)


@login_required
@role_required("student")
def application_list(request):
    student = get_or_create_student_profile(request.user)
    status_filter = request.GET.get("status", "").strip()
    applications = (
        student.applications.select_related("academic_period")
        .prefetch_related("choices")
        .order_by("-id")
    )
    if status_filter in ApplicationStatus.values:
        applications = applications.filter(status=status_filter)

    return render(
        request,
        "students/application_list.html",
        {
            "applications": applications,
            "statuses": ApplicationStatus.choices,
            "selected_status": status_filter,
        },
    )


@login_required
@role_required("student")
def application_create(request):
    student = get_or_create_student_profile(request.user)
    if request.method == "POST":
        form = ApplicationForm(request.POST)
        if form.is_valid():
            try:
                application = create_application(student, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(
                    request, "Draft application created. Add choices and documents."
                )
                return redirect("students:application_detail", pk=application.pk)
    else:
        form = ApplicationForm(initial={"academic_period": student.academic_period})

    return render(
        request,
        "students/application_form.html",
        {"form": form, "title": "New Application"},
    )


@login_required
@role_required("student")
def application_detail(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(
        Application.objects.select_related("academic_period", "decided_by"),
        pk=pk,
        student=student,
    )
    choices = application.choices.select_related("type", "residence").order_by(
        "choice_rank"
    )
    guarantor_links = application.guarantor_checks.select_related("guarantor")
    documents = application.documents.order_by("-uploaded_at")
    return render(
        request,
        "students/application_detail.html",
        {
            "application": application,
            "choices": choices,
            "guarantor_links": guarantor_links,
            "documents": documents,
            "is_editable": application.status in EDITABLE_APPLICATION_STATUSES,
            "choice_form": ApplicationChoiceForm(),
            "guarantor_form": ApplicationGuarantorForm(student=student),
            "document_form": DocumentUploadForm(),
        },
    )


@login_required
@role_required("student")
def application_edit(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        messages.error(request, "Only draft or incomplete applications can be edited.")
        return redirect("students:application_detail", pk=application.pk)

    if request.method == "POST":
        form = ApplicationForm(request.POST, instance=application)
        if form.is_valid():
            try:
                update_application(application, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, "Application updated.")
                return redirect("students:application_detail", pk=application.pk)
    else:
        form = ApplicationForm(instance=application)

    return render(
        request,
        "students/application_form.html",
        {"form": form, "title": f"Edit Application #{application.pk}"},
    )


@login_required
@role_required("student")
def application_add_choice(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if request.method == "POST":
        form = ApplicationChoiceForm(request.POST)
        if form.is_valid():
            try:
                add_application_choice(application, **form.cleaned_data)
            except ValidationError as exc:
                messages.error(request, exc.message)
            else:
                messages.success(request, "Accommodation choice added.")
        else:
            messages.error(request, "Please check the choice details.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required("student")
def application_remove_choice(request, pk, choice_pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    choice = get_object_or_404(ApplicationChoice, pk=choice_pk, application=application)
    if request.method == "POST":
        try:
            remove_application_choice(choice)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Choice removed.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required("student")
def application_attach_guarantor(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if request.method == "POST":
        form = ApplicationGuarantorForm(request.POST, student=student)
        if form.is_valid():
            try:
                attach_guarantor_to_application(
                    application, form.cleaned_data["guarantor"]
                )
            except ValidationError as exc:
                messages.error(request, exc.message)
            else:
                messages.success(request, "Guarantor linked to application.")
        else:
            messages.error(request, "Select a valid guarantor.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required("student")
def application_upload_document(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if request.method == "POST":
        form = DocumentUploadForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                upload_document(
                    student,
                    uploaded_file=form.cleaned_data["file"],
                    doc_type=form.cleaned_data["doc_type"],
                    application=application,
                )
            except ValidationError as exc:
                messages.error(request, exc.message)
            else:
                messages.success(request, "Document uploaded.")
        else:
            messages.error(request, "Please select a file and document type.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required("student")
def application_submit(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if request.method == "POST":
        try:
            submit_application(application)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Application submitted for review.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required("student")
def application_withdraw(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if request.method == "POST":
        try:
            withdraw_application(application)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Application withdrawn.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required(*STAFF_ROLES)
def staff_application_list(request):
    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    period_id = request.GET.get("academic_period", "").strip()

    applications = Application.objects.select_related(
        "student__user", "student__university", "academic_period"
    ).order_by("-submitted_at", "-id")

    if query:
        applications = applications.filter(
            Q(student__user__first_name__icontains=query)
            | Q(student__user__last_name__icontains=query)
            | Q(student__user__email__icontains=query)
            | Q(student__student_number__icontains=query)
        )
    if status_filter in ApplicationStatus.values:
        applications = applications.filter(status=status_filter)
    if period_id.isdigit():
        applications = applications.filter(academic_period_id=int(period_id))

    return render(
        request,
        "students/staff_application_list.html",
        {
            "applications": applications,
            "statuses": ApplicationStatus.choices,
            "academic_periods": AcademicPeriod.objects.order_by("-start_date"),
            "query": query,
            "selected_status": status_filter,
            "selected_period": period_id,
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def staff_application_detail(request, pk):
    application = get_object_or_404(
        Application.objects.select_related(
            "student__user",
            "student__university",
            "academic_period",
            "decided_by",
        ),
        pk=pk,
    )
    if request.method == "POST":
        form = ApplicationDecisionForm(request.POST)
        if form.is_valid():
            try:
                decide_application(
                    application,
                    staff_user=request.user,
                    status=form.cleaned_data["status"],
                    decision_reason=form.cleaned_data["decision_reason"],
                    officer_notes=form.cleaned_data["officer_notes"],
                )
            except ValidationError as exc:
                messages.error(request, exc.message)
            else:
                messages.success(request, "Application decision saved.")
                return redirect("students:staff_application_detail", pk=application.pk)
    else:
        form = ApplicationDecisionForm(
            initial={
                "status": application.status,
                "decision_reason": application.decision_reason,
                "officer_notes": application.officer_notes,
            }
        )

    return render(
        request,
        "students/staff_application_detail.html",
        {
            "application": application,
            "choices": application.choices.select_related("type", "residence").order_by(
                "choice_rank"
            ),
            "guarantor_links": application.guarantor_checks.select_related(
                "guarantor", "reviewed_by"
            ),
            "documents": application.documents.order_by("-uploaded_at"),
            "decision_form": form,
            "review_form": CheckStatusReviewForm(),
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def staff_review_document(request, pk):
    document = get_object_or_404(Document, pk=pk)
    if request.method == "POST":
        form = CheckStatusReviewForm(request.POST)
        if form.is_valid():
            review_document(
                document,
                staff_user=request.user,
                status=form.cleaned_data["status"],
            )
            messages.success(request, "Document status updated.")
    if document.application_id:
        return redirect("students:staff_application_detail", pk=document.application_id)
    return redirect("students:staff_application_list")


@login_required
@role_required(*STAFF_ROLES)
def staff_review_guarantor(request, pk):
    link = get_object_or_404(ApplicationGuarantor, pk=pk)
    if request.method == "POST":
        form = CheckStatusReviewForm(request.POST)
        if form.is_valid():
            review_application_guarantor(
                link,
                staff_user=request.user,
                status=form.cleaned_data["status"],
                note=form.cleaned_data["note"],
            )
            messages.success(request, "Guarantor check updated.")
    return redirect("students:staff_application_detail", pk=link.application_id)


@login_required
@role_required("student")
def profile(request):
    student = get_or_create_student_profile(request.user)
    guarantors = student.guarantors.all().order_by("full_name")
    return render(
        request,
        "students/profile.html",
        {"student": student, "guarantors": guarantors},
    )


@login_required
@role_required("student")
def profile_edit(request):
    student = get_or_create_student_profile(request.user)
    if request.method == "POST":
        user_form = UserContactForm(request.POST, instance=request.user)
        profile_form = StudentProfileForm(request.POST, instance=student)
        if user_form.is_valid() and profile_form.is_valid():
            update_student_profile(
                student,
                user_data=user_form.cleaned_data,
                profile_data=profile_form.cleaned_data,
            )
            messages.success(request, "Profile updated.")
            return redirect("students:profile")
    else:
        user_form = UserContactForm(instance=request.user)
        profile_form = StudentProfileForm(instance=student)

    return render(
        request,
        "students/profile_edit.html",
        {"user_form": user_form, "profile_form": profile_form, "student": student},
    )


@login_required
@role_required("student")
def guarantor_list(request):
    student = get_or_create_student_profile(request.user)
    query = request.GET.get("q", "").strip()
    guarantors = student.guarantors.all().order_by("full_name")
    if query:
        guarantors = guarantors.filter(
            Q(full_name__icontains=query)
            | Q(email__icontains=query)
            | Q(relationship__icontains=query)
            | Q(phone__icontains=query)
        )
    return render(
        request,
        "students/guarantor_list.html",
        {"guarantors": guarantors, "query": query},
    )


@login_required
@role_required("student")
def guarantor_create(request):
    student = get_or_create_student_profile(request.user)
    if request.method == "POST":
        form = GuarantorForm(request.POST)
        if form.is_valid():
            create_guarantor(student, **form.cleaned_data)
            messages.success(request, "Guarantor added.")
            return redirect("students:guarantor_list")
    else:
        form = GuarantorForm()

    return render(
        request,
        "students/guarantor_form.html",
        {"form": form, "title": "Add Guarantor"},
    )


@login_required
@role_required("student")
def guarantor_edit(request, pk):
    student = get_or_create_student_profile(request.user)
    guarantor = get_object_or_404(Guarantor, pk=pk, student=student)
    if request.method == "POST":
        form = GuarantorForm(request.POST, instance=guarantor)
        if form.is_valid():
            update_guarantor(guarantor, **form.cleaned_data)
            messages.success(request, "Guarantor updated.")
            return redirect("students:guarantor_list")
    else:
        form = GuarantorForm(instance=guarantor)

    return render(
        request,
        "students/guarantor_form.html",
        {"form": form, "title": "Edit Guarantor", "guarantor": guarantor},
    )


@login_required
@role_required("student")
def guarantor_delete(request, pk):
    student = get_or_create_student_profile(request.user)
    guarantor = get_object_or_404(Guarantor, pk=pk, student=student)
    if request.method == "POST":
        delete_guarantor(guarantor)
        messages.success(request, "Guarantor removed.")
        return redirect("students:guarantor_list")

    return render(
        request,
        "students/guarantor_confirm_delete.html",
        {"guarantor": guarantor},
    )


@login_required
@role_required(*STAFF_ROLES)
def student_list(request):
    query = request.GET.get("q", "").strip()
    university_id = request.GET.get("university", "").strip()
    period_id = request.GET.get("academic_period", "").strip()

    students = Student.objects.select_related(
        "user", "university", "academic_period"
    ).order_by("user__last_name", "user__first_name", "user__email")

    if query:
        students = students.filter(
            Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(user__email__icontains=query)
            | Q(student_number__icontains=query)
            | Q(course__icontains=query)
        )
    if university_id.isdigit():
        students = students.filter(university_id=int(university_id))
    if period_id.isdigit():
        students = students.filter(academic_period_id=int(period_id))

    context = {
        "students": students,
        "universities": University.objects.order_by("name"),
        "academic_periods": AcademicPeriod.objects.order_by("-start_date"),
        "query": query,
        "selected_university": university_id,
        "selected_period": period_id,
    }
    return render(request, "students/student_list.html", context)


@login_required
@role_required("student")
def application_list(request):
    student = get_or_create_student_profile(request.user)
    status_filter = request.GET.get("status", "").strip()
    applications = (
        student.applications.select_related("academic_period")
        .prefetch_related("choices")
        .order_by("-id")
    )
    if status_filter in ApplicationStatus.values:
        applications = applications.filter(status=status_filter)

    return render(
        request,
        "students/application_list.html",
        {
            "applications": applications,
            "statuses": ApplicationStatus.choices,
            "selected_status": status_filter,
        },
    )


@login_required
@role_required("student")
def application_create(request):
    student = get_or_create_student_profile(request.user)
    if request.method == "POST":
        form = ApplicationForm(request.POST)
        if form.is_valid():
            try:
                application = create_application(student, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(
                    request, "Draft application created. Add choices and documents."
                )
                return redirect("students:application_detail", pk=application.pk)
    else:
        form = ApplicationForm(initial={"academic_period": student.academic_period})

    return render(
        request,
        "students/application_form.html",
        {"form": form, "title": "New Application"},
    )


@login_required
@role_required("student")
def application_detail(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(
        Application.objects.select_related("academic_period", "decided_by"),
        pk=pk,
        student=student,
    )
    choices = application.choices.select_related("type", "residence").order_by(
        "choice_rank"
    )
    guarantor_links = application.guarantor_checks.select_related("guarantor")
    documents = application.documents.order_by("-uploaded_at")
    return render(
        request,
        "students/application_detail.html",
        {
            "application": application,
            "choices": choices,
            "guarantor_links": guarantor_links,
            "documents": documents,
            "is_editable": application.status in EDITABLE_APPLICATION_STATUSES,
            "choice_form": ApplicationChoiceForm(),
            "guarantor_form": ApplicationGuarantorForm(student=student),
            "document_form": DocumentUploadForm(),
        },
    )


@login_required
@role_required("student")
def application_edit(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        messages.error(request, "Only draft or incomplete applications can be edited.")
        return redirect("students:application_detail", pk=application.pk)

    if request.method == "POST":
        form = ApplicationForm(request.POST, instance=application)
        if form.is_valid():
            try:
                update_application(application, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, "Application updated.")
                return redirect("students:application_detail", pk=application.pk)
    else:
        form = ApplicationForm(instance=application)

    return render(
        request,
        "students/application_form.html",
        {"form": form, "title": f"Edit Application #{application.pk}"},
    )


@login_required
@role_required("student")
def application_add_choice(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if request.method == "POST":
        form = ApplicationChoiceForm(request.POST)
        if form.is_valid():
            try:
                add_application_choice(application, **form.cleaned_data)
            except ValidationError as exc:
                messages.error(request, exc.message)
            else:
                messages.success(request, "Accommodation choice added.")
        else:
            messages.error(request, "Please check the choice details.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required("student")
def application_remove_choice(request, pk, choice_pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    choice = get_object_or_404(ApplicationChoice, pk=choice_pk, application=application)
    if request.method == "POST":
        try:
            remove_application_choice(choice)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Choice removed.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required("student")
def application_attach_guarantor(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if request.method == "POST":
        form = ApplicationGuarantorForm(request.POST, student=student)
        if form.is_valid():
            try:
                attach_guarantor_to_application(
                    application, form.cleaned_data["guarantor"]
                )
            except ValidationError as exc:
                messages.error(request, exc.message)
            else:
                messages.success(request, "Guarantor linked to application.")
        else:
            messages.error(request, "Select a valid guarantor.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required("student")
def application_upload_document(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if request.method == "POST":
        form = DocumentUploadForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                upload_document(
                    student,
                    uploaded_file=form.cleaned_data["file"],
                    doc_type=form.cleaned_data["doc_type"],
                    application=application,
                )
            except ValidationError as exc:
                messages.error(request, exc.message)
            else:
                messages.success(request, "Document uploaded.")
        else:
            messages.error(request, "Please select a file and document type.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required("student")
def application_submit(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if request.method == "POST":
        try:
            submit_application(application)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Application submitted for review.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required("student")
def application_withdraw(request, pk):
    student = get_or_create_student_profile(request.user)
    application = get_object_or_404(Application, pk=pk, student=student)
    if request.method == "POST":
        try:
            withdraw_application(application)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Application withdrawn.")
    return redirect("students:application_detail", pk=application.pk)


@login_required
@role_required(*STAFF_ROLES)
def staff_application_list(request):
    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    period_id = request.GET.get("academic_period", "").strip()

    applications = Application.objects.select_related(
        "student__user", "student__university", "academic_period"
    ).order_by("-submitted_at", "-id")

    if query:
        applications = applications.filter(
            Q(student__user__first_name__icontains=query)
            | Q(student__user__last_name__icontains=query)
            | Q(student__user__email__icontains=query)
            | Q(student__student_number__icontains=query)
        )
    if status_filter in ApplicationStatus.values:
        applications = applications.filter(status=status_filter)
    if period_id.isdigit():
        applications = applications.filter(academic_period_id=int(period_id))

    return render(
        request,
        "students/staff_application_list.html",
        {
            "applications": applications,
            "statuses": ApplicationStatus.choices,
            "academic_periods": AcademicPeriod.objects.order_by("-start_date"),
            "query": query,
            "selected_status": status_filter,
            "selected_period": period_id,
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def staff_application_detail(request, pk):
    application = get_object_or_404(
        Application.objects.select_related(
            "student__user",
            "student__university",
            "academic_period",
            "decided_by",
        ),
        pk=pk,
    )
    if request.method == "POST":
        form = ApplicationDecisionForm(request.POST)
        if form.is_valid():
            try:
                decide_application(
                    application,
                    staff_user=request.user,
                    status=form.cleaned_data["status"],
                    decision_reason=form.cleaned_data["decision_reason"],
                    officer_notes=form.cleaned_data["officer_notes"],
                )
            except ValidationError as exc:
                messages.error(request, exc.message)
            else:
                messages.success(request, "Application decision saved.")
                return redirect("students:staff_application_detail", pk=application.pk)
    else:
        form = ApplicationDecisionForm(
            initial={
                "status": application.status,
                "decision_reason": application.decision_reason,
                "officer_notes": application.officer_notes,
            }
        )

    return render(
        request,
        "students/staff_application_detail.html",
        {
            "application": application,
            "choices": application.choices.select_related("type", "residence").order_by(
                "choice_rank"
            ),
            "guarantor_links": application.guarantor_checks.select_related(
                "guarantor", "reviewed_by"
            ),
            "documents": application.documents.order_by("-uploaded_at"),
            "decision_form": form,
            "review_form": CheckStatusReviewForm(),
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def staff_review_document(request, pk):
    document = get_object_or_404(Document, pk=pk)
    if request.method == "POST":
        form = CheckStatusReviewForm(request.POST)
        if form.is_valid():
            review_document(
                document,
                staff_user=request.user,
                status=form.cleaned_data["status"],
            )
            messages.success(request, "Document status updated.")
    if document.application_id:
        return redirect("students:staff_application_detail", pk=document.application_id)
    return redirect("students:staff_application_list")


@login_required
@role_required(*STAFF_ROLES)
def staff_review_guarantor(request, pk):
    link = get_object_or_404(ApplicationGuarantor, pk=pk)
    if request.method == "POST":
        form = CheckStatusReviewForm(request.POST)
        if form.is_valid():
            review_application_guarantor(
                link,
                staff_user=request.user,
                status=form.cleaned_data["status"],
                note=form.cleaned_data["note"],
            )
            messages.success(request, "Guarantor check updated.")
    return redirect("students:staff_application_detail", pk=link.application_id)
