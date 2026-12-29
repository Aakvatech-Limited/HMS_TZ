from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date

from hms_tz.nhif.api.claim_lock import ClaimLock, get_held_claim_locks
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
		frappe.db.after_rollback.run()
		frappe.db.after_commit.reset()

	def lock_from_another_request(self):
		self.other_request.acquire()
		get_held_claim_locks().clear()

	def test_save_fails_while_another_user_saves(self):
		frappe.set_user("Guest")
		self.lock_from_another_request()
		frappe.set_user("Administrator")
		self.assertRaisesRegex(frappe.DocumentLockedError, "by Guest", self.claim.save)

	def test_save_fails_while_another_tab_of_same_user_saves(self):
		self.lock_from_another_request()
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
		self.lock_from_another_request()
		ClaimLock(self.claim).release()
		self.assertTrue(self.other_request.value)

	def test_same_request_can_lock_a_claim_twice(self):
		self.other_request.acquire()
		nested = ClaimLock(self.claim)
		nested.acquire()
		nested.release()
		self.assertTrue(self.other_request.value)

	def test_new_claim_saves_without_a_lock(self):
		# The Desk form sends a new claim with no name, scheduled creation with __islocal only
		for doctype in ("NHIF Patient Claim", "Jubilee Patient Claim"):
			claim = frappe.new_doc(doctype)
			with patch.object(type(claim), "insert") as insert:
				claim.save()
			insert.assert_called_once()
			self.assertFalse(get_held_claim_locks())

	def test_submit_needs_claim_items(self):
		self.assertRaisesRegex(
			frappe.ValidationError,
			"has no items",
			self.claim.validate_has_claim_items,
			"nhif_patient_claim_item",
		)
