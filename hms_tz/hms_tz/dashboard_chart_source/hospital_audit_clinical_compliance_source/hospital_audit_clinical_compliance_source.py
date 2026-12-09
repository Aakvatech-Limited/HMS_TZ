import frappe
from hms_tz.hospital_audit_analytics import chart_data


@frappe.whitelist()
def get(chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None, timespan=None, timegrain=None, heatmap_year=None):
    return chart_data("encounters", filters)
