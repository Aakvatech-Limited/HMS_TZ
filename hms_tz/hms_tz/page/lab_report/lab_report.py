import frappe
from frappe.query_builder import Order
from frappe.query_builder.functions import Count, Max, Sum
from frappe.utils import add_days, now_datetime


@frappe.whitelist()
def get_data():
	lab_test = frappe.qb.DocType("Lab Test")
	return (
		frappe.qb.from_(lab_test)
		.select(
			lab_test.patient,
			lab_test.practitioner,
			(Count(lab_test.patient) - Sum(lab_test.docstatus)).as_("remark"),
		)
		.where(lab_test.creation > add_days(now_datetime(), -1))
		.groupby(lab_test.patient, lab_test.practitioner)
		.orderby(Max(lab_test.modified), order=Order.desc)
		.run(as_dict=True)
	)
