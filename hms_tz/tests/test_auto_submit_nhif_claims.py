# Copyright (c) 2026, Aakvatech and Contributors
# See license.txt
import json
from unittest.mock import patch

from frappe.tests.utils import FrappeTestCase

from hms_tz import hooks
from hms_tz.nhif.api import healthcare_utils

METHOD = "hms_tz.nhif.api.healthcare_utils.auto_submit_nhif_patient_claim"


class TestAutoSubmitNHIFClaims(FrappeTestCase):
	def test_runs_every_hour(self):
		events = hooks.scheduler_events
		self.assertIn(METHOD, events["hourly"])
		self.assertFalse([cron for cron, methods in events["cron"].items() if METHOD in methods])

	@patch.object(healthcare_utils.frappe, "enqueue")
	def test_one_job_per_company_at_a_time(self, enqueue):
		setting = json.dumps(
			{"company": "_Test Company", "submit_claim_year": 2026, "submit_claim_month": 12}
		)
		healthcare_utils.auto_submit_nhif_patient_claim(setting)
		kwargs = enqueue.call_args.kwargs
		self.assertEqual(kwargs["job_id"], "auto_submit_nhif_patient_claim::_Test Company")
		self.assertTrue(kwargs["deduplicate"])
