from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	fields = {
		"Lab Prescription": [
			{
				"fieldname": "hms_tz_is_limit_exceeded",
				"fieldtype": "Check",
				"label": "Is Limit Exceeded",
				"insert_after": "reference_journal_entry",
				"read_only": 1,
				"allow_on_submit": 1,
			}
		],
		"Radiology Procedure Prescription": [
			{
				"fieldname": "hms_tz_is_limit_exceeded",
				"fieldtype": "Check",
				"label": "Is Limit Exceeded",
				"insert_after": "reference_journal_entry",
				"read_only": 1,
				"allow_on_submit": 1,
			}
		],
		"Procedure Prescription": [
			{
				"fieldname": "hms_tz_is_limit_exceeded",
				"fieldtype": "Check",
				"label": "Is Limit Exceeded",
				"insert_after": "reference_journal_entry",
				"read_only": 1,
				"allow_on_submit": 1,
			}
		],
		"Drug Prescription": [
			{
				"fieldname": "hms_tz_is_limit_exceeded",
				"fieldtype": "Check",
				"label": "Is Limit Exceeded",
				"insert_after": "reference_journal_entry",
				"read_only": 1,
				"allow_on_submit": 1,
			}
		],
		"Therapy Plan Detail": [
			{
				"fieldname": "hms_tz_is_limit_exceeded",
				"fieldtype": "Check",
				"label": "Is Limit Exceeded",
				"insert_after": "reference_journal_entry",
				"read_only": 1,
				"allow_on_submit": 1,
			}
		],
	}

	create_custom_fields(fields, update=True)
