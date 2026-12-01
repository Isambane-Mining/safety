# Copyright (c) 2026, BuFf0k and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from safety.safety.doctype.safety_statutory_reference.safety_statutory_reference import reference_name

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = []


def reference(**values):
	return frappe.get_doc(
		{"doctype": "Safety Statutory Reference", "statute": "Mine Health and Safety Act, No 29 of 1996", **values}
	)


class UnitTestSafetyStatutoryReference(UnitTestCase):
	def test_reference_name(self):
		self.assertEqual(reference_name("MHSA", "5"), "MHSA s 5")
		self.assertEqual(reference_name("MHSA", "5", "1"), "MHSA s 5(1)")
		self.assertEqual(reference_name("MHSA", "5", "1", "a"), "MHSA s 5(1)(a)")
		self.assertEqual(reference_name(" MHSA ", " 5 ", "(1)", " (a) ", "(ii)"), "MHSA s 5(1)(a)(ii)")

	def test_autoname_uses_the_statutes_abbreviation(self):
		doc = reference(section="11", subsection="(5)", paragraph="b")
		with (
			patch.object(frappe.db, "get_value", return_value="MHSA"),
			patch.object(frappe.db, "exists", return_value=False),
		):
			doc.autoname()
		self.assertEqual(doc.name, "MHSA s 11(5)(b)")
		self.assertEqual(doc.subsection, "5")

	def test_refusals(self):
		with patch.object(frappe.db, "get_value", return_value=""), self.assertRaises(frappe.ValidationError):
			reference(section="5").autoname()
		with (
			patch.object(frappe.db, "get_value", return_value="MHSA"),
			patch.object(frappe.db, "exists", return_value=True),
			self.assertRaises(frappe.ValidationError),
		):
			reference(section="5").autoname()
		for gap in ({"paragraph": "a"}, {"subsection": "1", "subparagraph": "i"}):
			with self.assertRaises(frappe.ValidationError, msg=gap):
				reference(section="5", **gap).validate()
