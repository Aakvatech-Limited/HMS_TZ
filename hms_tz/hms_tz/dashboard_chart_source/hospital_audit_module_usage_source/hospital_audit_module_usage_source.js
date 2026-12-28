frappe.provide("frappe.dashboards.chart_sources");
frappe.dashboards.chart_sources["Hospital Audit Module Usage Source"] = {method: "hms_tz.hms_tz.dashboard_chart_source.hospital_audit_module_usage_source.hospital_audit_module_usage_source.get", filters: [{fieldname:"company",label:__("Company"),fieldtype:"Link",options:"Company"}]};
