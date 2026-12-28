"""Native v15 chart/card adapters. No shared cache: results depend on caller permissions."""
import frappe
from frappe.utils import nowdate

from hms_tz.hospital_audit import authorize, execute_report, periods

METRICS = {
    "adoption": [
        "Activity Log",
        "Users with recorded login",
        "Hospital User Productivity"
    ],
    "modules": [
        "Patient Encounter",
        "Documents created",
        "Hospital Module Utilization"
    ],
    "encounters": [
        "Patient Encounter",
        "Diagnosis present",
        "Hospital Encounter Documentation"
    ],
    "billing": [
        "Healthcare Service Order",
        "Positive net invoice quantity linked",
        "Hospital Billing Exceptions"
    ],
    "dispensing": [
        "Drug Prescription",
        "Recorded out of stock",
        "Hospital Dispensing Activity"
    ],
    "controls": [
        "Sales Invoice",
        "Administrator created",
        "Hospital Internal Controls"
    ]
}


def metric_rows(kind, filters=None):
    authorize()
    filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
    source, metric, _ = METRICS[kind]
    _, rows = execute_report(kind, filters)
    return {r["period"]: r["value"] for r in rows if r["source"] == source and r["metric"] == metric}


def chart_data(kind, filters=None):
    filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
    _, _, months = periods(filters.get("as_of") or nowdate())
    labels = [m.strftime("%Y-%m") for m in months]
    values = metric_rows(kind, filters)
    return {"labels": labels, "datasets": [{"name": METRICS[kind][1], "values": [values.get(m) for m in labels]}]}


def card_data(kind, filters=None):
    value = metric_rows(kind, filters).get("Last 90 days")
    if value is None:
        return "Unavailable"
    return {"value": value, "fieldtype": "Int", "route": ["query-report", METRICS[kind][2]]}


@frappe.whitelist()
def card_adoption(filters=None):
    return card_data("adoption", filters)

@frappe.whitelist()
def card_modules(filters=None):
    return card_data("modules", filters)

@frappe.whitelist()
def card_encounters(filters=None):
    return card_data("encounters", filters)

@frappe.whitelist()
def card_billing(filters=None):
    return card_data("billing", filters)

@frappe.whitelist()
def card_dispensing(filters=None):
    return card_data("dispensing", filters)

@frappe.whitelist()
def card_controls(filters=None):
    return card_data("controls", filters)
