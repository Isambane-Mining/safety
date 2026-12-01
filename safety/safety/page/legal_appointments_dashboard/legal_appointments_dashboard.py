# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

"""Legal Appointments Dashboard: every appointment carried by a submitted
Safety Legal Appointee, whether it is still valid, and whether its statutory
reporting is up to date.

Reporting schedule: a report falls due one reporting period after the
appointment's last submitted report (Last Report Date), or after Valid From
when none has been submitted yet. Every due date that has passed since then
without a report is outstanding. Reporting stops counting at Valid To.
"""

from datetime import date

import frappe
from frappe.utils import add_days, add_months, date_diff, getdate, today

EXPIRING_WITHIN_DAYS = 30
DUE_SOON_WITHIN_DAYS = 7

# Reporting Frequency -> (months, days) per period
PERIODS = {
	"Daily": (0, 1),
	"Weekly": (0, 7),
	"Monthly": (1, 0),
	"Quarterly": (3, 0),
	"Bi-Annually": (6, 0),
	"Annually": (12, 0),
}

# Most urgent first, for sorting.
APPOINTMENT_STATUSES = ("Expired", "Expiring", "Not Yet Valid", "Active")
REPORTING_STATUSES = ("Overdue", "Due Soon", "No Frequency Set", "Up to Date", "Not Required")


def next_due(anchor, frequency, periods=1) -> date:
	months, days = PERIODS[frequency]
	return getdate(add_months(anchor, months * periods) if months else add_days(anchor, days * periods))


def appointment_status(valid_from, valid_to, on: date) -> str:
	if valid_from and getdate(valid_from) > on:
		return "Not Yet Valid"
	if valid_to:
		left = date_diff(valid_to, on)
		if left < 0:
			return "Expired"
		if left <= EXPIRING_WITHIN_DAYS:
			return "Expiring"
	return "Active"


def reporting_status(must_report, frequency, valid_from, valid_to, last_report_date, on: date) -> frappe._dict:
	"""{status, next_due, outstanding} for one appointment row."""
	out = frappe._dict(status="Not Required", next_due=None, outstanding=0)
	if not must_report:
		return out
	if frequency not in PERIODS or not valid_from:
		out.status = "No Frequency Set"
		return out

	anchor = getdate(last_report_date or valid_from)
	end = min(on, getdate(valid_to)) if valid_to else on
	# Due dates passed (up to today, or Valid To) since the anchor.
	while next_due(anchor, frequency, out.outstanding + 1) <= end:
		out.outstanding += 1
	upcoming = next_due(anchor, frequency, out.outstanding + 1)
	if valid_to and upcoming > getdate(valid_to):
		upcoming = None  # the appointment ends before another report falls due

	if out.outstanding:
		out.status = "Overdue"
		out.next_due = next_due(anchor, frequency)  # the earliest missed one
	elif upcoming and date_diff(upcoming, on) <= DUE_SOON_WITHIN_DAYS:
		out.status, out.next_due = "Due Soon", upcoming
	else:
		out.status, out.next_due = "Up to Date", upcoming
	return out


@frappe.whitelist()
def get_dashboard_data(company=None):
	frappe.has_permission("Safety Legal Appointee", "read", throw=True)
	from safety.permissions import is_manager, own_appointees

	own = set(own_appointees(frappe.session.user))
	rows = appointment_rows(company)
	for row in rows:
		row["is_own"] = row["appointee"] in own
	return {
		"rows": rows,
		"on": getdate(today()),
		"settings": _settings(),
		"can_report_for_all": is_manager(frappe.session.user),
	}


def appointment_rows(company=None, on=None):
	"""Every appointment carried by a submitted appointee, with its appointment
	and reporting status, most urgent first. No permission check: callers do
	that (the dashboard) or run as the system (the daily reminders)."""
	on = getdate(on or today())
	filters = {"docstatus": 1}
	if company:
		filters["company"] = company
	appointees = {
		a.name: a
		for a in frappe.get_all(
			"Safety Legal Appointee", filters=filters, fields=["name", "employee", "employee_name", "designation", "company"]
		)
	}
	if not appointees:
		return []

	rows = frappe.get_all(
		"Safety Legal Appointee Appointment",
		filters={"parenttype": "Safety Legal Appointee", "parent": ["in", list(appointees)]},
		fields=[
			"name",
			"parent",
			"legal_appointment",
			"must_report",
			"is_temporary",
			"valid_from",
			"valid_to",
			"reporting_freq",
			"last_report_date",
			"attach",
		],
		order_by="parent, idx",
	)
	report_counts = {
		r.appointee_row: r
		for r in frappe.get_all(
			"Safety Statutory Report",
			filters={"appointee_row": ["in", [r.name for r in rows] or [""]], "docstatus": ["<", 2]},
			fields=["appointee_row", {"COUNT": "*", "as": "total"}, {"SUM": "docstatus", "as": "submitted"}],
			group_by="appointee_row",
		)
	}
	out = []
	for row in rows:
		appointee = appointees[row.parent]
		reporting = reporting_status(
			row.must_report, row.reporting_freq, row.valid_from, row.valid_to, row.last_report_date, on
		)
		counts = report_counts.get(row.name) or frappe._dict(total=0, submitted=0)
		out.append(
			{
				"appointee": row.parent,
				"employee": appointee.employee,
				"employee_name": appointee.employee_name,
				"designation": appointee.designation,
				"company": appointee.company,
				"legal_appointment": row.legal_appointment,
				"is_temporary": row.is_temporary,
				"valid_from": row.valid_from,
				"valid_to": row.valid_to,
				"days_left": date_diff(row.valid_to, on) if row.valid_to else None,
				"appointment_status": appointment_status(row.valid_from, row.valid_to, on),
				"has_signed_appointment": bool(row.attach),
				"must_report": row.must_report,
				"reporting_freq": row.reporting_freq,
				"last_report_date": row.last_report_date,
				"next_due": reporting.next_due,
				"outstanding": reporting.outstanding,
				"reporting_status": reporting.status,
				"reports_submitted": int(counts.submitted or 0),
				"reports_draft": int(counts.total or 0) - int(counts.submitted or 0),
			}
		)
	out.sort(
		key=lambda r: (
			REPORTING_STATUSES.index(r["reporting_status"]),
			APPOINTMENT_STATUSES.index(r["appointment_status"]),
			r["employee_name"] or "",
		)
	)
	return out


def _settings():
	return {"expiring_within_days": EXPIRING_WITHIN_DAYS, "due_soon_within_days": DUE_SOON_WITHIN_DAYS}
