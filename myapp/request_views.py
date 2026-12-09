from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render

from .forms import BranchRequestForm, BranchRequestItemFormSet, RequestReviewForm
from .models import BranchRequest
from .permissions import roles_required
from .services import create_branch_request, get_client_ip, review_branch_request


def _role_code(user) -> str:
    return getattr(getattr(user, "role", None), "role_code", "") or ""


@login_required
def request_list_view(request):
    user = request.user
    role_code = _role_code(user)

    qs = (
        BranchRequest.objects.select_related(
            "branch_hospital",
            "target_hospital",
            "requested_by",
            "reviewed_by",
        )
        .prefetch_related("items__commodity")
        .order_by("-created_at")
    )

    can_create_request = role_code == "ROLE_BRANCH_OFFICER"
    can_review_request = role_code in ("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN", "ROLE_WAREHOUSE")

    if role_code == "ROLE_BRANCH_OFFICER":
        if not user.hospital_id:
            messages.error(request, "No branch facility is assigned to your account.")
            return redirect("dashboard")
        qs = qs.filter(branch_hospital_id=user.hospital_id)
    elif role_code == "ROLE_WAREHOUSE":
        if not user.hospital_id:
            messages.error(request, "No warehouse facility is assigned to your account.")
            return redirect("dashboard")
        qs = qs.filter(target_hospital_id=user.hospital_id)

    status_filter = request.GET.get("status", "")
    if status_filter:
        qs = qs.filter(status=status_filter)

    context = {
        "role_code": role_code,
        "branch_requests": qs,
        "status_filter": status_filter,
        "can_create_request": can_create_request,
        "can_review_request": can_review_request,
        "is_new_request_mode": False,
    }
    if can_create_request:
        context["header_form"] = BranchRequestForm(user=user)
        context["item_formset"] = BranchRequestItemFormSet(prefix="items")

    return render(request, "myapp/requests/branch_requests.html", context)


@login_required
@roles_required("ROLE_BRANCH_OFFICER")
def create_request_view(request):
    user = request.user
    role_code = _role_code(user)
    if not user.hospital_id:
        messages.error(request, "No branch facility is assigned to your account.")
        return redirect("dashboard")

    header_form = BranchRequestForm(request.POST or None, user=user)
    item_formset = BranchRequestItemFormSet(request.POST or None, prefix="items")

    if request.method == "POST":
        if header_form.is_valid() and item_formset.is_valid():
            items_data = []
            for form_item in item_formset:
                data = form_item.cleaned_data
                if not data or data.get("DELETE"):
                    continue
                commodity = data.get("commodity")
                qty = data.get("requested_quantity")
                if commodity and qty:
                    items_data.append(
                        {
                            "commodity_id": commodity.pk,
                            "requested_quantity": qty,
                            "item_remarks": (data.get("item_remarks") or "").strip() or None,
                        }
                    )

            if not items_data:
                messages.error(request, "Include at least one commodity item with a quantity in the request.")
            else:
                try:
                    branch_req = create_branch_request(
                        branch_hospital=header_form.cleaned_data["branch_hospital"],
                        target_hospital=header_form.cleaned_data["target_hospital"],
                        requested_by=user,
                        request_date=header_form.cleaned_data["request_date"],
                        items_data=items_data,
                        reason=(header_form.cleaned_data.get("reason") or "").strip() or None,
                        ip_address=get_client_ip(request),
                    )
                    messages.success(
                        request,
                        f"Branch request {branch_req.request_number} submitted.",
                    )
                    return redirect("requests_list")
                except ValidationError as exc:
                    messages.error(request, "; ".join(exc.messages))
                except Exception as exc:
                    messages.error(request, str(exc))
        else:
            messages.error(request, "Please fix the highlighted requisition fields before submitting.")

    qs = (
        BranchRequest.objects.select_related("branch_hospital", "target_hospital", "requested_by")
        .prefetch_related("items__commodity")
        .filter(branch_hospital_id=user.hospital_id)
        .order_by("-created_at")
    )

    return render(
        request,
        "myapp/requests/branch_requests.html",
        {
            "role_code": role_code,
            "header_form": header_form,
            "item_formset": item_formset,
            "branch_requests": qs[:15],
            "can_create_request": True,
            "can_review_request": False,
            "is_new_request_mode": True,
        },
    )


@login_required
@roles_required("ROLE_ADMIN", "ROLE_HOSPITAL_ADMIN", "ROLE_WAREHOUSE")
def review_request_view(request, request_id):
    branch_request = get_object_or_404(
        BranchRequest.objects.select_related("branch_hospital", "target_hospital")
        .prefetch_related("items__commodity"),
        pk=request_id,
    )
    form = RequestReviewForm(request.POST or None, branch_request=branch_request)

    if request.method == "POST" and form.is_valid():
        decision = form.cleaned_data["decision"]
        item_approvals = {}
        for item in branch_request.items.all():
            field_name = f"approved_qty_{item.pk}"
            if field_name in form.cleaned_data and form.cleaned_data[field_name] is not None:
                item_approvals[item.pk] = form.cleaned_data[field_name]

        try:
            review_branch_request(
                branch_request=branch_request,
                reviewed_by=request.user,
                decision=decision,
                item_approvals=item_approvals,
                review_notes=(form.cleaned_data.get("review_notes") or "").strip() or None,
                rejection_reason=(form.cleaned_data.get("rejection_reason") or "").strip() or None,
                ip_address=get_client_ip(request),
            )
            messages.success(
                request,
                f"Request {branch_request.request_number} processed ({decision}).",
            )
            return redirect("requests_list")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        except Exception as exc:
            messages.error(request, str(exc))

    return render(
        request,
        "myapp/requests/request_approvals.html",
        {
            "role_code": _role_code(request.user),
            "branch_request": branch_request,
            "form": form,
        },
    )