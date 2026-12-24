# Copyright (c) 2026, Aakvatech and Contributors
# See license.txt
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.nhif.api import healthcare_utils


class TestTherapyPlanPractitioner(FrappeTestCase):
	def test_plan_is_ordered_by_the_encounter_practitioner(self):
		encounter = frappe._dict(name="_Test PE", practitioner="_Test Practitioner", patient="_Test Patient")
		therapy = frappe._dict(
			parent=encounter.name, no_of_sessions=2, sessions_cancelled=0, db_update=MagicMock()
		)
		plan = MagicMock()

		with (
			patch.object(frappe, "new_doc", return_value=plan),
			patch.object(frappe, "get_cached_value", return_value="Male"),
		):
			healthcare_utils.create_plan([encounter], [therapy])

		self.assertEqual(plan.practitioner, "_Test Practitioner")
		plan.save.assert_called_once()
