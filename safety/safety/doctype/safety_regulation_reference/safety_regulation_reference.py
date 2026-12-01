# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from safety.safety.doctype.safety_statutory_reference.safety_statutory_reference import (
	citation,
	clean_levels,
	set_unique_name,
)

# Most significant first; each level only exists inside the one before it.
LEVELS = ("regulation", "subregulation", "paragraph", "subparagraph")


class SafetyRegulationReference(Document):
	def autoname(self):
		# Amendments never reach here - Frappe names them "<name>-1" first.
		clean_levels(self, LEVELS)
		regulation_name = (frappe.db.get_value("Safety Regulation", self.safety_regulation, "regulation") or "").strip()
		if not regulation_name:
			frappe.throw(_("Regulation {0} has no Regulation Name.").format(frappe.bold(self.safety_regulation)))
		set_unique_name(self, reference_name(regulation_name, *(self.get(level) for level in LEVELS)))

	def validate(self):
		clean_levels(self, LEVELS)


def reference_name(regulation_name, regulation, subregulation=None, paragraph=None, subparagraph=None):
	"""e.g. "Mine Health and Safety Regulations Reg 3", "... Reg 3(1)(a)(i)"."""
	return citation(regulation_name, "Reg", regulation, subregulation, paragraph, subparagraph)
