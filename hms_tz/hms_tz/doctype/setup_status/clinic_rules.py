import frappe
from frappe import _

CLINIC_RULES_STEP = {
	"key": "clinic_rules",
	"label": "Clinic rules",
	"method": "hms_tz.hms_tz.doctype.setup_status.clinic_rules.set_clinic_rules",
}

# Clinic value of each rule, set on the existing field that holds it. No new settings.
HEALTHCARE_SETTINGS_RULES = {
	"link_customer_to_patient": 1,
	"show_payment_popup": 1,
	"create_sample_collection_for_lab_test": 0,
	"lab_test_approval_required": 0,
	"process_service_request_only_if_paid": 1,
	"enable_free_follow_ups": 1,
	"valid_days": 7,
}
HMS_TZ_SETTING_RULES = {
	"auto_create_sales_order_from_encounter": 1,
	"enable_auto_create_of_nhif_claims": 1,
	"enable_auto_create_of_jubilee_claims": 1,
	"enable_auto_submit_of_claims": 0,
	"cancel_appointment_after": 2,
	"cancel_delivery_note_after": 2,
	"allow_cash_inpatient_deposit": 0,
}
# Needs the pharmacy rooms below, because the setting makes them mandatory.
PHARMACY_RULES = {"auto_set_pharmacy_on_patient_encounter": 1}
PHARMACY_FIELDS = (
	"opd_cash_pharmacy",
	"opd_insurance_pharmacy",
	"ipd_cash_pharmacy",
	"ipd_insurance_pharmacy",
)


def set_clinic_rules(setting, progress):
	"""Setup runner step: set the clinic value of each rule on a field that is still at its default."""
	return ClinicRules(setting, progress).apply()


class ClinicRules:
	"""Sets clinic values on existing settings and reports the rules that have no field to set.

	A field the manager already changed is kept, so running the step again never undoes their choice.
	"""

	def __init__(self, setting, progress):
		self.setting = frappe.get_doc("HMS TZ Setting", setting)
		self.healthcare_settings = frappe.get_doc("Healthcare Settings")
		self.progress = progress
		self.kept = []
		self.unmapped = [
			_("Vital signs skipped: tick Bypass Vitals on each doctor that needs it."),
			_("Minimum length of doctor notes: no level setting exists, only a number of letters."),
		]

	def apply(self):
		self.progress.set_total(
			len(HEALTHCARE_SETTINGS_RULES) + len(HMS_TZ_SETTING_RULES) + len(PHARMACY_FIELDS)
		)
		self.set_values(self.healthcare_settings, HEALTHCARE_SETTINGS_RULES)
		self.set_values(self.setting, {**HMS_TZ_SETTING_RULES, **self.get_pharmacy_values()})
		return _("{0} rules set, {1} kept as the manager set them, {2} to set by hand").format(
			self.progress.added, len(self.kept), len(self.unmapped)
		)

	def get_pharmacy_values(self):
		pharmacies = frappe.get_all(
			"Healthcare Service Unit",
			filters={
				"company": self.setting.company,
				"service_unit_type": "Pharmacy",
				"is_group": 0,
				"disabled": 0,
			},
			pluck="name",
		)
		if len(pharmacies) != 1:
			self.unmapped.append(
				_("Default pharmacies: {0} has {1} pharmacy rooms, so choose them in the settings.").format(
					self.setting.company, len(pharmacies)
				)
			)
			return {}
		return {**PHARMACY_RULES, **dict.fromkeys(PHARMACY_FIELDS, pharmacies[0])}

	def set_values(self, document, values):
		changed = False
		for fieldname, value in values.items():
			if not self.is_unchanged(document, fieldname):
				self.kept.append(fieldname)
			elif str(document.get(fieldname) or 0) != str(value):
				document.set(fieldname, value)
				changed = True
				self.progress.advance(added=1)
				continue
			self.progress.advance()
		if changed:
			document.save(ignore_permissions=True)

	def is_unchanged(self, document, fieldname):
		default = document.meta.get_field(fieldname).default
		return str(document.get(fieldname) or 0) == str(default or 0)
