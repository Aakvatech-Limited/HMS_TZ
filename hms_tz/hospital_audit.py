"""Read-only hospital audit indicators; permission-scoped, not a clinical compliance verdict."""
from collections import Counter
from datetime import timedelta

import frappe
from frappe.utils import add_months, getdate, nowdate

MODULES = {
    "Registration": ("Patient",),
    "Appointments": ("Patient Appointment",),
    "OPD": ("Patient Encounter", "Triage"),
    "IPD": ("Inpatient Record", "Inpatient Consultancy"),
    "Lab": ("Lab Test",),
    "Radiology": ("Radiology Examination",),
    "Pharmacy": ("Dispensed Medication",),
    "Procedures": ("Clinical Procedure", "OT Schedule"),
    "Billing / Insurance": ("Sales Invoice", "NHIF Patient Claim", "NHIF Monthly Claim", "Healthcare Insurance Claim"),
    "Stores": ("Stock Entry", "Material Request", "Consumable Record"),
    "Purchase": ("Purchase Order", "Purchase Receipt", "Purchase Invoice"),
    "Accounts": ("Journal Entry", "Payment Entry"),
    "HR / Payroll": ("Attendance", "Leave Application", "Salary Slip", "Payroll Entry"),
    "Fleet": ("Vehicle Log",),
    "Quality": ("Quality Inspection", "Quality Review", "Quality Action"),
}


def authorize():
    if "System Manager" not in frappe.get_roles():
        frappe.throw("Hospital audit requires System Manager.", frappe.PermissionError)


def periods(as_of=None):
    end = getdate(as_of or nowdate())
    if end > getdate(nowdate()):
        frappe.throw("As-of date cannot be in the future.")
    first = getdate(add_months(end.replace(day=1), -11))
    return end, end - timedelta(days=89), [getdate(add_months(first, i)) for i in range(12)]


def available(doctype, company):
    if not frappe.db.exists("DocType", doctype) or not frappe.has_permission(doctype, "read"):
        return False
    meta = frappe.get_meta(doctype)
    field = meta.get_field("company")
    return not meta.istable and (not company or (field and field.fieldtype == "Link" and field.options == "Company"))


def records(doctype, company, fields, start=None, end=None, extra=None):
    if not available(doctype, company):
        return None
    meta = frappe.get_meta(doctype)
    if any(f not in ("name", "creation", "owner", "docstatus", "modified") and not meta.has_field(f) for f in fields):
        return None
    filters = dict(extra or {})
    if company:
        filters["company"] = company
    if start and end:
        filters["creation"] = ["between", [str(start) + " 00:00:00", str(end) + " 23:59:59.999999"]]
    def scan():
        offset = 0
        while True:
            page = frappe.get_list(doctype, fields=fields, filters=filters, order_by="name asc", start=offset, page_length=500)
            yield from page
            if len(page) < 500:
                break
            offset += len(page)
    return scan()


def execute_report(kind, filters=None):
    authorize()
    filters = frappe._dict(filters or {})
    company = filters.get("company")
    if company:
        doc = frappe.get_doc("Company", company)
        doc.check_permission("read")
    end, recent, months = periods(filters.get("as_of"))
    start = months[0]
    columns = [
        {"fieldname": "domain", "label": "Domain", "fieldtype": "Data", "width": 150},
        {"fieldname": "source", "label": "Source", "fieldtype": "Data", "width": 200},
        {"fieldname": "metric", "label": "Indicator", "fieldtype": "Data", "width": 240},
        {"fieldname": "period", "label": "Period", "fieldtype": "Data", "width": 115},
        {"fieldname": "value", "label": "Count", "fieldtype": "Int", "width": 100},
        {"fieldname": "coverage", "label": "Interpretation / coverage", "fieldtype": "Data", "width": 380},
    ]
    result = []

    def emit(domain, source, metric, period, value, coverage="Visible records only"):
        result.append(dict(domain=domain, source=source, metric=metric, period=period, value=value, coverage=coverage))

    def unavailable(domain, source):
        emit(domain, source, "Unavailable", "", None, "Missing source/field, read permission or company mapping")

    def count_series(domain, source, fields, classify, extra=None, note="Visible records only"):
        rows = records(source, company, ["name", "creation", *fields], start, end, extra)
        if rows is None:
            unavailable(domain, source)
            return
        counts = Counter()
        labels = set()
        for row in rows:
            day = getdate(row.creation)
            for label in classify(row):
                labels.add(label)
                counts[label, day.strftime("%Y-%m")] += 1
                if day >= recent:
                    counts[label, "Last 90 days"] += 1
        for label in sorted(labels):
            for period in [*(m.strftime("%Y-%m") for m in months), "Last 90 days"]:
                emit(domain, source, label, period, counts[label, period], note)
        if not labels:
            emit(domain, source, "No matching visible records", "Last 90 days", 0, note)

    if kind in ("modules", "adoption", "controls"):
        for domain, sources in MODULES.items():
            for source in sources:
                if kind == "modules":
                    count_series(domain, source, [], lambda row: ["Documents created"])
                    rows = records(source, company, ["creation"], start, end)
                    if rows is not None:
                        latest = max((r.creation for r in rows), default=None)
                        emit(domain, source, "Latest creation in selected history", str(latest or "None"), None)
                elif kind == "adoption":
                    count_series(domain, source, ["owner"], lambda row: [row.owner], note="Document creator; not a login or approval count")
                elif available(source, company):
                    count_series(domain, source, ["owner"], lambda row: ["Administrator created"] if row.owner == "Administrator" else [])
                    if frappe.get_meta(source).is_submittable:
                        rows = records(source, company, ["name", "creation", "docstatus"], extra={"docstatus": 0, "creation": ["<", str(end - timedelta(days=7)) + " 00:00:00"]})
                        for row in rows:
                            emit(domain, source, "Current draft older than 7 days", str(getdate(row.creation)), 1, row.name)
        if kind == "adoption":
            emit("Users", "User", "Login and inactivity analysis not implemented", "", None, "Transaction ownership is not login history")
        if kind == "controls":
            emit("Controls", "Role / Workflow", "Segregation of duties not implemented", "", None, "Requires approved conflict rules")
    elif kind == "encounters":
        source = "Patient Encounter"
        rows = records(source, company, ["name", "creation"], start, end, {"docstatus": ["!=", 2]})
        if rows is None:
            unavailable("Clinical", source)
        else:
            counts = Counter()
            fields = {"Diagnosis present": "diagnosis", "Triage linked": "triage", "Prescription present": "drug_prescription", "Lab order recorded": "lab_test_prescription", "Radiology order recorded": "radiology_procedure_prescription"}
            for row in rows:
                doc = frappe.get_doc(source, row.name)
                doc.check_permission("read")
                buckets = [getdate(row.creation).strftime("%Y-%m")]
                if getdate(row.creation) >= recent:
                    buckets.append("Last 90 days")
                for bucket in buckets:
                    counts["Encounters", bucket] += 1
                    for label, field in fields.items():
                        counts[label, bucket] += bool(doc.get(field))
            for bucket in [*(m.strftime("%Y-%m") for m in months), "Last 90 days"]:
                total = counts["Encounters", bucket]
                emit("Clinical", source, "Encounters", bucket, total)
                for label in fields:
                    count = counts[label, bucket]
                    note = f"{count / total:.1%} of encounters; presence only, not clinical eligibility" if total else "No denominator"
                    emit("Clinical", source, label, bucket, count, note)
    elif kind == "results":
        count_series("Lab", "Lab Test", ["status"], lambda r: [r.status or "Unknown"], {"docstatus": ["!=", 2]}, "Record status; not order-result reconciliation")
        count_series("Radiology", "Radiology Examination", ["docstatus"], lambda r: ["Submitted" if r.docstatus == 1 else "Draft"], {"docstatus": ["!=", 2]}, "Document status; not proof of results")
    elif kind == "referrals":
        count_series("Clinical", "Patient Referral", ["status"], lambda r: [r.status or "Unknown"], {"docstatus": ["!=", 2]})
        count_series("Clinical", "Healthcare Referral", ["referral_status"], lambda r: [r.referral_status or "Unknown"], {"docstatus": ["!=", 2]}, "Referral transmission status, not external completion")
    elif kind == "billing":
        count_series("Billing", "Healthcare Service Order", ["invoiced", "status"], lambda r: [("Invoiced flag" if r.invoiced else "Not invoiced flag") + " / " + (r.status or "Unknown")], {"docstatus": ["!=", 2]}, "Order flag only; not confirmed revenue leakage")
        count_series("Billing", "Sales Invoice", ["docstatus"], lambda r: [{0: "Draft", 1: "Submitted", 2: "Cancelled"}.get(r.docstatus, "Unknown")])
    elif kind == "claims":
        count_series("Insurance", "NHIF Patient Claim", ["submission_id", "date_submitted", "docstatus"], lambda r: ["Cancelled" if r.docstatus == 2 else "Submission evidence present" if r.submission_id or r.date_submitted else "No submission evidence"], note="Not payer acceptance or payment status")
        count_series("Insurance", "NHIF Monthly Claim", ["docstatus"], lambda r: [{0: "Draft", 1: "Submitted", 2: "Cancelled"}.get(r.docstatus, "Unknown")])
    elif kind == "dispensing":
        count_series("Pharmacy", "Dispensed Medication", [], lambda r: ["Dispensing records"], note="Not quantity or prescription reconciliation")
    elif kind == "consumption":
        count_series("Stores", "Consumable Record", ["status"], lambda r: [r.status or "Unknown"], note="Document counts, not stock quantities")
        count_series("Stores", "Stock Entry", ["purpose"], lambda r: [r.purpose or "Unknown"], {"docstatus": 1})
    elif kind == "procurement":
        count_series("Purchase", "Material Request", ["status"], lambda r: [r.status or "Unknown"])
        count_series("Purchase", "Purchase Order", ["status"], lambda r: [r.status or "Unknown"])
        emit("Stores", "Batch", "Expiry and reorder reconciliation not implemented", "", None, "Requires batch balance and procurement link validation")
    elif kind == "masters":
        emit("Masters", "Item / Practitioner / Service Unit", "Unused master analysis not implemented", "", None, "Requires verified reference inventory")
    return columns, result
