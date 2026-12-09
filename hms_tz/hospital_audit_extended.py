"""Additional audit indicators. Missing permissions or evidence are not zero activity."""
from collections import Counter, defaultdict
from datetime import timedelta

import frappe
from frappe.utils import getdate, flt

from hms_tz.hospital_audit import MODULES, records


def buckets(day, recent, months):
    day = getdate(day)
    labels = []
    month = day.strftime("%Y-%m")
    if month in {m.strftime("%Y-%m") for m in months}:
        labels.append(month)
    if day >= recent:
        labels.append("Last 90 days")
    return labels


def series(counts, domain, source, metrics, months, emit, note):
    for metric in metrics:
        for period in [*(m.strftime("%Y-%m") for m in months), "Last 90 days"]:
            emit(domain, source, metric, period, counts[metric, period], note)


def user_activity(company, end, recent, months, emit):
    if company:
        emit("Users", "Activity Log", "Site-wide login data unavailable with company filter", "", None)
        return
    users = records("User", None, ["name", "enabled", "user_type", "last_login"], extra={"enabled": 1, "user_type": "System User"})
    logs = records("Activity Log", None, ["user", "creation"], months[0], end, {"operation": "Login", "status": "Success"})
    if users is None:
        emit("Users", "User", "Unavailable", "", None)
        return
    users = [u for u in users if u.name not in ("Administrator", "Guest")]
    latest = {}
    weekly = Counter()
    active = defaultdict(set)
    if logs is not None:
        for log in logs:
            day = getdate(log.creation)
            latest[log.user] = max(latest.get(log.user, day), day)
            weekly[log.user, str(day - timedelta(days=day.weekday()))] += 1
            for period in buckets(day, recent, months):
                active[period].add(log.user)
    for user in users:
        # Last login is current metadata, not a historical snapshot.
        last = getdate(user.last_login) if user.last_login else latest.get(user.name)
        emit("Users", "User", "Last recorded login", str(last or "Unknown"), None, user.name)
        for days in (30, 90):
            if last and last <= end and last < end - timedelta(days=days - 1):
                emit("Users", "User", f"No recorded login in {days} days", str(end), 1, user.name)
        if logs is not None:
            for (name, week), count in weekly.items():
                if name == user.name:
                    emit("Users", "Activity Log", "Successful logins", week, count, name)
    emit("Users", "User", "Currently enabled system users", str(end), len(users), "Includes possible integration users; current roster")
    for period in [*(m.strftime("%Y-%m") for m in months), "Last 90 days"]:
        emit("Users", "Activity Log", "Users with recorded login", period, len(active[period] & {u.name for u in users}) if logs is not None else None, "Observed logs only; retention not certified")


def order_results(company, start, end, recent, months, emit):
    orders = records("Healthcare Service Order", company, ["name", "creation", "order_reference_doctype", "order_reference_name", "status"], start, end, {"docstatus": ["!=", 2]})
    if orders is None:
        emit("Clinical", "Healthcare Service Order", "Unavailable", "", None)
        return
    targets = {"Lab Test": "Lab", "Radiology Examination": "Radiology"}
    counts = {domain: Counter() for domain in targets.values()}
    for order in orders:
        dt = order.order_reference_doctype
        if dt not in targets or order.status in ("Revoked", "Replaced", "Error"):
            continue
        domain = targets[dt]
        labels = ["Eligible orders"]
        if order.order_reference_name and frappe.has_permission(dt, "read"):
            rows = records(dt, company, ["name", "docstatus"], extra={"name": order.order_reference_name, "docstatus": ["!=", 2]})
            row = next(rows, None) if rows is not None else None
            if row:
                labels.append("Linked service record")
                if row.docstatus == 1:
                    labels.append("Linked submitted service record")
            else:
                labels.append("Link unavailable or not visible")
        else:
            labels.append("Link unavailable or not visible")
        for period in buckets(order.creation, recent, months):
            for label in labels:
                counts[domain][label, period] += 1
    for domain, count in counts.items():
        series(count, domain, "Healthcare Service Order", ("Eligible orders", "Linked service record", "Linked submitted service record", "Link unavailable or not visible"), months, emit, "Explicit order reference only; submission does not prove result content")


def billing_links(company, start, end, recent, months, emit):
    # Invoice references are written by HMS sales_invoice.py; use submitted invoices,
    # not the mutable invoiced flag as proof.
    invoices = records("Sales Invoice", company, ["name", "is_return"], extra={"docstatus": 1, "creation": ["<=", str(end) + " 23:59:59.999999"]})
    orders = records("Healthcare Service Order", company, ["name", "creation", "order_reference_doctype", "order_reference_name", "status"], start, end, {"docstatus": ["!=", 2]})
    if invoices is None or orders is None or not all(frappe.get_meta("Sales Invoice Item").has_field(f) for f in ("reference_dt", "reference_dn")):
        emit("Billing", "Sales Invoice Item", "Reference reconciliation unavailable", "", None)
        return
    linked = Counter()
    for row in invoices:
        doc = frappe.get_doc("Sales Invoice", row.name)
        doc.check_permission("read")
        for item in doc.items:
            if item.reference_dt and item.reference_dn:
                linked[item.reference_dt, item.reference_dn] += flt(item.qty)
    counts = Counter()
    for order in orders:
        if order.status in ("Revoked", "Replaced", "Error"):
            continue
        key = (order.order_reference_doctype, order.order_reference_name)
        label = "Positive net invoice quantity linked" if linked[key] > 0 else "No positive invoice quantity on exact reference"
        if not all(key):
            label = "Missing order reference"
        for period in buckets(order.creation, recent, months):
            counts[label, period] += 1
    series(counts, "Billing", "Healthcare Service Order", ("Positive net invoice quantity linked", "No positive invoice quantity on exact reference", "Missing order reference"), months, emit, "Exact reference only; packages, alternate references and insurance may be missing; not confirmed leakage")


def dispensing(company, start, end, recent, months, emit):
    encounters = records("Patient Encounter", company, ["name", "creation"], start, end, {"docstatus": ["!=", 2]})
    if encounters is None:
        emit("Pharmacy", "Drug Prescription", "Unavailable", "", None)
        return
    meta = frappe.get_meta("Drug Prescription")
    if not all(meta.has_field(f) for f in ("delivered_quantity", "hms_tz_is_out_of_stock")):
        emit("Pharmacy", "Drug Prescription", "Dispensing fields unavailable", "", None)
        return
    counts = Counter()
    for encounter in encounters:
        doc = frappe.get_doc("Patient Encounter", encounter.name)
        doc.check_permission("read")
        for item in doc.drug_prescription:
            if item.hms_tz_is_out_of_stock:
                label = "Recorded out of stock"
            elif flt(item.delivered_quantity) > 0:
                label = "Positive delivered quantity"
            else:
                label = "No positive delivered quantity"
            for period in buckets(encounter.creation, recent, months):
                counts[label, period] += 1
    series(counts, "Pharmacy", "Drug Prescription", ("Recorded out of stock", "Positive delivered quantity", "No positive delivered quantity"), months, emit, "Current prescription flags; original quantity can be overwritten by delivery, so full/partial cannot be inferred")


def procurement(company, emit):
    requests = records("Material Request", company, ["name", "status", "creation"], extra={"docstatus": ["!=", 2]})
    orders = records("Purchase Order", company, ["name"], extra={"docstatus": 1})
    if requests is None or orders is None:
        emit("Purchase", "Material Request", "Unavailable", "", None)
        return
    linked = set()
    for row in orders:
        doc = frappe.get_doc("Purchase Order", row.name)
        doc.check_permission("read")
        linked.update(item.material_request for item in doc.items if item.material_request)
    for row in requests:
        emit("Purchase", "Material Request", "Submitted PO link present" if row.name in linked else "No submitted PO link", str(getdate(row.creation)), 1, row.name)
    expired_batches(company, emit)
    if company:
        emit("Stores", "Item", "Site-wide reorder configuration excluded by company filter", "", None)
        return
    items = records("Item", None, ["name"], extra={"disabled": 0, "is_stock_item": 1})
    if items is not None:
        for row in items:
            doc = frappe.get_doc("Item", row.name)
            doc.check_permission("read")
            emit("Stores", "Item", "Reorder rule present" if doc.get("reorder_levels") else "No reorder rule", "", 1, row.name)


def role_conflicts(company, emit):
    if company:
        emit("Controls", "Role", "Site-wide role analysis excluded by company filter", "", None)
        return
    import json
    if not frappe.has_permission("Hospital Audit Settings", "read"):
        emit("Controls", "Role", "Policy unavailable", "", None)
        return
    rules = json.loads(frappe.db.get_single_value("Hospital Audit Settings", "role_conflict_rules") or "[]")
    if not rules:
        emit("Controls", "Role", "No approved segregation-of-duties rule configured", "", None)
        return
    users = records("User", None, ["name"], extra={"enabled": 1, "user_type": "System User"})
    if users is None:
        emit("Controls", "User", "Unavailable", "", None)
        return
    for user in users:
        doc = frappe.get_doc("User", user.name)
        doc.check_permission("read")
        roles = {r.role for r in doc.roles}
        for left, right in rules:
            if left in roles and right in roles:
                emit("Controls", "Role", "Configured role conflict", "", 1, f"{user.name}: {left} / {right}")


def master_usage(company, emit):
    if company:
        emit("Masters", "Item / Practitioner / Service Unit", "Site-wide master analysis excluded by company filter", "", None)
        return
    mapping = {
        "Healthcare Practitioner": [("Patient Encounter", "practitioner"), ("Patient Appointment", "practitioner")],
        "Healthcare Service Unit": [("Radiology Examination", "service_unit")],
        "Item": [("Healthcare Service Order", "billing_item")],
    }
    for master, references in mapping.items():
        masters = records(master, None, ["name"])
        if masters is None:
            emit("Masters", master, "Unavailable", "", None)
            continue
        used = set()
        complete = True
        for dt, field in references:
            rows = records(dt, None, [field], extra={"docstatus": ["!=", 2]})
            if rows is None:
                complete = False
                break
            used.update(row.get(field) for row in rows if row.get(field))
        if not complete:
            emit("Masters", master, "Reference coverage unavailable", "", None)
            continue
        for row in masters:
            if row.name not in used:
                emit("Masters", master, "No reference in selected sources", "", 1, row.name)


def expired_batches(company, emit):
    from erpnext.stock.doctype.batch.batch import get_batch_qty
    from frappe.utils import nowdate

    if not frappe.has_permission("Batch", "select") or not frappe.has_permission("Stock Ledger Entry", "read"):
        emit("Stores", "Batch", "Expired batch balance unavailable", "", None)
        return
    warehouses = records("Warehouse", company, ["name"], extra={"is_group": 0})
    batches = records("Batch", None, ["name", "item", "expiry_date", "stock_uom"], extra={"expiry_date": ["<", nowdate()]})
    if warehouses is None or batches is None:
        emit("Stores", "Batch", "Expired batch balance unavailable", "", None)
        return
    allowed = {row.name for row in warehouses}
    for batch in batches:
        if not frappe.has_permission("Item", "read", doc=batch.item):
            continue
        for row in get_batch_qty(batch_no=batch.name, item_code=batch.item, for_stock_levels=True, ignore_reserved_stock=True) or []:
            if row.warehouse in allowed and flt(row.qty) > 0:
                emit("Stores", "Batch", "Expired stock quantity", str(batch.expiry_date), flt(row.qty), f"{batch.name} / {row.warehouse} / {batch.stock_uom}")
