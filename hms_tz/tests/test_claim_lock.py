import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date

from hms_tz.nhif.api.claim_lock import ClaimLock
from hms_tz.tests.test_nhif_claim_signed_amount import insert_claim


class TestClaimLock(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		insert_claim("_Test Claim Lock")

	def setUp(self):
		self.claim = frappe.get_doc("NHIF Patient Claim", "_Test Claim Lock")
		self.other_request = ClaimLock(self.claim)

	def tearDown(self):
		frappe.set_user("Administrator")
		self.other_request.release()

	def test_save_fails_while_another_user_saves(self):
		frappe.set_user("Guest")
		self.other_request.acquire()
		frappe.set_user("Administrator")
		self.assertRaisesRegex(frappe.DocumentLockedError, "by Guest", self.claim.save)

	def test_save_fails_while_another_tab_of_same_user_saves(self):
		self.other_request.acquire()
		self.assertRaisesRegex(frappe.DocumentLockedError, "another browser tab", self.claim.save)

	def test_submit_fails_from_a_stale_tab(self):
		self.claim.modified = add_to_date(self.claim.modified, seconds=-5)
		self.assertRaises(frappe.TimestampMismatchError, self.claim.submit)
		self.assertFalse(self.other_request.value)

	def test_lock_is_kept_until_the_transaction_ends(self):
		self.other_request.acquire()
		self.other_request.release_after_transaction()
		self.assertTrue(self.other_request.value)
		frappe.db.after_rollback.run()
		self.assertFalse(self.other_request.value)

	def test_release_keeps_a_lock_owned_by_another_request(self):
		self.other_request.acquire()
		ClaimLock(self.claim).release()
		self.assertTrue(self.other_request.value)

	def test_submit_needs_claim_items(self):
		self.assertRaisesRegex(
			frappe.ValidationError,
			"has no items",
			self.claim.validate_has_claim_items,
			"nhif_patient_claim_item",
		)
