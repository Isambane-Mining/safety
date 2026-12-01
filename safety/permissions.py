# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

"""Record-level access for Safety Statutory Report.

- Safety Manager / System Manager: everything, for any appointee.
- Safety User: reads every report, but creates, edits and submits only
  reports where they are the appointee (Safety Legal Appointee -> Employee
  -> User ID).
- Employee role (an appointee without a Safety role): reads only the reports
  about themselves.

The role DocPerms grant the actions; these hooks only narrow them.
"""

import frappe

MANAGER_ROLES = {"System Manager", "Safety Manager"}
READ_ALL_ROLES = MANAGER_ROLES | {"Safety User"}
READ_PTYPES = {"read", "select", "print", "email", "report", "export", "share"}


def is_manager(user):
	return user == "Administrator" or bool(MANAGER_ROLES & set(frappe.get_roles(user)))


def reads_all(user):
	return user == "Administrator" or bool(READ_ALL_ROLES & set(frappe.get_roles(user)))


def own_appointees(user):
	"""Safety Legal Appointee names for the Employee(s) linked to this user."""
	employees = frappe.get_all("Employee", filters={"user_id": user}, pluck="name")
	if not employees:
		return []
	return frappe.get_all("Safety Legal Appointee", filters={"employee": ["in", employees]}, pluck="name")


def is_own_report(doc, user):
	return bool(doc.appointee) and doc.appointee in own_appointees(user)


def statutory_report_query_conditions(user=None, doctype=None):
	user = user or frappe.session.user
	if reads_all(user):
		return ""
	u = frappe.db.escape(user)
	return f"""(`tabSafety Statutory Report`.`appointee` in (
			select a.`name` from `tabSafety Legal Appointee` a
			inner join `tabEmployee` e on e.`name` = a.`employee`
			where e.`user_id` = {u}))"""


def statutory_report_has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if is_manager(user):
		return True
	if (ptype or "read") in READ_PTYPES and reads_all(user):
		return True
	# Writing (Safety User), or anything else (Employee): only their own.
	if doc.is_new() and not doc.appointee:
		return True  # the appointee is checked once chosen, on save
	return is_own_report(doc, user)
