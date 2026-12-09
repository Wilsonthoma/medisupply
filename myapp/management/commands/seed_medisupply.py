from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from myapp.models import (
    Commodity,
    CommodityCategory,
    Hospital,
    Inventory,
    InventoryBatch,
    Role,
    StockMovement,
    SupplierReceipt,
    SupplierReceiptItem,
)


class Command(BaseCommand):
    help = "Seed MEDISUPPLY roles, Nakuru County facilities, users, commodity catalog, and initial hub stock."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            default="lucy",
            help="Password applied to seeded user accounts (default: lucy).",
        )
        parser.add_argument(
            "--skip-stock",
            action="store_true",
            help="Seed only roles, facilities, users, and commodities without hub batches or stock.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        password = options["password"]
        skip_stock = options["skip_stock"]
        User = get_user_model()
        today = timezone.localdate()

        role_defs = [
            ("ROLE_ADMIN", "System Administrator", "Full system administration and access control."),
            ("ROLE_HOSPITAL_ADMIN", "Hospital Administrator", "Hub oversight, requisition review, and reporting."),
            ("ROLE_WAREHOUSE", "Warehouse Officer", "Inbound receipts, batch management, and FEFO dispatch."),
            ("ROLE_BRANCH_OFFICER", "Branch Facility Officer", "Branch stock, requisitions, and delivery confirmation."),
        ]

        roles = {}
        for role_code, role_name, description in role_defs:
            role_obj, _ = Role.objects.get_or_create(
                role_code=role_code,
                defaults={"role_name": role_name, "description": description},
            )
            updates = []
            if role_obj.role_name != role_name:
                role_obj.role_name = role_name
                updates.append("role_name")
            if role_obj.description != description:
                role_obj.description = description
                updates.append("description")
            if updates:
                role_obj.save(update_fields=updates)
            roles[role_code] = role_obj

        main_hospital, _ = Hospital.objects.get_or_create(
            hospital_code="HOSP-RVCRH",
            defaults={
                "name": "Rift Valley Central Referral Hospital",
                "facility_type": Hospital.FacilityType.MAIN_HOSPITAL,
                "county": "Nakuru",
                "sub_county": "Nakuru Town East",
                "is_active": True,
            },
        )

        branch_defs = [
            ("HOSP-SUBUKIA", "Subukia Community Clinic", "Subukia"),
            ("HOSP-BAHATI", "Bahati Sub-County Hospital", "Bahati"),
            ("HOSP-GILGIL", "Gilgil Health Centre", "Gilgil"),
        ]

        branches = {}
        for hospital_code, branch_name, sub_county in branch_defs:
            branch_obj, _ = Hospital.objects.get_or_create(
                hospital_code=hospital_code,
                defaults={
                    "name": branch_name,
                    "facility_type": Hospital.FacilityType.BRANCH_HOSPITAL,
                    "parent_hospital": main_hospital,
                    "county": "Nakuru",
                    "sub_county": sub_county,
                    "is_active": True,
                },
            )
            if branch_obj.parent_hospital_id != main_hospital.pk:
                branch_obj.parent_hospital = main_hospital
                branch_obj.save(update_fields=["parent_hospital"])
            branches[branch_name] = branch_obj

        users_to_seed = [
            ("admin",     "System Administrator",         "admin@medisupply.local",     "ROLE_ADMIN",          main_hospital, True),
            ("hospadmin", "RVCRH Hospital Administrator", "hospadmin@medisupply.local", "ROLE_HOSPITAL_ADMIN", main_hospital, True),
            ("warehouse", "RVCRH Warehouse Officer",      "warehouse@medisupply.local", "ROLE_WAREHOUSE",      main_hospital, False),
            ("subukia",   "Subukia Facility Officer",     "subukia@medisupply.local",   "ROLE_BRANCH_OFFICER", branches["Subukia Community Clinic"], False),
            ("bahati",    "Bahati Facility Officer",      "bahati@medisupply.local",    "ROLE_BRANCH_OFFICER", branches["Bahati Sub-County Hospital"], False),
            ("gilgil",    "Gilgil Facility Officer",      "gilgil@medisupply.local",    "ROLE_BRANCH_OFFICER", branches["Gilgil Health Centre"], False),
        ]

        seeded_users = {}
        for username, full_name, email, role_code, hospital, is_staff in users_to_seed:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "full_name": full_name,
                    "email": email,
                    "role": roles[role_code],
                    "hospital": hospital,
                    "is_staff": is_staff,
                    "is_active": True,
                },
            )
            if not created:
                user.full_name = full_name
                user.email = email
                user.role = roles[role_code]
                user.hospital = hospital
                user.is_staff = is_staff
                user.is_active = True
            user.set_password(password)
            user.save()
            seeded_users[username] = user

        # 1. Commodity Categories
        category_defs = [
            ("CAT-ANTIBIOTICS", "Antibiotics & Anti-infectives", "Oral and injectable antimicrobial medicines."),
            ("CAT-ANALGESICS", "Analgesics & Antipyretics", "Pain relief and fever management medicines."),
            ("CAT-IV-FLUIDS", "IV Fluids & Infusions", "Intravenous hydration and electrolyte solutions."),
            ("CAT-CONSUMABLES", "Surgical & Medical Consumables", "Gloves, syringes, dressings, and clinical supplies."),
        ]

        categories = {}
        for category_code, name, description in category_defs:
            cat_obj, _ = CommodityCategory.objects.get_or_create(
                category_code=category_code,
                defaults={"name": name, "description": description, "is_active": True},
            )
            categories[category_code] = cat_obj

        # 2. Commodities
        commodity_defs = [
            (
                "MED-AMX-500",
                "CAT-ANTIBIOTICS",
                "Amoxicillin 500mg Capsules",
                "Broad-spectrum beta-lactam antibiotic capsules.",
                "Tin of 100",
                20,
            ),
            (
                "MED-PCM-500",
                "CAT-ANALGESICS",
                "Paracetamol 500mg Tablets",
                "Analgesic and antipyretic tablets.",
                "Tin of 1000",
                25,
            ),
            (
                "MED-NSL-500ML",
                "CAT-IV-FLUIDS",
                "Sodium Chloride 0.9% IV (500ml)",
                "Isotonic normal saline intravenous infusion bottle.",
                "Bottle",
                30,
            ),
            (
                "SUP-GLV-MED",
                "CAT-CONSUMABLES",
                "Surgical Latex Gloves (Medium)",
                "Sterile examination and surgical latex gloves.",
                "Box of 100",
                20,
            ),
        ]

        commodities = {}
        for code, cat_code, name, description, uom, min_stock in commodity_defs:
            comm_obj, created = Commodity.objects.get_or_create(
                commodity_code=code,
                defaults={
                    "category": categories[cat_code],
                    "name": name,
                    "description": description,
                    "unit_of_measure": uom,
                    "minimum_stock_level": min_stock,
                    "status": Commodity.Status.ACTIVE,
                },
            )
            if not created:
                comm_obj.category = categories[cat_code]
                comm_obj.name = name
                comm_obj.description = description
                comm_obj.unit_of_measure = uom
                comm_obj.minimum_stock_level = min_stock
                comm_obj.status = Commodity.Status.ACTIVE
                comm_obj.save(
                    update_fields=["category", "name", "description", "unit_of_measure", "minimum_stock_level", "status"]
                )
            commodities[code] = comm_obj

        batches_created = 0
        if not skip_stock:
            warehouse_user = seeded_users["warehouse"]
            receipt_number = "RCP-SEED-0001"

            receipt, receipt_created = SupplierReceipt.objects.get_or_create(
                receipt_number=receipt_number,
                defaults={
                    "supplier_name": "KEMSA / Central Medical Supply Authority",
                    "receiving_hospital": main_hospital,
                    "received_by": warehouse_user,
                    "receipt_date": today - timedelta(days=7),
                    "delivery_note_ref": "DN-RVCRH-001",
                    "remarks": "Initial seeded stock for Rift Valley Central Referral Hospital.",
                },
            )

            # (commodity_code, batch_number, expiry_date, quantity, unit_cost, reorder_level)
            batch_defs = [
                ("MED-AMX-500", "AMX-FEFO-1", today + timedelta(days=150), 120, Decimal("850.00"), 25),
                ("MED-AMX-500", "AMX-FEFO-2", today + timedelta(days=420), 200, Decimal("850.00"), 25),
                ("MED-PCM-500", "PCM-FEFO-1", today + timedelta(days=210), 180, Decimal("620.00"), 30),
                ("MED-PCM-500", "PCM-FEFO-2", today + timedelta(days=480), 240, Decimal("620.00"), 30),
                ("MED-NSL-500ML", "NSL-FEFO-1", today + timedelta(days=120), 150, Decimal("140.00"), 35),
                ("MED-NSL-500ML", "NSL-FEFO-2", today + timedelta(days=365), 250, Decimal("140.00"), 35),
                ("SUP-GLV-MED", "GLV-FEFO-1", today + timedelta(days=270), 160, Decimal("550.00"), 25),
            ]

            for comm_code, batch_num, exp_date, qty, unit_cost, reorder_lvl in batch_defs:
                comm = commodities[comm_code]
                inv, _ = Inventory.objects.get_or_create(
                    hospital=main_hospital,
                    commodity=comm,
                    defaults={
                        "quantity_on_hand": 0,
                        "reserved_quantity": 0,
                        "reorder_level": reorder_lvl,
                    },
                )
                if inv.reorder_level != reorder_lvl:
                    inv.reorder_level = reorder_lvl
                    inv.save(update_fields=["reorder_level"])

                batch, batch_created = InventoryBatch.objects.get_or_create(
                    hospital=main_hospital,
                    commodity=comm,
                    batch_number=batch_num,
                    defaults={
                        "inventory": inv,
                        "manufacture_date": today - timedelta(days=60),
                        "expiry_date": exp_date,
                        "received_date": receipt.receipt_date,
                        "quantity_on_hand": qty,
                        "reserved_quantity": 0,
                        "batch_status": InventoryBatch.BatchStatus.AVAILABLE,
                    },
                )

                SupplierReceiptItem.objects.get_or_create(
                    receipt=receipt,
                    commodity=comm,
                    batch_number=batch_num,
                    defaults={
                        "batch": batch,
                        "expiry_date": exp_date,
                        "quantity_received": qty,
                        "unit_cost": unit_cost,
                    },
                )

                if batch_created:
                    batches_created += 1
                    inv.quantity_on_hand += qty
                    inv.save(update_fields=["quantity_on_hand", "last_updated_at"])

                    StockMovement.objects.create(
                        hospital=main_hospital,
                        commodity=comm,
                        batch=batch,
                        movement_type=StockMovement.MovementType.INBOUND_SUPPLIER,
                        quantity_change=qty,
                        balance_after=inv.quantity_on_hand,
                        reference_type="SUPPLIER_RECEIPT",
                        reference_code=receipt_number,
                        performed_by=warehouse_user,
                        remarks=f"Seeded batch {batch_num} (exp {exp_date}).",
                    )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(roles)} roles, 4 facilities, {len(users_to_seed)} users, "
                f"{len(commodities)} commodities, and {batches_created} new hub batches "
                f"(password: {password})."
            )
        )