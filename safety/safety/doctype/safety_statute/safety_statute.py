# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate, nowdate


class SafetyStatute(Document):
	def autoname(self):
		# Amendments never reach here - Frappe names them "<name>-1" first.
		self.short_title = (self.short_title or "").strip()
		if not self.short_title:
			frappe.throw(_("Short Title is required before naming."))
		self.validate_year()

		name = statute_name(self.short_title, self.act_no, self.year)
		if frappe.db.exists(self.doctype, name):
			frappe.throw(
				_("{0} already exists. Attach the new version to it instead.").format(frappe.bold(name)),
				title=_("Duplicate Safety Statute"),
			)
		self.name = name

	def validate(self):
		self.validate_year()

	def validate_year(self):
		"""A real, already-past calendar year: four digits, not after this year."""
		year = cint(self.year)
		current_year = getdate(nowdate()).year
		if not 1000 <= year <= current_year:
			frappe.throw(
				_("Year of Publication must be a four-digit year no later than {0}, e.g. 1996.").format(
					current_year
				),
				title=_("Invalid Year"),
			)


def statute_name(short_title, act_no, year):
	"""e.g. "Mine Health and Safety Act, No 29 of 1996"."""
	return f"{short_title.strip()}, No {cint(act_no)} of {cint(year)}"
