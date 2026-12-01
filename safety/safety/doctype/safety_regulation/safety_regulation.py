# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class SafetyRegulation(Document):
	def autoname(self):
		# Amendments never reach here - Frappe names them "<name>-1" first.
		self.regulation = (self.regulation or "").strip()
		if not self.regulation:
			frappe.throw(_("Regulation Name is required before naming."))
		if not self.statutory_reference:
			frappe.throw(_("A regulation can only be promulgated in terms of a Statutory Reference."))

		name = regulation_name(self.statutory_reference, self.regulation)
		if frappe.db.exists(self.doctype, name):
			frappe.throw(
				_("{0} already exists. Attach the new version to it instead.").format(frappe.bold(name)),
				title=_("Duplicate Safety Regulation"),
			)
		self.name = name


def regulation_name(statutory_reference, regulation):
	"""e.g. "MHSA s 98(1): Mine Health and Safety Regulations"."""
	return f"{statutory_reference.strip()}: {regulation.strip()}"
