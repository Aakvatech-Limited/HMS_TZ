// Copyright (c) 2026, Aakvatech and contributors
// For license information, please see license.txt

frappe.query_reports["Claim Auto Submission Status"] = {
  filters: [
    {
      fieldname: "reference_doctype",
      label: __("Reference DocType"),
      fieldtype: "Select",
      options: ["NHIF Patient Claim", "Jubilee Patient Claim"],
      default: "NHIF Patient Claim",
      reqd: 1,
    },
    {
      fieldname: "company",
      label: __("Company"),
      fieldtype: "Link",
      options: "Company",
      default: frappe.defaults.get_user_default("Company"),
      reqd: 1,
    },
    {
      fieldname: "claim_year",
      label: __("Claim Year"),
      fieldtype: "Int",
      default: moment().year(),
    },
    {
      fieldname: "claim_month",
      label: __("Claim Month"),
      fieldtype: "Int",
      default: moment().month() + 1,
    },
    {
      fieldname: "status",
      label: __("Status"),
      fieldtype: "Select",
      options: ["All", "Failed", "Successful"],
      default: "All",
    },
    {
      fieldname: "reviewed_by",
      label: __("Reviewed By"),
      fieldtype: "Link",
      options: "User",
    },
  ],

  formatter(value, row, column, data, default_formatter) {
    value = default_formatter(value, row, column, data);
    if (column.fieldname === "status" && data) {
      const color = data.status === "Successful" ? "green" : "red";
      value = `<span class="indicator-pill ${color}">${value}</span>`;
    }
    return value;
  },
};
