from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render

from .forms import DeliveryConfirmForm, StockTransferDispatchForm
from .models import BranchRequest, Delivery, StockTransfer
from .permissions import can_access_facility, roles_required
from .services import confirm_delivery, dispatch_stock_transfer, get_client_ip


def _role_code(user) -> str:
    return getattr(getattr(user, "role", None), "role_code", "") or ""


@login_required
def transfers_deliveries_view(request):
    user = request.user
    role_code = _role_code(user)

    transfers_qs = StockTransfer.objects.select_related(
        "source_hospital", "destination_hospital", "dispatched_by", "request"
    ).order_by("-created_at")
    deliveries_qs = (
        Delivery.objects.select_related("transfer", "receiving_hospital", "confirmed_by")
        .prefetch_related("items__commodity", "items__batch")
        .order_by("-created_at")
    )

    can_dispatch = role_code in ("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN", "ROLE_WAREHOUSE")

    if role_code == "ROLE_BRANCH_OFFICER":
        if not user.hospital_id:
            messages.error(request, "No branch facility is assigned to your account.")
            return redirect("dashboard")
        transfers_qs = transfers_qs.filter(destination_hospital_id=user.hospital_id)
        deliveries_qs = deliveries_qs.filter(receiving_hospital_id=user.hospital_id)
    elif role_code == "ROLE_WAREHOUSE" and user.hospital_id:
        transfers_qs = transfers_qs.filter(source_hospital_id=user.hospital_id)

    context = {
        "role_code": role_code,
        "transfers": transfers_qs,
        "deliveries": deliveries_qs,
        "can_dispatch": can_dispatch,
    }
    if can_dispatch:
        context["dispatch_form"] = StockTransferDispatchForm(user=user)
        context["approved_requests"] = BranchRequest.objects.filter(
            status__in=["APPROVED", "PARTIALLY_APPROVED"]
        ).select_related("branch_hospital", "target_hospital")

    return render(request, "myapp/distribution/transfers_deliveries.html", context)


@login_required
@roles_required("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN", "ROLE_WAREHOUSE")
def dispatch_transfer_view(request):
    user = request.user
    role_code = _role_code(user)

    approved_requests = BranchRequest.objects.filter(
        status__in=["APPROVED", "PARTIALLY_APPROVED"]
    ).select_related("branch_hospital", "target_hospital")
    form = StockTransferDispatchForm(request.POST or None, user=user)

    if request.method == "POST" and form.is_valid():
        branch_req = form.cleaned_data.get("branch_request")
        source_hosp = branch_req.target_hospital if branch_req else form.cleaned_data["source_hospital"]
        dest_hosp = branch_req.branch_hospital if branch_req else form.cleaned_data["destination_hospital"]

        try:
            transfer = dispatch_stock_transfer(
                source_hospital=source_hosp,
                destination_hospital=dest_hosp,
                dispatched_by=user,
                dispatch_date=form.cleaned_data["dispatch_date"],
                branch_request=branch_req,
                notes=(form.cleaned_data.get("notes") or "").strip() or None,
                ip_address=get_client_ip(request),
            )
            messages.success(
                request,
                f"Stock transfer {transfer.transfer_number} dispatched via FEFO.",
            )
            return redirect("transfers_deliveries")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        except Exception as exc:
            messages.error(request, str(exc))

    transfers_qs = StockTransfer.objects.select_related(
        "source_hospital", "destination_hospital"
    ).order_by("-created_at")
    deliveries_qs = Delivery.objects.select_related(
        "transfer", "receiving_hospital"
    ).order_by("-created_at")
    if role_code == "ROLE_WAREHOUSE" and user.hospital_id:
        transfers_qs = transfers_qs.filter(source_hospital_id=user.hospital_id)

    return render(
        request,
        "myapp/distribution/transfers_deliveries.html",
        {
            "role_code": role_code,
            "dispatch_form": form,
            "approved_requests": approved_requests,
            "transfers": transfers_qs[:15],
            "deliveries": deliveries_qs[:15],
            "can_dispatch": True,
        },
    )


@login_required
def confirm_delivery_view(request, delivery_id):
    delivery = get_object_or_404(
        Delivery.objects.select_related("transfer", "receiving_hospital")
        .prefetch_related("items__commodity", "items__batch"),
        pk=delivery_id,
    )
    if not can_access_facility(request.user, delivery.receiving_hospital_id):
        messages.error(request, "You are not authorized to confirm this delivery.")
        return redirect("transfers_deliveries")

    form = DeliveryConfirmForm(request.POST or None, delivery=delivery)
    if request.method == "POST" and form.is_valid():
        received_quantities = {}
        discrepancy_reasons = {}
        for item in delivery.items.all():
            qty_key = f"received_qty_{item.pk}"
            reason_key = f"discrepancy_reason_{item.pk}"
            if qty_key in form.cleaned_data and form.cleaned_data[qty_key] is not None:
                received_quantities[item.pk] = form.cleaned_data[qty_key]
            if reason_key in form.cleaned_data:
                discrepancy_reasons[item.pk] = (form.cleaned_data[reason_key] or "").strip()

        try:
            confirm_delivery(
                delivery=delivery,
                confirmed_by=request.user,
                delivery_date=form.cleaned_data["delivery_date"],
                received_quantities=received_quantities,
                discrepancy_reasons=discrepancy_reasons,
                ip_address=get_client_ip(request),
            )
            messages.success(
                request,
                f"Delivery {delivery.delivery_reference} confirmed.",
            )
            return redirect("transfers_deliveries")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        except Exception as exc:
            messages.error(request, str(exc))

    role_code = _role_code(request.user)
    deliveries_qs = Delivery.objects.select_related("transfer", "receiving_hospital").order_by("-created_at")
    if role_code == "ROLE_BRANCH_OFFICER" and request.user.hospital_id:
        deliveries_qs = deliveries_qs.filter(receiving_hospital_id=request.user.hospital_id)

    return render(
        request,
        "myapp/distribution/transfers_deliveries.html",
        {
            "role_code": role_code,
            "active_delivery": delivery,
            "confirm_form": form,
            "transfers": StockTransfer.objects.select_related(
                "source_hospital", "destination_hospital"
            ).order_by("-created_at")[:15],
            "deliveries": deliveries_qs[:15],
            "can_dispatch": role_code in ("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN", "ROLE_WAREHOUSE"),
        },
    )