frappe.provide("frappe.dashboards.chart_sources");
frappe.dashboards.chart_sources["Hospital Audit Clinical Compliance Source"] = {method: "hms_tz.hms_tz.dashboard_chart_source.hospital_audit_clinical_compliance_source.hospital_audit_clinical_compliance_source.get", filters: [{fieldname:"company",label:__("Company"),fieldtype:"Link",options:"Company"}]};
