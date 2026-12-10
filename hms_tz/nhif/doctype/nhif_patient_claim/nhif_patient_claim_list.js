// Copyright (c) 2026, Aakvatech and contributors
// For license information, please see license.txt

frappe.listview_settings["NHIF Patient Claim"] = {
  onload(listview) {
    listview.page.add_inner_button(__("Auto Submission Report"), () => {
      frappe.set_route("query-report", "Claim Auto Submission Status", {
        reference_doctype: "NHIF Patient Claim",
      });
    });
  },
};
