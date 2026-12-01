# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

"""Safety Statutory Report: a report a Safety Legal Appointee makes under one
of the appointments they carry.

While a draft, every save captures what applied on the Date of Submission:
the appointee's matching Legal Appointments Carried row (its validity and
reporting frequency) and the legal authority behind the appointment - the
statutory reference and statute, or the regulation reference, regulation and
the statutory reference it was promulgated under. Once submitted, that
snapshot stays as it was even if the appointment later changes.

Submitting (and cancelling) keeps Last Report Date on that appointee row in
step: it is always the latest Date of Submission of the row's submitted
reports.

Who can see/edit what: see safety/permissions.py.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, today

ROW_DOCTYPE = "Safety Legal Appointee Appointment"


class SafetyStatutoryReport(Document):
	def validate(self):
		self.validate_reporter()
		if getdate(self.submission_date) > getdate(today()):
			frappe.throw(_("Date of Submission cannot be in the future."))
		if self.period_from and self.period_to and getdate(self.period_to) < getdate(self.period_from):
			frappe.throw(_("Period Covered To cannot be before Period Covered From."))
		self.set_snapshot()

	def validate_reporter(self):
		"""Only a Safety Manager reports for someone else; a Safety User only
		for themselves (also enforced by safety/permissions.py)."""
		from safety.permissions import is_manager, is_own_report

		user = frappe.session.user
		if not is_manager(user) and not is_own_report(self, user):
			frappe.throw(
				_("You can only make a Statutory Report where you are the Safety Legal Appointee."),
				frappe.PermissionError,
			)

	def before_submit(self):
		if not self.proof_of_submission:
			frappe.throw(_("Attach the Proof of Submission before submitting this report."))

	def on_submit(self):
		refresh_last_report_date(self.appointee_row)

	def on_cancel(self):
		refresh_last_report_date(self.appointee_row)

	def set_snapshot(self):
		appointee = frappe.db.get_value(
			"Safety Legal Appointee",
			self.appointee,
			["docstatus", "employee", "employee_name", "designation", "company", "letter_head"],
			as_dict=True,
		)
		if not appointee or appointee.docstatus != 1:
			frappe.throw(_("Safety Legal Appointee {0} must exist and be submitted.").format(frappe.bold(self.appointee)))
		appointee.pop("docstatus")
		self.update(appointee)

		row = carried_appointment(self.appointee, self.legal_appointment, self.submission_date)
		if not row:
			frappe.throw(
				_("{0} did not carry the appointment {1} on {2}.").format(
					frappe.bold(self.employee_name or self.appointee),
					frappe.bold(self.legal_appointment),
					frappe.format(self.submission_date, {"fieldtype": "Date"}),
				),
				title=_("Appointment Not Held"),
			)
		self.appointee_row = row.name
		self.reporting_freq = row.reporting_freq
		self.appointment_valid_from = row.valid_from
		self.appointment_valid_to = row.valid_to

		self.update(legal_authority(self.legal_appointment))


def carried_appointment(appointee, legal_appointment, on_date):
	"""The appointee's Legal Appointments Carried row for this appointment that
	was valid on `on_date` (the most recent one, if periods overlap)."""
	on_date = getdate(on_date)
	rows = frappe.get_all(
		ROW_DOCTYPE,
		filters={"parenttype": "Safety Legal Appointee", "parent": appointee, "legal_appointment": legal_appointment},
		fields=["name", "valid_from", "valid_to", "reporting_freq"],
		order_by="valid_from desc",
	)
	for row in rows:
		if row.valid_from and getdate(row.valid_from) <= on_date and (not row.valid_to or on_date <= getdate(row.valid_to)):
			return row
	return None


def legal_authority(legal_appointment):
	"""The statutory and/or regulatory authority behind an appointment."""
	appointment = frappe.db.get_value(
		"Safety Legal Appointment", legal_appointment, ["appointment_type", "appointment_reference"], as_dict=True
	)
	if not appointment:
		frappe.throw(_("Legal Appointment {0} not found.").format(frappe.bold(legal_appointment)))

	out = frappe._dict(
		appointment_type=appointment.appointment_type,
		appointment_reference=appointment.appointment_reference,
		statute=None,
		statutory_reference=None,
		regulation=None,
		regulation_reference=None,
	)
	if appointment.appointment_type == "Safety Regulation Reference":
		out.regulation_reference = appointment.appointment_reference
		out.regulation = frappe.db.get_value(
			"Safety Regulation Reference", out.regulation_reference, "safety_regulation"
		)
		out.statutory_reference = frappe.db.get_value("Safety Regulation", out.regulation, "statutory_reference")
	elif appointment.appointment_type == "Safety Statutory Reference":
		out.statutory_reference = appointment.appointment_reference
	if out.statutory_reference:
		out.statute = frappe.db.get_value("Safety Statutory Reference", out.statutory_reference, "statute")
	return out


def refresh_last_report_date(appointee_row):
	"""Last Report Date = the latest submitted report's Date of Submission
	(None once none remain). Written directly: the appointee is submitted and
	this field is read-only to users."""
	if not appointee_row:
		return
	latest = frappe.db.get_value(
		"Safety Statutory Report",
		{"appointee_row": appointee_row, "docstatus": 1},
		"submission_date",
		order_by="submission_date desc",
	)
	frappe.db.set_value(ROW_DOCTYPE, appointee_row, "last_report_date", latest, update_modified=False)


# ---- form helpers ----


@frappe.whitelist()
def get_own_appointees():
	"""The current user's own submitted Safety Legal Appointee record(s)."""
	from safety.permissions import own_appointees

	frappe.has_permission("Safety Statutory Report", "create", throw=True)
	names = own_appointees(frappe.session.user)
	return frappe.get_all("Safety Legal Appointee", filters={"name": ["in", names or [""]], "docstatus": 1}, pluck="name")


@frappe.whitelist()
def get_snapshot(appointee, legal_appointment, submission_date=None):
	"""What the form shows before saving (validate() sets the same on save)."""
	frappe.has_permission("Safety Statutory Report", "read", throw=True)
	row = carried_appointment(appointee, legal_appointment, submission_date or today())
	out = legal_authority(legal_appointment)
	out.update(
		reporting_freq=row.reporting_freq if row else None,
		appointment_valid_from=row.valid_from if row else None,
		appointment_valid_to=row.valid_to if row else None,
		carried=bool(row),
	)
	return out


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def carried_appointments_query(doctype, txt, searchfield, start, page_len, filters):
	"""Legal Appointment picker: only what the chosen appointee carries."""
	frappe.has_permission("Safety Statutory Report", "read", throw=True)
	appointee = (filters or {}).get("appointee")
	if not appointee:
		return []
	return frappe.db.sql(
		f"""
		SELECT DISTINCT row.legal_appointment, row.reporting_freq
		FROM `tab{ROW_DOCTYPE}` row
		WHERE row.parenttype = 'Safety Legal Appointee'
			AND row.parent = %(appointee)s
			AND row.legal_appointment LIKE %(txt)s
		ORDER BY row.legal_appointment
		LIMIT %(start)s, %(page_len)s
		""",
		{"appointee": appointee, "txt": f"%{txt}%", "start": start, "page_len": page_len},
	)
