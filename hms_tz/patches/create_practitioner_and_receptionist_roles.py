from hms_tz.install import create_roles


def execute():
	"""Add the Healthcare Practitioner and Healthcare Receptionist roles to sites that lack them."""
	create_roles()
