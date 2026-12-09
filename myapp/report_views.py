from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import (
    AuditLog,
    BranchRequest,
    Hospital,
    Inventory,
    InventoryBatch,
    Notification,
    StockMovement,
    StockTransfer,
)
from .permissions import roles_required


def _role_code(user) -> str:
    return getattr(getattr(user, "role", None), "role_code", "") or ""


def _scoped_notifications_qs(request):
    user = request.user
    role_code = _role_code(user)
    qs = Notification.objects.filter(Q(recipient=user) | Q(recipient__isnull=True))
    if role_code in ("ROLE_BRANCH_OFFICER", "ROLE_WAREHOUSE") and user.hospital_id:
        qs = qs.filter(Q(hospital_id=user.hospital_id) | Q(hospital__isnull=True))
    return qs


def _mark_single_notification_read(notif):
    if hasattr(notif, "is_read"):
        if not notif.is_read:
            notif.is_read = True
            notif.save(update_fields=["is_read"])
    elif hasattr(notif, "read"):
        if not notif.read:
            notif.read = True
            notif.save(update_fields=["read"])


@login_required
def notifications_view(request):
    user = request.user
    role_code = _role_code(user)
    qs = _scoped_notifications_qs(request)

    mark_read_id = request.GET.get("mark_read")
    if mark_read_id:
        notif = get_object_or_404(qs, pk=mark_read_id)
        _mark_single_notification_read(notif)
        messages.success(request, "Notification marked as read.")
        return redirect("notifications")

    if request.method == "POST" and request.POST.get("action") == "mark_all_read":
        if hasattr(Notification, "is_read"):
            qs.update(is_read=True)
        elif hasattr(Notification, "read"):
            qs.update(read=True)
        messages.success(request, "All notifications marked as read.")
        return redirect("notifications")

    order_field = "-created_at" if hasattr(Notification, "created_at") else "-pk"
    notifications = qs.order_by(order_field)[:100]

    return render(
        request,
        "myapp/reports/notifications.html",
        {
            "role_code": role_code,
            "notifications": notifications,
        },
    )


@login_required
def mark_notification_read_view(request, notification_id=None):
    qs = _scoped_notifications_qs(request)
    target_id = notification_id or request.POST.get("notification_id") or request.GET.get("id")
    if not target_id:
        messages.error(request, "Notification not specified.")
        return redirect("notifications")

    notif = get_object_or_404(qs, pk=target_id)
    _mark_single_notification_read(notif)
    messages.success(request, "Notification marked as read.")
    return redirect("notifications")


@login_required
@roles_required("ROLE_WAREHOUSE", "ROLE_HOSPITAL_ADMIN", "ROLE_ADMIN")
def reports_analytics_view(request):
    user = request.user
    role_code = _role_code(user)
    today = timezone.localdate()

    inventory_qs = Inventory.objects.select_related("hospital", "commodity", "commodity__category")
    batch_qs = InventoryBatch.objects.select_related("hospital", "commodity")
    request_qs = BranchRequest.objects.select_related("branch_hospital", "target_hospital")
    transfer_qs = StockTransfer.objects.select_related("source_hospital", "destination_hospital")
    movement_qs = StockMovement.objects.select_related("hospital", "commodity", "batch")

    selected_facility = ""
    show_facility_filter = False

    if role_code == "ROLE_WAREHOUSE":
        if not user.hospital_id:
            messages.error(request, "No warehouse facility is assigned to your account.")
            return redirect("dashboard")
        inventory_qs = inventory_qs.filter(hospital_id=user.hospital_id)
        batch_qs = batch_qs.filter(hospital_id=user.hospital_id)
        request_qs = request_qs.filter(target_hospital_id=user.hospital_id)
        transfer_qs = transfer_qs.filter(
            Q(source_hospital_id=user.hospital_id) | Q(destination_hospital_id=user.hospital_id)
        )
        movement_qs = movement_qs.filter(hospital_id=user.hospital_id)
    else:
        selected_facility = request.GET.get("facility", "")
        if selected_facility:
            inventory_qs = inventory_qs.filter(hospital_id=selected_facility)
            batch_qs = batch_qs.filter(hospital_id=selected_facility)
            request_qs = request_qs.filter(
                Q(branch_hospital_id=selected_facility) | Q(target_hospital_id=selected_facility)
            )
            transfer_qs = transfer_qs.filter(
                Q(source_hospital_id=selected_facility) | Q(destination_hospital_id=selected_facility)
            )
            movement_qs = movement_qs.filter(hospital_id=selected_facility)
        show_facility_filter = True

    inv_totals = inventory_qs.aggregate(
        total_on_hand=Sum("quantity_on_hand"),
        total_reserved=Sum("reserved_quantity"),
    )
    low_stock_items = inventory_qs.filter(quantity_on_hand__lte=F("reorder_level")).order_by(
        "quantity_on_hand", "commodity__name"
    )
    expiring_batches = (
        batch_qs.filter(
            quantity_on_hand__gt=0,
            expiry_date__gte=today,
            expiry_date__lte=today + timedelta(days=60),
        )
        .exclude(batch_status__in=["EXPIRED", "QUARANTINED", "DEPLETED"])
        .order_by("expiry_date")
    )

    request_status_summary = (
        request_qs.values("status").annotate(total=Count("pk")).order_by("status")
    )
    transfer_status_summary = (
        transfer_qs.values("status").annotate(total=Count("pk")).order_by("status")
    )
    recent_movements = movement_qs.order_by("-created_at")[:15]

    return render(
        request,
        "myapp/reports/analytics.html",
        {
            "role_code": role_code,
            "today": today,
            "hospitals": (
                Hospital.objects.filter(is_active=True).order_by("name")
                if show_facility_filter
                else []
            ),
            "selected_facility": selected_facility,
            "show_facility_filter": show_facility_filter,
            "total_on_hand": inv_totals["total_on_hand"] or 0,
            "total_reserved": inv_totals["total_reserved"] or 0,
            "low_stock_count": low_stock_items.count(),
            "expiring_soon_count": expiring_batches.count(),
            "low_stock_items": low_stock_items[:15],
            "expiring_batches": expiring_batches[:15],
            "request_status_summary": request_status_summary,
            "transfer_status_summary": transfer_status_summary,
            "recent_movements": recent_movements,
        },
    )


@login_required
def stock_movements_view(request):
    user = request.user
    role_code = _role_code(user)

    qs = StockMovement.objects.select_related(
        "hospital",
        "commodity",
        "batch",
        "performed_by",
    ).order_by("-created_at")

    selected_facility = ""
    show_facility_filter = False

    if role_code in ("ROLE_BRANCH_OFFICER", "ROLE_WAREHOUSE"):
        if not user.hospital_id:
            messages.error(request, "No facility is assigned to your account.")
            return redirect("dashboard")
        qs = qs.filter(hospital_id=user.hospital_id)
    else:
        selected_facility = request.GET.get("facility", "")
        if selected_facility:
            qs = qs.filter(hospital_id=selected_facility)
        show_facility_filter = True

    movement_type = request.GET.get("movement_type", "")
    if movement_type:
        qs = qs.filter(movement_type=movement_type)

    return render(
        request,
        "myapp/reports/stock_movements.html",
        {
            "role_code": role_code,
            "movements": qs[:200],
            "hospitals": (
                Hospital.objects.filter(is_active=True).order_by("name")
                if show_facility_filter
                else []
            ),
            "selected_facility": selected_facility,
            "show_facility_filter": show_facility_filter,
            "movement_type": movement_type,
        },
    )


@login_required
@roles_required("ROLE_HOSPITAL_ADMIN", "ROLE_ADMIN")
def audit_logs_view(request):
    user = request.user
    role_code = _role_code(user)

    qs = AuditLog.objects.select_related("user", "hospital").order_by("-created_at")

    selected_facility = request.GET.get("facility", "")
    if selected_facility:
        qs = qs.filter(hospital_id=selected_facility)

    action_filter = request.GET.get("action", "")
    if action_filter:
        qs = qs.filter(action=action_filter)

    return render(
        request,
        "myapp/reports/audit_logs.html",
        {
            "role_code": role_code,
            "audit_logs": qs[:200],
            "hospitals": Hospital.objects.filter(is_active=True).order_by("name"),
            "selected_facility": selected_facility,
            "action_filter": action_filter,
            "show_facility_filter": True,
        },
    )