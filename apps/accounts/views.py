from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .dashboard import build_dashboard_context
from .decorators import atomic_post
from .forms import EmailAuthenticationForm, RoleForm, UserCreateForm, UserUpdateForm
from .models import Role
from .permissions import role_required
from .services import log_action


User = get_user_model()
MANAGER_ROLE = "manager"


class EmailLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = EmailAuthenticationForm

    def post(self, request, *args, **kwargs):
        if "username" not in request.POST and "email" in request.POST:
            data = request.POST.copy()
            data["username"] = data["email"]
            request.POST = data
        return super().post(request, *args, **kwargs)


def home(request):
    if not request.user.is_authenticated:
        return render(request, "accounts/landing.html")
    context = build_dashboard_context(request.user)
    return render(request, "accounts/home.html", context)


@login_required
@role_required(MANAGER_ROLE)
def account_list(request):
    query = request.GET.get("q", "").strip()
    role_name = request.GET.get("role", "").strip()

    users = User.objects.select_related("role").order_by("email")
    if query:
        users = users.filter(
            Q(email__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
        )
    if role_name:
        users = users.filter(role__name=role_name)

    return render(
        request,
        "accounts/account_list.html",
        {
            "users": users,
            "roles": Role.objects.order_by("name"),
            "query": query,
            "selected_role": role_name,
        },
    )


@login_required
@role_required(MANAGER_ROLE)
def account_detail(request, pk):
    account = get_object_or_404(User.objects.select_related("role"), pk=pk)
    return render(request, "accounts/account_detail.html", {"account": account})


@login_required
@role_required(MANAGER_ROLE)
@atomic_post
def account_create(request):
    if request.method == "POST":
        form = UserCreateForm(request.POST)
        if form.is_valid():
            account = form.save()
            log_action(request.user, "account_created", account)
            messages.success(request, f"{account.email} was created.")
            return redirect("accounts:account_detail", pk=account.pk)
    else:
        form = UserCreateForm()
    return render(request, "accounts/account_form.html", {"form": form, "title": "Create account"})


@login_required
@role_required(MANAGER_ROLE)
@atomic_post
def account_update(request, pk):
    account = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        form = UserUpdateForm(request.POST, instance=account)
        if form.is_valid():
            account = form.save()
            log_action(request.user, "account_updated", account)
            messages.success(request, f"{account.email} was updated.")
            return redirect("accounts:account_detail", pk=account.pk)
    else:
        form = UserUpdateForm(instance=account)
    return render(
        request,
        "accounts/account_form.html",
        {"form": form, "title": "Edit account", "account": account},
    )


@login_required
@role_required(MANAGER_ROLE)
@atomic_post
def account_toggle_active(request, pk):
    account = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        if account.pk == request.user.pk:
            messages.error(request, "You cannot deactivate your own account.")
        else:
            account.is_active = not account.is_active
            account.save(update_fields=["is_active"])
            action = "account_activated" if account.is_active else "account_deactivated"
            log_action(request.user, action, account)
            state = "activated" if account.is_active else "deactivated"
            messages.success(request, f"{account.email} was {state}.")
    return redirect("accounts:account_detail", pk=account.pk)


@login_required
@role_required(MANAGER_ROLE)
def role_list(request):
    roles = Role.objects.order_by("name").prefetch_related("users")
    return render(request, "accounts/role_list.html", {"roles": roles})


@login_required
@role_required(MANAGER_ROLE)
@atomic_post
def role_create(request):
    if request.method == "POST":
        form = RoleForm(request.POST)
        if form.is_valid():
            role = form.save()
            log_action(request.user, "role_created", role)
            messages.success(request, f"Role {role.name} was created.")
            return redirect("accounts:role_list")
    else:
        form = RoleForm()
    return render(request, "accounts/role_form.html", {"form": form, "title": "Create role"})


@login_required
@role_required(MANAGER_ROLE)
@atomic_post
def role_update(request, pk):
    role = get_object_or_404(Role, pk=pk)
    if request.method == "POST":
        form = RoleForm(request.POST, instance=role)
        if form.is_valid():
            role = form.save()
            log_action(request.user, "role_updated", role)
            messages.success(request, f"Role {role.name} was updated.")
            return redirect("accounts:role_list")
    else:
        form = RoleForm(instance=role)
    return render(
        request,
        "accounts/role_form.html",
        {"form": form, "title": "Edit role", "role": role},
    )
