# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate


class SafetyLegalAppointee(Document):
	# Named by the employee (DocType naming rule "field:employee").

	def validate(self):
		self.set_employee_details()
		for row in self.legal_appointments_carried:
			self.validate_appointment_row(row)

	def set_employee_details(self):
		"""Employee -> name, designation, company; Company -> its default Letter Head.
		Also set by fetch_from in the form; repeated here so a save never keeps stale values."""
		employee = frappe.db.get_value(
			"Employee", self.employee, ["employee_name", "designation", "company"], as_dict=True
		)
		if not employee:
			frappe.throw(_("Employee {0} not found.").format(frappe.bold(self.employee)))
		self.update(employee)
		self.letter_head = (
			frappe.db.get_value("Company", self.company, "default_letter_head") if self.company else None
		)

	def validate_appointment_row(self, row):
		appointment = frappe.db.get_value(
			"Safety Legal Appointment", row.legal_appointment, ["must_report", "is_temp", "docstatus"], as_dict=True
		)
		if not appointment or appointment.docstatus != 1:
			frappe.throw(
				_("Row {0}: Legal Appointment {1} must exist and be submitted.").format(
					row.idx, frappe.bold(row.legal_appointment)
				)
			)
		row.must_report = appointment.must_report
		row.is_temporary = appointment.is_temp

		if not row.valid_from:
			frappe.throw(_("Row {0}: Valid From is required.").format(row.idx))

		if row.must_report:
			if not row.reporting_freq:
				frappe.throw(
					_("Row {0}: {1} has reporting obligations; set the Reporting Frequency.").format(
						row.idx, frappe.bold(row.legal_appointment)
					)
				)
		else:
			row.reporting_freq = None

		if row.is_temporary:
			if not row.valid_to:
				frappe.throw(
					_("Row {0}: {1} is temporary; set Valid To.").format(row.idx, frappe.bold(row.legal_appointment))
				)
			if getdate(row.valid_to) < getdate(row.valid_from):
				frappe.throw(_("Row {0}: Valid To cannot be before Valid From.").format(row.idx))
		else:
			row.valid_to = None
