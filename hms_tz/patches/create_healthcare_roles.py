from hms_tz.install import create_roles


def execute():
	"""Add the Healthcare Practitioner, Receptionist and Pharmacist roles to sites that lack them."""
	create_roles()
