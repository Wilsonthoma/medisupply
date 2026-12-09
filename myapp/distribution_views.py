from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .forms import (
    DeliveryConfirmForm,
    DispatchTransferForm,
    DispatchTransferItemFormSet,
)
from .models import BranchRequest, Hospital, StockTransfer
from .permissions import roles_required
from .services import dispatch_stock_transfer, get_client_ip

try:
    from .services import confirm_transfer_delivery
except ImportError:
    from .services import confirm_delivery as confirm_transfer_delivery


def _role_code(user) -> str:
    return getattr(getattr(user, "role", None), "role_code", "") or ""


@login_required
def transfers_deliveries_view(request):
    user = request.user
    role_code = _role_code(user)

    qs = (
        StockTransfer.objects.select_related(
            "source_hospital",
            "destination_hospital",
            "request",
            "dispatched_by",
            "delivery",
        )
        .prefetch_related("items__commodity", "items__batch")
        .order_by("-created_at")
    )

    selected_facility = ""
    show_facility_filter = False
    can_dispatch = role_code in ("ROLE_WAREHOUSE", "ROLE_HOSPITAL_ADMIN", "ROLE_ADMIN")
    can_confirm_delivery = role_code in (
        "ROLE_BRANCH_OFFICER",
        "ROLE_WAREHOUSE",
        "ROLE_HOSPITAL_ADMIN",
        "ROLE_ADMIN",
    )

    if role_code == "ROLE_BRANCH_OFFICER":
        if not user.hospital_id:
            messages.error(request, "No branch facility is assigned to your account.")
            return redirect("dashboard")
        qs = qs.filter(destination_hospital_id=user.hospital_id)
    elif role_code == "ROLE_WAREHOUSE":
        if not user.hospital_id:
            messages.error(request, "No warehouse facility is assigned to your account.")
            return redirect("dashboard")
        qs = qs.filter(
            Q(source_hospital_id=user.hospital_id) | Q(destination_hospital_id=user.hospital_id)
        )
    else:
        selected_facility = request.GET.get("facility", "")
        if selected_facility:
            qs = qs.filter(
                Q(source_hospital_id=selected_facility) | Q(destination_hospital_id=selected_facility)
            )
        show_facility_filter = True

    status_filter = request.GET.get("status", "")
    if status_filter:
        qs = qs.filter(status=status_filter)

    return render(
        request,
        "myapp/distribution/transfers_deliveries.html",
        {
            "role_code": role_code,
            "transfers": qs,
            "hospitals": (
                Hospital.objects.filter(is_active=True).order_by("name")
                if show_facility_filter
                else []
            ),
            "selected_facility": selected_facility,
            "show_facility_filter": show_facility_filter,
            "status_filter": status_filter,
            "can_dispatch": can_dispatch,
            "can_confirm_delivery": can_confirm_delivery,
        },
    )


@login_required
@roles_required("ROLE_WAREHOUSE", "ROLE_HOSPITAL_ADMIN", "ROLE_ADMIN")
def dispatch_transfer_view(request, request_id=None):
    user = request.user
    role_code = _role_code(user)

    if role_code == "ROLE_WAREHOUSE" and not user.hospital_id:
        messages.error(request, "No warehouse facility is assigned to your account.")
        return redirect("dashboard")

    approved_requests = (
        BranchRequest.objects.filter(status__in=["APPROVED", "PARTIALLY_APPROVED"])
        .select_related("branch_hospital", "target_hospital")
        .order_by("-created_at")
    )
    if role_code == "ROLE_WAREHOUSE":
        approved_requests = approved_requests.filter(target_hospital_id=user.hospital_id)

    selected_request = None
    req_param_id = request_id or request.GET.get("request_id")
    if req_param_id:
        selected_request = get_object_or_404(approved_requests, pk=req_param_id)

    header_form = DispatchTransferForm(
        request.POST or None,
        user=user,
        branch_request=selected_request,
    )
    item_formset = DispatchTransferItemFormSet(request.POST or None, prefix="items")

    if request.method == "POST":
        if header_form.is_valid() and item_formset.is_valid():
            items_data = []
            for item_form in item_formset:
                data = item_form.cleaned_data
                if not data or data.get("DELETE"):
                    continue
                commodity = data.get("commodity")
                qty = data.get("quantity_dispatched")
                if commodity and qty:
                    items_data.append(
                        {
                            "commodity_id": commodity.pk,
                            "batch_id": data.get("batch").pk if data.get("batch") else None,
                            "quantity_dispatched": qty,
                        }
                    )

            if not items_data:
                messages.error(request, "Include at least one commodity item to dispatch.")
            else:
                try:
                    transfer = dispatch_stock_transfer(
                        source_hospital=header_form.cleaned_data["source_hospital"],
                        destination_hospital=header_form.cleaned_data["destination_hospital"],
                        dispatched_by=user,
                        dispatch_date=header_form.cleaned_data["dispatch_date"],
                        items_data=items_data,
                        branch_request=header_form.cleaned_data.get("branch_request"),
                        waybill_number=(header_form.cleaned_data.get("waybill_number") or "").strip() or None,
                        remarks=(header_form.cleaned_data.get("remarks") or "").strip() or None,
                        ip_address=get_client_ip(request),
                    )
                    messages.success(
                        request,
                        f"Stock transfer {transfer.transfer_number} dispatched.",
                    )
                    return redirect("transfers_deliveries")
                except ValidationError as exc:
                    messages.error(request, "; ".join(exc.messages))
                except Exception as exc:
                    messages.error(request, str(exc))
        else:
            messages.error(request, "Please fix the highlighted dispatch fields before submitting.")

    return render(
        request,
        "myapp/distribution/dispatch_transfer.html",
        {
            "role_code": role_code,
            "header_form": header_form,
            "item_formset": item_formset,
            "approved_requests": approved_requests,
            "selected_request": selected_request,
        },
    )


@login_required
@roles_required("ROLE_BRANCH_OFFICER", "ROLE_WAREHOUSE", "ROLE_HOSPITAL_ADMIN", "ROLE_ADMIN")
def confirm_delivery_view(request, transfer_id):
    user = request.user
    role_code = _role_code(user)

    transfer = get_object_or_404(
        StockTransfer.objects.select_related(
            "source_hospital", "destination_hospital", "request", "delivery"
        ).prefetch_related("items__commodity", "items__batch"),
        pk=transfer_id,
    )

    if (
        role_code in ("ROLE_BRANCH_OFFICER", "ROLE_WAREHOUSE")
        and transfer.destination_hospital_id != user.hospital_id
    ):
        messages.error(request, "You can only confirm deliveries assigned to your facility.")
        return redirect("transfers_deliveries")

    form = DeliveryConfirmForm(request.POST or None, delivery=transfer)

    if request.method == "POST" and form.is_valid():
        received_quantities = {}
        discrepancy_reasons = {}
        for item in transfer.items.all():
            item_key = getattr(item, "delivery_item_id", item.pk)
            qty_field = f"received_qty_{item_key}"
            reason_field = f"discrepancy_reason_{item_key}"
            if qty_field in form.cleaned_data and form.cleaned_data[qty_field] is not None:
                received_quantities[item.pk] = form.cleaned_data[qty_field]
            reason_val = (form.cleaned_data.get(reason_field) or "").strip()
            if reason_val:
                discrepancy_reasons[item.pk] = reason_val

        try:
            confirm_transfer_delivery(
                transfer=transfer,
                received_by=user,
                delivery_date=form.cleaned_data["delivery_date"],
                received_quantities=received_quantities,
                discrepancy_reasons=discrepancy_reasons,
                ip_address=get_client_ip(request),
            )
            messages.success(
                request,
                f"Delivery confirmed for transfer {transfer.transfer_number}.",
            )
            return redirect("transfers_deliveries")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        except Exception as exc:
            messages.error(request, str(exc))

    return render(
        request,
        "myapp/distribution/confirm_delivery.html",
        {
            "role_code": role_code,
            "transfer": transfer,
            "form": form,
        },
    )