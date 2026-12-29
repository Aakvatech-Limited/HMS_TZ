import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime

# Longer than the 300 s NHIF/Jubilee submit timeout, so a live submit never loses its lock
LOCK_SECONDS = 600


class ClaimLock:
	"""Allow one save or submit of a claim at a time, across users, tabs and workers.

	The lock lives in Redis, not in a database row lock, because the submit path
	commits midway (response logs, token refresh) and a commit would drop a row lock.
	"""

	def __init__(self, doc):
		self.doc = doc
		self.key = frappe.cache.make_key(f"hms_tz:claim_lock:{doc.doctype}:{doc.name}")
		self.token = frappe.generate_hash(length=12)
		self.is_owner = False

	def acquire(self):
		"""Take the lock, or join it when this request already holds it (a save inside a save)."""
		held = get_held_claim_locks()
		if self.key in held:
			self.token = held[self.key]
		else:
			self.take()
			self.is_owner = True
			held[self.key] = self.token
		self.check_if_latest()

	def take(self):
		value = f"{frappe.session.user}|{self.token}"
		# The key is site-scoped by make_key; set_value has no atomic NX, so raw Redis is used here
		# nosemgrep
		if not frappe.cache.set(self.key, value, ex=LOCK_SECONDS, nx=True):
			self.throw_locked()

	def throw_locked(self):
		holder = self.value.split("|")[0]
		if holder == frappe.session.user:
			where = _("in another browser tab")
		else:
			where = _("by {0}").format(frappe.utils.get_fullname(holder) if holder else _("another user"))
		frappe.throw(
			_(
				"{0} {1} is being saved or submitted {2} right now. Wait a moment, reload and try again."
			).format(_(self.doc.doctype), frappe.bold(self.doc.name), where),
			title=_("Claim In Use"),
			exc=frappe.DocumentLockedError,
		)

	def check_if_latest(self):
		"""Read the committed row with a locking read; a plain read can see an old snapshot."""
		saved_modified = frappe.db.get_value(self.doc.doctype, self.doc.name, "modified", for_update=True)
		if get_datetime(saved_modified) != get_datetime(self.doc.modified):
			self.release()
			frappe.throw(
				_(
					"{0} {1} was changed in another tab or by another user after you opened it. Reload and try again."
				).format(_(self.doc.doctype), frappe.bold(self.doc.name)),
				title=_("Claim Changed"),
				exc=frappe.TimestampMismatchError,
			)

	@property
	def value(self):
		# nosemgrep
		return (frappe.cache.get(self.key) or b"").decode()

	def release(self):
		if not self.is_owner:
			return
		get_held_claim_locks().pop(self.key, None)
		if self.value.endswith(f"|{self.token}"):
			frappe.cache.delete(self.key)

	def release_after_transaction(self):
		"""Hold the lock until the changes are committed, so the next request reads them."""
		if not self.is_owner:
			return
		frappe.db.after_commit.add(self.release)
		frappe.db.after_rollback.add(self.release)


def get_held_claim_locks():
	"""Claim locks held by the current request, by key."""
	if not hasattr(frappe.local, "claim_locks"):
		frappe.local.claim_locks = {}
	return frappe.local.claim_locks


class ClaimDocument(Document):
	"""Base controller for patient claims: every save and submit runs inside a ClaimLock."""

	def _save(self, *args, **kwargs):
		# A new claim has no saved row to compare or lock; Frappe inserts it from here
		if self.is_new() or not self.name:
			return super()._save(*args, **kwargs)

		lock = ClaimLock(self)
		lock.acquire()
		try:
			result = super()._save(*args, **kwargs)
		except Exception:
			lock.release()
			raise
		lock.release_after_transaction()
		return result

	def validate_has_claim_items(self, items_field):
		if not self.get(items_field):
			frappe.throw(
				_("{0} {1} has no items. Reload the claim and check its items before you submit.").format(
					_(self.doctype), frappe.bold(self.name)
				),
				title=_("No Claim Items"),
			)
