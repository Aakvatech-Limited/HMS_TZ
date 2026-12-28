from hms_tz.install import create_roles


def execute():
	"""Add the hms_tz roles to sites that lack them."""
	create_roles()
