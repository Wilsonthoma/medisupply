from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from .forms import LoginForm
from .models import AuditLog, Hospital, Notification, PasswordChangeRequest

User = get_user_model()


def _get_client_ip(request):
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"].strip()
        password = form.cleaned_data["password"]
        user = authenticate(request, username=username, password=password)

        if user is not None:
            if not user.is_active:
                messages.error(request, "Your account is inactive. Contact the system administrator.")
            else:
                login(request, user)
                user.last_login = timezone.now()
                user.save(update_fields=["last_login"])
                AuditLog.objects.create(
                    user=user,
                    hospital=user.hospital,
                    action="USER_LOGIN",
                    entity_name="User",
                    entity_id=str(user.pk),
                    description=f"User '{user.username}' logged in.",
                    ip_address=_get_client_ip(request),
                )
                return redirect("dashboard")
        else:
            messages.error(request, "Invalid username or password.")

    return render(request, "myapp/auth/login.html", {"form": form})


def request_password_change_view(request):
    hospitals = Hospital.objects.filter(is_active=True).order_by("name")

    if request.method == "POST":
        username = (request.POST.get("username") or "").strip()
        email = (request.POST.get("email") or "").strip()
        facility_id = (request.POST.get("facility") or "").strip()
        notes = (request.POST.get("notes") or "").strip()

        if not username or not email or not notes:
            messages.error(request, "Username, email, and reason/notes are required.")
            return render(
                request,
                "myapp/auth/request_password_change.html",
                {"hospitals": hospitals},
            )

        facility = None
        if facility_id:
            facility = Hospital.objects.filter(pk=facility_id, is_active=True).first()

        matched_user = User.objects.filter(username__iexact=username).select_related("role", "hospital").first()
        matched_role_code = getattr(getattr(matched_user, "role", None), "role_code", "")

        if matched_role_code == "ROLE_ADMIN":
            messages.error(
                request,
                "System administrator accounts cannot submit automated password reset requests here.",
            )
            return render(
                request,
                "myapp/auth/request_password_change.html",
                {"hospitals": hospitals},
            )

        resolved_username = matched_user.username if matched_user else username
        resolved_facility = facility or (matched_user.hospital if matched_user else None)

        req_obj = PasswordChangeRequest.objects.create(
            username=resolved_username,
            email=email,
            facility=resolved_facility,
            notes=notes,
            status=PasswordChangeRequest.Status.PENDING,
        )

        admins = User.objects.filter(is_active=True, role__role_code="ROLE_ADMIN")
        facility_label = resolved_facility.name if resolved_facility else "Unspecified Facility"
        notifications = [
            Notification(
                recipient=admin,
                hospital=resolved_facility,
                title=f"Password Reset Request: {resolved_username}",
                message=(
                    f"{resolved_username} ({email}) at {facility_label} requested a password reset: {notes}"
                ),
                notification_type=Notification.NotificationType.PASSWORD_RESET_REQUEST,
                reference_code=resolved_username,
            )
            for admin in admins
        ]
        if notifications:
            Notification.objects.bulk_create(notifications)

        AuditLog.objects.create(
            user=matched_user,
            hospital=resolved_facility,
            action="PASSWORD_RESET_REQUESTED",
            entity_name="PasswordChangeRequest",
            entity_id=str(req_obj.pk),
            description=f"Password reset requested for '{resolved_username}' ({email}).",
            ip_address=_get_client_ip(request),
        )

        messages.success(
            request,
            "Your password reset request has been submitted to the system administrator.",
        )
        return redirect("login")

    return render(
        request,
        "myapp/auth/request_password_change.html",
        {"hospitals": hospitals},
    )


@login_required
def logout_view(request):
    user = request.user
    AuditLog.objects.create(
        user=user,
        hospital=user.hospital,
        action="USER_LOGOUT",
        entity_name="User",
        entity_id=str(user.pk),
        description=f"User '{user.username}' logged out.",
        ip_address=_get_client_ip(request),
    )
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("login")