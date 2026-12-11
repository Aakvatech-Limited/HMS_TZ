import json
import frappe
from frappe.model.document import Document


class HospitalAuditSettings(Document):
    def validate(self):
        if min(self.draft_age_days or 0, self.approval_age_days or 0) < 1:
            frappe.throw("Age thresholds must be positive.")
        try:
            rules = json.loads(self.role_conflict_rules or "[]")
        except ValueError:
            frappe.throw("Role rules must be valid JSON.")
        if not isinstance(rules, list) or any(not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(role, str) or not frappe.db.exists("Role", role) for role in pair) or pair[0] == pair[1] for pair in rules):
            frappe.throw("Provide pairs of distinct existing roles.")
