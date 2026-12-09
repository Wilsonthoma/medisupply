from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    CommodityForm,
    ReorderLevelForm,
    SupplierReceiptForm,
    SupplierReceiptItemFormSet,
)
from .models import (
    AuditLog,
    Commodity,
    CommodityCategory,
    Hospital,
    Inventory,
    InventoryBatch,
    SupplierReceipt,
)
from .permissions import can_access_facility, roles_required
from .services import get_client_ip, receive_supplier_shipment


def _role_code(user) -> str:
    return getattr(getattr(user, "role", None), "role_code", "") or ""


def _is_branch_officer(user) -> bool:
    return _role_code(user) == "ROLE_BRANCH_OFFICER"


def _is_warehouse_officer(user) -> bool:
    return _role_code(user) == "ROLE_WAREHOUSE"


@login_required
def inventory_list_view(request):
    user = request.user
    role_code = _role_code(user)
    today = timezone.localdate()

    qs = Inventory.objects.select_related("hospital", "commodity", "commodity__category")
    batch_qs = InventoryBatch.objects.filter(
        quantity_on_hand__gt=0,
        expiry_date__gte=today,
        expiry_date__lte=today + timedelta(days=60),
    ).exclude(batch_status__in=["EXPIRED", "QUARANTINED", "DEPLETED"])

    selected_facility = ""
    show_facility_filter = False
    can_edit_reorder = False

    if _is_branch_officer(user):
        if not user.hospital_id:
            messages.error(request, "No branch facility is assigned to your account.")
            return redirect("dashboard")
        qs = qs.filter(hospital_id=user.hospital_id)
        batch_qs = batch_qs.filter(hospital_id=user.hospital_id)
        template_name = "myapp/inventory/branch_inventory.html"
    elif _is_warehouse_officer(user):
        if not user.hospital_id:
            messages.error(request, "No warehouse facility is assigned to your account.")
            return redirect("dashboard")
        qs = qs.filter(hospital_id=user.hospital_id)
        batch_qs = batch_qs.filter(hospital_id=user.hospital_id)
        can_edit_reorder = True
        template_name = "myapp/inventory/warehouse_inventory.html"
    else:
        # ROLE_ADMIN / ROLE_HOSPITAL_ADMIN
        selected_facility = request.GET.get("facility", "")
        if selected_facility:
            qs = qs.filter(hospital_id=selected_facility)
            batch_qs = batch_qs.filter(hospital_id=selected_facility)
        show_facility_filter = True
        can_edit_reorder = True
        template_name = "myapp/inventory/main_hospital_inventory.html"

    category_id = request.GET.get("category", "")
    if category_id:
        qs = qs.filter(commodity__category_id=category_id)

    low_stock_only = request.GET.get("low_stock") == "1"
    if low_stock_only:
        qs = qs.filter(quantity_on_hand__lte=F("reorder_level"))

    inventory_items = qs.order_by("hospital__name", "commodity__name")
    totals = inventory_items.aggregate(
        total_on_hand=Sum("quantity_on_hand"),
        total_reserved=Sum("reserved_quantity"),
    )

    context = {
        "role_code": role_code,
        "inventory_items": inventory_items,
        "hospitals": Hospital.objects.filter(is_active=True).order_by("name") if show_facility_filter else [],
        "categories": CommodityCategory.objects.filter(is_active=True).order_by("name"),
        "selected_facility": selected_facility,
        "selected_category": category_id,
        "low_stock_only": low_stock_only,
        "show_facility_filter": show_facility_filter,
        "can_edit_reorder": can_edit_reorder,
        "total_on_hand": totals["total_on_hand"] or 0,
        "total_reserved": totals["total_reserved"] or 0,
        "low_stock_count": inventory_items.filter(quantity_on_hand__lte=F("reorder_level")).count(),
        "expiring_soon_count": batch_qs.count(),
    }

    if _is_warehouse_officer(user):
        context["recent_receipts"] = (
            SupplierReceipt.objects.filter(receiving_hospital_id=user.hospital_id)
            .select_related("received_by")
            .order_by("-created_at")[:10]
        )

    return render(request, template_name, context)


@login_required
@roles_required("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN", "ROLE_WAREHOUSE")
@require_POST
def update_reorder_level_view(request, inventory_id):
    inv = get_object_or_404(Inventory, pk=inventory_id)
    if not can_access_facility(request.user, inv.hospital_id):
        messages.error(request, "You do not have access to this facility's inventory.")
        return redirect("inventory_list")

    form = ReorderLevelForm(request.POST, instance=inv)
    if form.is_valid():
        with transaction.atomic():
            locked_inv = Inventory.objects.select_for_update().get(pk=inv.pk)
            old_level = locked_inv.reorder_level
            locked_inv.reorder_level = form.cleaned_data["reorder_level"]
            locked_inv.save(update_fields=["reorder_level", "last_updated_at"])

            AuditLog.objects.create(
                user=request.user,
                hospital=locked_inv.hospital,
                action="UPDATE_REORDER_LEVEL",
                entity_name="Inventory",
                entity_id=str(locked_inv.pk),
                description=(
                    f"Updated reorder level for {locked_inv.commodity.name} at "
                    f"{locked_inv.hospital.name} from {old_level} to {locked_inv.reorder_level}."
                ),
            )
        messages.success(request, "Reorder level updated.")
    else:
        messages.error(request, "Invalid reorder level value.")

    return redirect("inventory_list")


@login_required
@roles_required("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN", "ROLE_WAREHOUSE")
def receive_shipment_view(request):
    user = request.user
    if _is_warehouse_officer(user) and not user.hospital_id:
        messages.error(request, "No warehouse facility is assigned to your account.")
        return redirect("dashboard")

    header_form = SupplierReceiptForm(request.POST or None, user=user)
    item_formset = SupplierReceiptItemFormSet(request.POST or None, prefix="items")

    if request.method == "POST" and header_form.is_valid() and item_formset.is_valid():
        items_data = []
        for item_form in item_formset:
            data = item_form.cleaned_data
            if not data or data.get("DELETE"):
                continue
            commodity = data.get("commodity")
            batch_number = (data.get("batch_number") or "").strip()
            expiry_date = data.get("expiry_date")
            qty = data.get("quantity_received")
            if commodity and batch_number and expiry_date and qty:
                items_data.append(
                    {
                        "commodity_id": commodity.pk,
                        "batch_number": batch_number,
                        "expiry_date": expiry_date,
                        "quantity_received": qty,
                        "unit_cost": data.get("unit_cost"),
                    }
                )

        if not items_data:
            messages.error(request, "Add at least one complete commodity row to record a shipment.")
        else:
            try:
                receipt = receive_supplier_shipment(
                    receiving_hospital=header_form.cleaned_data["receiving_hospital"],
                    received_by=user,
                    supplier_name=header_form.cleaned_data["supplier_name"],
                    receipt_date=header_form.cleaned_data["receipt_date"],
                    items_data=items_data,
                    delivery_note_ref=(header_form.cleaned_data.get("delivery_note_ref") or "").strip() or None,
                    remarks=(header_form.cleaned_data.get("remarks") or "").strip() or None,
                    ip_address=get_client_ip(request),
                )
                messages.success(
                    request,
                    f"Supplier shipment recorded under receipt {receipt.receipt_number}.",
                )
                return redirect("inventory_list")
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
            except Exception as exc:
                messages.error(request, str(exc))

    receipts_qs = SupplierReceipt.objects.select_related("receiving_hospital", "received_by").order_by("-created_at")
    if _is_warehouse_officer(user) and user.hospital_id:
        receipts_qs = receipts_qs.filter(receiving_hospital_id=user.hospital_id)

    return render(
        request,
        "myapp/inventory/warehouse_inventory.html",
        {
            "header_form": header_form,
            "item_formset": item_formset,
            "recent_receipts": receipts_qs[:15],
            "is_receiving_mode": True,
        },
    )


@login_required
def batch_list_view(request):
    user = request.user
    role_code = _role_code(user)
    today = timezone.localdate()

    qs = InventoryBatch.objects.select_related("hospital", "commodity").order_by(
        "expiry_date", "received_date", "batch_id"
    )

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

    status_filter = request.GET.get("status", "")
    if status_filter:
        qs = qs.filter(batch_status=status_filter)

    expiring_days = request.GET.get("expiring_within", "")
    if expiring_days and expiring_days.isdigit():
        cutoff = today + timedelta(days=int(expiring_days))
        qs = qs.filter(expiry_date__gte=today, expiry_date__lte=cutoff)

    return render(
        request,
        "myapp/inventory/branch_inventory.html",
        {
            "role_code": role_code,
            "batches": qs,
            "today": today,
            "hospitals": Hospital.objects.filter(is_active=True).order_by("name") if show_facility_filter else [],
            "selected_facility": selected_facility,
            "show_facility_filter": show_facility_filter,
            "status_filter": status_filter,
            "expiring_within": expiring_days,
        },
    )


@login_required
def commodity_list_view(request):
    role_code = _role_code(request)
    can_manage_catalog = role_code in ("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN", "ROLE_WAREHOUSE")
    commodities = Commodity.objects.select_related("category").order_by("name")
    return render(
        request,
        "myapp/inventory/commodities.html",
        {
            "role_code": role_code,
            "commodities": commodities,
            "can_manage_catalog": can_manage_catalog,
        },
    )


@login_required
@roles_required("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN", "ROLE_WAREHOUSE")
def create_commodity_view(request):
    form = CommodityForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        commodity = form.save()
        AuditLog.objects.create(
            user=request.user,
            hospital=request.user.hospital,
            action="CREATE_COMMODITY",
            entity_name="Commodity",
            entity_id=str(commodity.pk),
            description=f"Created commodity '{commodity.name}' ({commodity.commodity_code}).",
        )
        messages.success(request, f"Commodity '{commodity.name}' added.")
        return redirect("commodity_list")

    return render(
        request,
        "myapp/inventory/commodities.html",
        {
            "role_code": _role_code(request.user),
            "form": form,
            "commodities": Commodity.objects.select_related("category").order_by("name"),
            "can_manage_catalog": True,
        },
    )