frappe.provide("frappe.dashboards.chart_sources");
frappe.dashboards.chart_sources["Hospital Audit Pharmacy and Stores Source"] = {method: "hms_tz.hms_tz.dashboard_chart_source.hospital_audit_pharmacy_and_stores_source.hospital_audit_pharmacy_and_stores_source.get", filters: [{fieldname:"company",label:__("Company"),fieldtype:"Link",options:"Company"}]};
