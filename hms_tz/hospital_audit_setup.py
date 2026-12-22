import frappe


def ensure_roles():
    for name in ("Hospital Audit Manager", "Hospital Audit Viewer"):
        if not frappe.db.exists("Role", name):
            frappe.get_doc({"doctype": "Role", "role_name": name, "desk_access": 1}).insert(ignore_permissions=True)


def after_install():
    from hms_tz.install import after_install as existing_after_install

    existing_after_install()
    ensure_roles()
