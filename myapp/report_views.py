import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import AuditLog, Hospital, Notification, StockMovement
from .permissions import roles_required


def _role_code(user) -> str:
    return getattr(getattr(user, "role", None), "role_code", "") or ""


def _can_view_audit(role_code: str) -> bool:
    return role_code in ("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN")


def _build_movement_charts(movements_qs):
    type_choices = StockMovement._meta.get_field("movement_type").choices
    type_display_map = dict(type_choices)

    aggregated = (
        movements_qs.values("movement_type")
        .annotate(total_change=Sum("quantity_change"))
        .order_by("movement_type")
    )

    movement_labels = [
        str(type_display_map.get(row["movement_type"], row["movement_type"]))
        for row in aggregated
    ]
    movement_values = [row["total_change"] or 0 for row in aggregated]

    recent_chronological = list(movements_qs.order_by("created_at", "pk")[:25])
    balance_labels = [
        mv.reference_code or f"#{mv.pk}" for mv in recent_chronological
    ]
    balance_values = [mv.balance_after or 0 for mv in recent_chronological]

    return {
        "movement_chart_labels": json.dumps(movement_labels),
        "movement_chart_values": json.dumps(movement_values),
        "balance_chart_labels": json.dumps(balance_labels),
        "balance_chart_values": json.dumps(balance_values),
    }


def _render_movements_report(
    request,
    *,
    default_movement_type: str = "",
    page_title: str = "Reports & Stock Movements",
):
    user = request.user
    role_code = _role_code(user)

    if role_code == "ROLE_BRANCH_OFFICER" and not user.hospital_id:
        messages.error(request, "No branch facility is assigned to your account.")
        return redirect("dashboard")

    movements_qs = StockMovement.objects.select_related(
        "hospital", "commodity", "batch", "performed_by"
    )

    selected_facility = ""
    show_facility_filter = False

    if role_code in ("ROLE_BRANCH_OFFICER", "ROLE_WAREHOUSE"):
        if user.hospital_id:
            movements_qs = movements_qs.filter(hospital_id=user.hospital_id)
    else:
        selected_facility = request.GET.get("facility", "")
        if selected_facility:
            movements_qs = movements_qs.filter(hospital_id=selected_facility)
        show_facility_filter = True

    movement_type = request.GET.get("movement_type") or default_movement_type
    if movement_type:
        movements_qs = movements_qs.filter(movement_type=movement_type)

    chart_context = _build_movement_charts(movements_qs)

    context = {
        "role_code": role_code,
        "page_title": page_title,
        "movements": movements_qs.order_by("-created_at", "-pk")[:100],
        "movement_types": StockMovement._meta.get_field("movement_type").choices,
        "selected_movement_type": movement_type,
        "hospitals": (
            Hospital.objects.filter(is_active=True).order_by("name")
            if show_facility_filter
            else []
        ),
        "selected_facility": selected_facility,
        "show_facility_filter": show_facility_filter,
        "can_view_audit": _can_view_audit(role_code),
    }
    context.update(chart_context)

    return render(request, "myapp/reports/reports_analytics.html", context)


@login_required
def reports_analytics_view(request):
    return _render_movements_report(
        request,
        page_title="Inventory Reports & Analytics",
    )


@login_required
def stock_movements_view(request):
    return _render_movements_report(
        request,
        page_title="Stock Movement Ledger",
    )


@login_required
def notifications_view(request):
    role_code = _role_code(request.user)
    user_notifications = (
        Notification.objects.filter(recipient=request.user)
        .select_related("hospital")
        .order_by("-created_at", "-pk")
    )
    return render(
        request,
        "myapp/reports/reports_analytics.html",
        {
            "role_code": role_code,
            "page_title": "Notifications",
            "notifications": user_notifications,
            "can_view_audit": _can_view_audit(role_code),
        },
    )


@login_required
@require_POST
def mark_notification_read_view(request, notification_id):
    notif = get_object_or_404(
        Notification, pk=notification_id, recipient=request.user
    )
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = timezone.now()
        notif.save(update_fields=["is_read", "read_at"])
        messages.success(request, "Notification marked as read.")
    return redirect("dashboard")


@login_required
@roles_required("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN")
def audit_logs_view(request):
    user = request.user
    role_code = _role_code(user)
    logs_qs = AuditLog.objects.select_related("user", "hospital")

    selected_facility = request.GET.get("facility", "")
    if selected_facility:
        logs_qs = logs_qs.filter(hospital_id=selected_facility)

    return render(
        request,
        "myapp/reports/reports_analytics.html",
        {
            "role_code": role_code,
            "page_title": "System Audit Logs",
            "audit_logs": logs_qs.order_by("-created_at", "-pk")[:200],
            "hospitals": Hospital.objects.filter(is_active=True).order_by("name"),
            "selected_facility": selected_facility,
            "show_facility_filter": True,
            "can_view_audit": True,
        },
    )