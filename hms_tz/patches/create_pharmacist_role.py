from hms_tz.install import create_roles


def execute():
	"""Add the Healthcare Pharmacist role to sites that lack it."""
	create_roles()
