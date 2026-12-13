from django import forms
from django.forms import BaseFormSet, formset_factory
from django.utils import timezone

from .models import (
    BranchRequest,
    Commodity,
    Hospital,
    Inventory,
    InventoryBatch,
)


class LoginForm(forms.Form):
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Enter username",
                "autocomplete": "username",
            }
        ),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={
                "class": "form-control",
                "placeholder": "Enter password",
                "autocomplete": "current-password",
            }
        ),
    )


class BranchHospitalForm(forms.ModelForm):
    class Meta:
        model = Hospital
        fields = [
            "hospital_code",
            "name",
            "parent_hospital",
            "county",
            "sub_county",
            "address",
            "phone",
            "email",
            "is_active",
        ]
        widgets = {
            "hospital_code": forms.TextInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "placeholder": "e.g., BR-NKR-04",
                }
            ),
            "name": forms.TextInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "placeholder": "Branch hospital name",
                }
            ),
            "parent_hospital": forms.Select(
                attrs={"class": "form-select form-select-sm"}
            ),
            "county": forms.TextInput(
                attrs={"class": "form-control form-control-sm"}
            ),
            "sub_county": forms.TextInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "placeholder": "e.g., Njoro, Naivasha, Nakuru East",
                }
            ),
            "address": forms.TextInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "placeholder": "Physical location / street",
                }
            ),
            "phone": forms.TextInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "placeholder": "e.g., +254700000000",
                }
            ),
            "email": forms.EmailInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "placeholder": "branch@facility.go.ke",
                }
            ),
            "is_active": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["parent_hospital"].queryset = Hospital.objects.filter(
            facility_type=Hospital.FacilityType.MAIN_HOSPITAL,
            is_active=True,
        ).order_by("name")
        self.fields["parent_hospital"].required = True
        if not self.instance.pk:
            self.fields["county"].initial = "Nakuru"
            self.fields["is_active"].initial = True

    def clean_hospital_code(self):
        code = (self.cleaned_data.get("hospital_code") or "").strip().upper()
        if not code:
            raise forms.ValidationError("Hospital code is required.")
        qs = Hospital.objects.filter(hospital_code__iexact=code)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A facility with this hospital code already exists.")
        return code

    def clean(self):
        cleaned = super().clean()
        instance = self.instance
        instance.facility_type = Hospital.FacilityType.BRANCH_HOSPITAL
        instance.hospital_code = cleaned.get("hospital_code") or instance.hospital_code
        instance.name = cleaned.get("name") or instance.name
        instance.parent_hospital = cleaned.get("parent_hospital")
        instance.county = cleaned.get("county") or "Nakuru"
        instance.sub_county = cleaned.get("sub_county")
        instance.address = cleaned.get("address")
        instance.phone = cleaned.get("phone")
        instance.email = cleaned.get("email")
        instance.is_active = cleaned.get("is_active", True)
        instance.clean()
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.facility_type = Hospital.FacilityType.BRANCH_HOSPITAL
        if commit:
            instance.save()
        return instance


class ReorderLevelForm(forms.ModelForm):
    class Meta:
        model = Inventory
        fields = ["reorder_level"]
        widgets = {
            "reorder_level": forms.NumberInput(
                attrs={
                    "class": "form-control form-control-sm ms-reorder-input",
                    "min": 0,
                }
            )
        }


class CommodityForm(forms.ModelForm):
    class Meta:
        model = Commodity
        fields = [
            "category",
            "commodity_code",
            "name",
            "unit_of_measure",
            "minimum_stock_level",
            "description",
            "status",
        ]
        widgets = {
            "category": forms.Select(attrs={"class": "form-select form-select-sm"}),
            "commodity_code": forms.TextInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "placeholder": "e.g., MED-AMX-500",
                }
            ),
            "name": forms.TextInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "placeholder": "Commodity name",
                }
            ),
            "unit_of_measure": forms.TextInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "placeholder": "e.g., Pack, Box, Vial, Bottle",
                }
            ),
            "minimum_stock_level": forms.NumberInput(
                attrs={"class": "form-control form-control-sm", "min": 0}
            ),
            "description": forms.Textarea(
                attrs={"class": "form-control form-control-sm", "rows": 2}
            ),
            "status": forms.Select(attrs={"class": "form-select form-select-sm"}),
        }


class SupplierReceiptForm(forms.Form):
    receiving_hospital = forms.ModelChoiceField(
        queryset=Hospital.objects.none(),
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    supplier_name = forms.CharField(
        max_length=200,
        widget=forms.TextInput(
            attrs={
                "class": "form-control form-control-sm",
                "placeholder": "e.g., KEMSA Central Medical Stores",
            }
        ),
    )
    receipt_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control form-control-sm"}
        ),
    )
    delivery_note_ref = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-control form-control-sm",
                "placeholder": "Delivery note / waybill reference",
            }
        ),
    )
    remarks = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control form-control-sm", "rows": 2}
        ),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = Hospital.objects.filter(is_active=True).order_by("name")
        role_code = getattr(getattr(user, "role", None), "role_code", "") if user else ""
        if role_code in ("ROLE_BRANCH_OFFICER", "ROLE_WAREHOUSE") and getattr(user, "hospital_id", None):
            qs = qs.filter(pk=user.hospital_id)
            self.fields["receiving_hospital"].initial = user.hospital_id
        self.fields["receiving_hospital"].queryset = qs


class SupplierReceiptItemForm(forms.Form):
    commodity = forms.ModelChoiceField(
        queryset=Commodity.objects.filter(status="ACTIVE").order_by("name"),
        required=False,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    batch_number = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-control form-control-sm",
                "placeholder": "Batch / Lot #",
            }
        ),
    )
    expiry_date = forms.DateField(
        required=False,
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control form-control-sm"}
        ),
    )
    quantity_received = forms.IntegerField(
        min_value=1,
        required=False,
        widget=forms.NumberInput(
            attrs={"class": "form-control form-control-sm", "min": 1}
        ),
    )
    unit_cost = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=0,
        required=False,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control form-control-sm",
                "step": "0.01",
                "min": 0,
            }
        ),
    )


class _BaseReceiptItemFormSet(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            commodity = form.cleaned_data.get("commodity")
            batch_number = (form.cleaned_data.get("batch_number") or "").strip()
            expiry_date = form.cleaned_data.get("expiry_date")
            qty = form.cleaned_data.get("quantity_received")
            if any([commodity, batch_number, expiry_date, qty]):
                if not all([commodity, batch_number, expiry_date, qty]):
                    raise forms.ValidationError(
                        "Each populated shipment row requires commodity, batch number, expiry date, and quantity."
                    )


SupplierReceiptItemFormSet = formset_factory(
    SupplierReceiptItemForm,
    formset=_BaseReceiptItemFormSet,
    extra=3,
    can_delete=True,
)


class BranchRequestForm(forms.Form):
    branch_hospital = forms.ModelChoiceField(
        queryset=Hospital.objects.none(),
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    target_hospital = forms.ModelChoiceField(
        queryset=Hospital.objects.none(),
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    request_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control form-control-sm"}
        ),
    )
    reason = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control form-control-sm", "rows": 2}
        ),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        active_hospitals = Hospital.objects.filter(is_active=True).order_by("name")
        branch_qs = active_hospitals.filter(facility_type="BRANCH_HOSPITAL")
        target_qs = active_hospitals.filter(facility_type="MAIN_HOSPITAL")

        role_code = getattr(getattr(user, "role", None), "role_code", "") if user else ""
        if role_code == "ROLE_BRANCH_OFFICER" and getattr(user, "hospital_id", None):
            branch_qs = active_hospitals.filter(pk=user.hospital_id)
            self.fields["branch_hospital"].initial = user.hospital_id
            user_hospital = user.hospital
            if user_hospital and user_hospital.parent_hospital_id:
                target_qs = active_hospitals.filter(pk=user_hospital.parent_hospital_id)
                self.fields["target_hospital"].initial = user_hospital.parent_hospital_id
        elif target_qs.count() == 1:
            self.fields["target_hospital"].initial = target_qs.first().pk

        self.fields["branch_hospital"].queryset = branch_qs
        self.fields["target_hospital"].queryset = target_qs


class BranchRequestItemForm(forms.Form):
    commodity = forms.ModelChoiceField(
        queryset=Commodity.objects.filter(status="ACTIVE").order_by("name"),
        required=False,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    requested_quantity = forms.IntegerField(
        min_value=1,
        required=False,
        widget=forms.NumberInput(
            attrs={"class": "form-control form-control-sm", "min": 1}
        ),
    )
    item_remarks = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control form-control-sm"}),
    )


class _BaseRequestItemFormSet(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            commodity = form.cleaned_data.get("commodity")
            qty = form.cleaned_data.get("requested_quantity")
            if (commodity and not qty) or (qty and not commodity):
                raise forms.ValidationError(
                    "Select both a commodity and requested quantity for each line item."
                )


BranchRequestItemFormSet = formset_factory(
    BranchRequestItemForm,
    formset=_BaseRequestItemFormSet,
    extra=3,
    can_delete=True,
)


class RequestReviewForm(forms.Form):
    DECISION_CHOICES = [
        ("APPROVE", "Approve"),
        ("REJECT", "Reject"),
    ]
    decision = forms.ChoiceField(
        choices=DECISION_CHOICES,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    review_notes = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control form-control-sm"}),
    )
    rejection_reason = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control form-control-sm", "rows": 2}
        ),
    )

    def __init__(self, *args, branch_request=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.branch_request = branch_request
        if branch_request is not None:
            for item in branch_request.items.all():
                field_name = f"approved_qty_{item.request_item_id}"
                self.fields[field_name] = forms.IntegerField(
                    min_value=0,
                    max_value=item.requested_quantity,
                    initial=(
                        item.approved_quantity
                        if item.approved_quantity is not None
                        else item.requested_quantity
                    ),
                    required=False,
                    widget=forms.NumberInput(
                        attrs={
                            "class": "form-control form-control-sm",
                            "min": 0,
                            "max": item.requested_quantity,
                        }
                    ),
                )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("decision") == "REJECT" and not (
            cleaned.get("rejection_reason") or ""
        ).strip():
            self.add_error(
                "rejection_reason",
                "Provide a rejection reason when rejecting a request.",
            )
        return cleaned


class StockTransferDispatchForm(forms.Form):
    source_hospital = forms.ModelChoiceField(
        queryset=Hospital.objects.none(),
        required=False,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    destination_hospital = forms.ModelChoiceField(
        queryset=Hospital.objects.none(),
        required=False,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    branch_request = forms.ModelChoiceField(
        queryset=BranchRequest.objects.none(),
        required=False,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    dispatch_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control form-control-sm"}
        ),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control form-control-sm", "rows": 2}
        ),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        active_hospitals = Hospital.objects.filter(is_active=True).order_by("name")
        source_qs = active_hospitals.filter(facility_type="MAIN_HOSPITAL")
        dest_qs = active_hospitals.filter(facility_type="BRANCH_HOSPITAL")
        req_qs = BranchRequest.objects.filter(
            status__in=["APPROVED", "PARTIALLY_APPROVED"]
        ).order_by("-created_at")

        role_code = getattr(getattr(user, "role", None), "role_code", "") if user else ""
        if role_code == "ROLE_WAREHOUSE" and getattr(user, "hospital_id", None):
            source_qs = active_hospitals.filter(pk=user.hospital_id)
            self.fields["source_hospital"].initial = user.hospital_id
            req_qs = req_qs.filter(target_hospital_id=user.hospital_id)
        elif source_qs.count() == 1:
            self.fields["source_hospital"].initial = source_qs.first().pk

        self.fields["source_hospital"].queryset = source_qs
        self.fields["destination_hospital"].queryset = dest_qs
        self.fields["branch_request"].queryset = req_qs

    def clean(self):
        cleaned = super().clean()
        branch_req = cleaned.get("branch_request")
        source = cleaned.get("source_hospital")
        dest = cleaned.get("destination_hospital")

        if branch_req:
            if not source:
                cleaned["source_hospital"] = branch_req.target_hospital
            if not dest:
                cleaned["destination_hospital"] = branch_req.branch_hospital
        else:
            if not source:
                self.add_error("source_hospital", "Select a source hospital or an approved branch request.")
            if not dest:
                self.add_error("destination_hospital", "Select a destination branch hospital or an approved branch request.")
        return cleaned


class DispatchTransferForm(StockTransferDispatchForm):
    waybill_number = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-control form-control-sm",
                "placeholder": "Waybill / dispatch ref",
            }
        ),
    )
    remarks = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control form-control-sm", "rows": 2}
        ),
    )

    def __init__(self, *args, user=None, branch_request=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        if branch_request is not None:
            self.fields["branch_request"].initial = branch_request.pk
            self.fields["source_hospital"].initial = branch_request.target_hospital_id
            self.fields["destination_hospital"].initial = branch_request.branch_hospital_id

    def clean(self):
        cleaned = super().clean()
        if not (cleaned.get("remarks") or "").strip() and (cleaned.get("notes") or "").strip():
            cleaned["remarks"] = cleaned["notes"].strip()
        return cleaned


class DispatchTransferItemForm(forms.Form):
    commodity = forms.ModelChoiceField(
        queryset=Commodity.objects.filter(status="ACTIVE").order_by("name"),
        required=False,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    batch = forms.ModelChoiceField(
        queryset=InventoryBatch.objects.filter(quantity_on_hand__gt=0).order_by("expiry_date"),
        required=False,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    quantity_dispatched = forms.IntegerField(
        min_value=1,
        required=False,
        widget=forms.NumberInput(
            attrs={"class": "form-control form-control-sm", "min": 1}
        ),
    )


class _BaseDispatchItemFormSet(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            commodity = form.cleaned_data.get("commodity")
            qty = form.cleaned_data.get("quantity_dispatched")
            if (commodity and not qty) or (qty and not commodity):
                raise forms.ValidationError(
                    "Select both a commodity and dispatch quantity for each line item."
                )


DispatchTransferItemFormSet = formset_factory(
    DispatchTransferItemForm,
    formset=_BaseDispatchItemFormSet,
    extra=3,
    can_delete=True,
)


class DeliveryConfirmForm(forms.Form):
    delivery_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control form-control-sm"}
        ),
    )

    def __init__(self, *args, delivery=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.delivery = delivery
        if delivery is not None:
            for item in delivery.items.all():
                qty_field = f"received_qty_{item.delivery_item_id}"
                reason_field = f"discrepancy_reason_{item.delivery_item_id}"
                self.fields[qty_field] = forms.IntegerField(
                    min_value=0,
                    max_value=item.dispatched_quantity,
                    initial=item.dispatched_quantity,
                    widget=forms.NumberInput(
                        attrs={
                            "class": "form-control form-control-sm",
                            "min": 0,
                            "max": item.dispatched_quantity,
                        }
                    ),
                )
                self.fields[reason_field] = forms.CharField(
                    max_length=255,
                    required=False,
                    widget=forms.TextInput(
                        attrs={"class": "form-control form-control-sm"}
                    ),
                )

    def clean(self):
        cleaned = super().clean()
        if self.delivery is not None:
            for item in self.delivery.items.all():
                qty_val = cleaned.get(f"received_qty_{item.delivery_item_id}")
                reason_val = (
                    cleaned.get(f"discrepancy_reason_{item.delivery_item_id}") or ""
                ).strip()
                if (
                    qty_val is not None
                    and qty_val < item.dispatched_quantity
                    and not reason_val
                ):
                    self.add_error(
                        f"discrepancy_reason_{item.delivery_item_id}",
                        "Reason is required when received quantity is less than dispatched quantity.",
                    )
        return cleaned