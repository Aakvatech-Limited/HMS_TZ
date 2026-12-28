frappe.query_reports["Hospital Encounter Documentation"] = {
    filters: [
        {fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company"},
        {fieldname: "as_of", label: __("As of"), fieldtype: "Date", default: frappe.datetime.get_today()}
    ]
};
