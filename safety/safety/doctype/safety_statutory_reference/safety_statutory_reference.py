# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

# Most significant first; each level only exists inside the one before it.
LEVELS = ("section", "subsection", "paragraph", "subparagraph")


class SafetyStatutoryReference(Document):
	def autoname(self):
		# Amendments never reach here - Frappe names them "<name>-1" first.
		clean_levels(self, LEVELS)
		abbreviation = (frappe.db.get_value("Safety Statute", self.statute, "abbreviation") or "").strip()
		if not abbreviation:
			frappe.throw(_("Statute {0} has no Abbreviation.").format(frappe.bold(self.statute)))
		set_unique_name(self, reference_name(abbreviation, *(self.get(level) for level in LEVELS)))

	def validate(self):
		clean_levels(self, LEVELS)


def reference_name(abbreviation, section, subsection=None, paragraph=None, subparagraph=None):
	"""e.g. "MHSA s 5", "MHSA s 5(1)", "MHSA s 5(1)(a)(i)"."""
	return citation(abbreviation, "s", section, subsection, paragraph, subparagraph)


# ---- shared with Safety Regulation Reference ----


def citation(prefix, marker, first, *nested):
	"""'{prefix} {marker} {first}({nested})...' down to the deepest level given,
	e.g. ("MHSA", "s", "5", "1", "a") -> "MHSA s 5(1)(a)"."""
	name = f"{prefix.strip()} {marker} {clean_level(first)}"
	for value in nested:
		value = clean_level(value)
		if not value:
			break
		name += f"({value})"
	return name


def clean_level(value):
	return (value or "").strip().strip("()").strip()


def clean_levels(doc, levels):
	"""Store bare values ("(1)" -> "1") and refuse a gap: a paragraph needs
	the level above it, a subparagraph needs a paragraph."""
	for level in levels:
		doc.set(level, clean_level(doc.get(level)))
	for higher, lower in zip(levels, levels[1:]):
		if doc.get(lower) and not doc.get(higher):
			frappe.throw(
				_("{0} needs a {1}.").format(_(doc.meta.get_label(lower)), _(doc.meta.get_label(higher))),
				title=_("Incomplete Reference"),
			)


def set_unique_name(doc, name):
	if frappe.db.exists(doc.doctype, name):
		frappe.throw(_("{0} already exists.").format(frappe.bold(name)), title=_("Duplicate {0}").format(_(doc.doctype)))
	doc.name = name
