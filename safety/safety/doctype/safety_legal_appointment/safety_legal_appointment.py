# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from safety.safety.doctype.safety_statutory_reference.safety_statutory_reference import set_unique_name

# What an appointment can be made in terms of (Type of Appointment).
APPOINTMENT_TYPES = ("Safety Statutory Reference", "Safety Regulation Reference")


class SafetyLegalAppointment(Document):
	def autoname(self):
		# Amendments never reach here - Frappe names them "<name>-1" first.
		self.common_name = (self.common_name or "").strip()
		if not self.common_name:
			frappe.throw(_("Common Name of Appointment is required before naming."))
		self.validate_appointment_reference()
		set_unique_name(self, appointment_name(self.common_name, self.appointment_reference))

	def validate(self):
		self.validate_appointment_reference()

	def validate_appointment_reference(self):
		"""The Type of Appointment's link filter only applies in the browser."""
		if self.appointment_type not in APPOINTMENT_TYPES:
			frappe.throw(
				_("Type of Appointment must be one of: {0}.").format(", ".join(_(t) for t in APPOINTMENT_TYPES))
			)
		docstatus = frappe.db.get_value(self.appointment_type, self.appointment_reference, "docstatus")
		if docstatus != 1:
			frappe.throw(
				_("{0} {1} must exist and be submitted.").format(
					_(self.appointment_type), frappe.bold(self.appointment_reference)
				)
			)


def appointment_name(common_name, appointment_reference):
	"""e.g. "Mine Manager (MHSA s 3(1)(a))"."""
	return f"{common_name.strip()} ({appointment_reference.strip()})"
