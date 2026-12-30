from hms_tz.hms_tz.setup_screens.company_records import CompanyRecords


class MedicalDepartment(CompanyRecords):
	"""Setup screen of the Medical Departments, which all companies share.

	A department is named by its department name, so the name is fixed once it exists.
	"""

	doctype = "Medical Department"
	company_field = None
	label = "medical department"
	plural_label = "medical departments"
	extra_fields = {
		"department": {"set_only_once": 1},
		"icon": {},
		"is_main": {},
		"main_department": {"link_filters": [["Medical Department", "is_main", "=", 1]]},
	}
	match_field = "department"
