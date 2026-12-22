import frappe
from frappe.utils import create_batch

from hms_tz.nhif.api.medical_record import set_practitioner


def execute():
	frappe.db.commit()

	frappe.reload_doctype("Patient Medical Record", force=True)
	update_practitioner_to_old_records()


def update_practitioner_to_old_records():
	medical_records = frappe.db.get_all(
		"Patient Medical Record",
		filters={"practitioner": ""},
		order_by="creation desc",
		limit=1000,
	)

	for records in create_batch(medical_records, 100):
		for record in records:
			doc = frappe.get_cached_doc("Patient Medical Record", record.name)
			set_practitioner(doc)
			doc.db_update()
			doc.db_update_all()
		frappe.db.commit()
