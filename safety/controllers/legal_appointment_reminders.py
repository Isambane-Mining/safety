# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

"""Daily Legal Appointment reminders (hooks.py scheduler_events "daily").

One digest email per person per day, only when there is something to say:

- each Safety Legal Appointee: their own items;
- each Safety Manager: every appointee's items (a manager who is also an
  appointee gets only this digest).

Items, using the Legal Appointments Dashboard's own statuses so the email and
the dashboard always agree:

- statutory reporting Overdue, or Due Soon;
- appointments Expiring, or Expired within the last EXPIRED_REMINDER_DAYS
  days (after that a lapsed appointment is history, not a reminder).
"""

import frappe
from frappe import _
from frappe.utils import date_diff, escape_html, format_date, get_url, getdate, today

from safety.safety.doctype.document_register.document_register import _get_employee_email
from safety.safety.page.legal_appointments_dashboard.legal_appointments_dashboard import appointment_rows

EXPIRED_REMINDER_DAYS = 7
DASHBOARD_ROUTE = "/desk/legal-appointments-dashboard"


def send_daily_reminders():
	on = getdate(today())
	items = reminder_items(appointment_rows(on=on), on)
	if not items:
		return

	managers = safety_manager_emails()
	for email, digest in digests(items, managers).items():
		frappe.sendmail(
			recipients=[email],
			subject=digest_subject(digest),
			message=digest_message(digest, for_manager=email in managers),
		)


def reminder_items(rows, on):
	"""Dashboard rows -> what needs a reminder today (one row may give two items)."""
	items = []
	for row in rows:
		if row["appointment_status"] == "Expired" and date_diff(on, row["valid_to"]) > EXPIRED_REMINDER_DAYS:
			continue
		if row["reporting_status"] in ("Overdue", "Due Soon"):
			items.append(frappe._dict(row, kind="report", status=row["reporting_status"]))
		if row["appointment_status"] in ("Expiring", "Expired"):
			items.append(frappe._dict(row, kind="appointment", status=row["appointment_status"]))
	order = {"Overdue": 0, "Expired": 1, "Due Soon": 2, "Expiring": 3}
	items.sort(key=lambda i: (order[i.status], i.employee_name or ""))
	return items


def digests(items, manager_emails):
	"""{email: [items]}: each appointee their own, each manager everything."""
	out = {email: list(items) for email in manager_emails}
	emails = {}
	for item in items:
		if item.employee not in emails:
			emails[item.employee] = _get_employee_email(item.employee)
		email = emails[item.employee]
		if email and email not in manager_emails:
			out.setdefault(email, []).append(item)
	return out


def safety_manager_emails():
	users = frappe.get_all(
		"Has Role",
		filters={"role": "Safety Manager", "parenttype": "User", "parent": ["not in", ["Administrator", "Guest"]]},
		pluck="parent",
	)
	if not users:
		return set()
	return set(frappe.get_all("User", filters={"name": ["in", users], "enabled": 1}, pluck="email"))


def digest_subject(items):
	counts = {}
	for item in items:
		counts[item.status] = counts.get(item.status, 0) + 1
	labels = {
		"Overdue": _("{0} statutory report(s) overdue"),
		"Due Soon": _("{0} statutory report(s) due soon"),
		"Expired": _("{0} appointment(s) expired"),
		"Expiring": _("{0} appointment(s) expiring"),
	}
	parts = [labels[s].format(counts[s]) for s in ("Overdue", "Expired", "Due Soon", "Expiring") if s in counts]
	return _("Legal Appointments: {0}").format(", ".join(parts))


def describe(item):
	when = lambda d: format_date(d)  # noqa: E731
	if item.kind == "report":
		if item.status == "Overdue":
			return _("{0} statutory report(s) outstanding, the first due {1}").format(item.outstanding, when(item.next_due))
		return _("Statutory report due {0}").format(when(item.next_due))
	if item.status == "Expired":
		return _("Appointment expired on {0}").format(when(item.valid_to))
	return _("Appointment expires on {0} ({1} days)").format(when(item.valid_to), item.days_left)


def digest_message(items, for_manager):
	colours = {"Overdue": "#c0392b", "Expired": "#c0392b", "Due Soon": "#d35400", "Expiring": "#d35400"}
	rows = []
	for item in items:
		appointee_url = get_url(f"/desk/safety-legal-appointee/{item.appointee}")
		who = (
			f'<td style="padding:6px 8px;border-bottom:1px solid #eee;"><a href="{appointee_url}">'
			f"{escape_html(item.employee_name or item.employee)}</a></td>"
			if for_manager
			else ""
		)
		rows.append(
			"<tr>"
			f"{who}"
			f'<td style="padding:6px 8px;border-bottom:1px solid #eee;">{escape_html(item.legal_appointment)}</td>'
			f'<td style="padding:6px 8px;border-bottom:1px solid #eee;color:{colours[item.status]};font-weight:600;">'
			f"{escape_html(_(item.status))}</td>"
			f'<td style="padding:6px 8px;border-bottom:1px solid #eee;">{escape_html(describe(item))}</td>'
			"</tr>"
		)
	head = (f'<th align="left" style="padding:6px 8px;">{_("Appointee")}</th>' if for_manager else "") + (
		f'<th align="left" style="padding:6px 8px;">{_("Appointment")}</th>'
		f'<th align="left" style="padding:6px 8px;">{_("Status")}</th>'
		f'<th align="left" style="padding:6px 8px;">{_("Detail")}</th>'
	)
	intro = (
		_("The following legal appointments need attention:")
		if for_manager
		else _("The following legal appointments you carry need attention:")
	)
	return (
		f"<p>{intro}</p>"
		f'<table style="border-collapse:collapse;width:100%;font-size:13px;"><thead><tr style="background:#f5f5f5;">'
		f"{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
		f'<p><a href="{get_url(DASHBOARD_ROUTE)}">{_("Open the Legal Appointments Dashboard")}</a></p>'
	)
