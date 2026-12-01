# Copyright (c) 2026, BuFf0k and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from safety.safety.doctype.safety_regulation_reference.safety_regulation_reference import reference_name

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = []

REGULATION = "MHSA s 98(1): Mine Health and Safety Regulations"
REGULATION_NAME = "Mine Health and Safety Regulations"


def reference(**values):
	return frappe.get_doc({"doctype": "Safety Regulation Reference", "safety_regulation": REGULATION, **values})


class UnitTestSafetyRegulationReference(UnitTestCase):
	def test_reference_name(self):
		self.assertEqual(reference_name(REGULATION_NAME, "3"), f"{REGULATION_NAME} Reg 3")
		self.assertEqual(reference_name(REGULATION_NAME, "3.1", "1"), f"{REGULATION_NAME} Reg 3.1(1)")
		self.assertEqual(
			reference_name(f" {REGULATION_NAME} ", " 3 ", "(1)", "(a)", " (ii) "), f"{REGULATION_NAME} Reg 3(1)(a)(ii)"
		)

	def test_autoname_uses_the_regulation_name_not_its_document_name(self):
		doc = reference(regulation="8", subregulation="(10)", paragraph="b")
		with (
			patch.object(frappe.db, "get_value", return_value=REGULATION_NAME) as get_value,
			patch.object(frappe.db, "exists", return_value=False),
		):
			doc.autoname()
		get_value.assert_called_with("Safety Regulation", REGULATION, "regulation")
		self.assertEqual(doc.name, f"{REGULATION_NAME} Reg 8(10)(b)")
		self.assertEqual(doc.subregulation, "10")

	def test_refusals(self):
		with patch.object(frappe.db, "get_value", return_value=None), self.assertRaises(frappe.ValidationError):
			reference(regulation="3").autoname()
		with (
			patch.object(frappe.db, "get_value", return_value=REGULATION_NAME),
			patch.object(frappe.db, "exists", return_value=True),
			self.assertRaises(frappe.ValidationError),
		):
			reference(regulation="3").autoname()
		for gap in ({"paragraph": "a"}, {"subregulation": "1", "subparagraph": "i"}):
			with self.assertRaises(frappe.ValidationError, msg=gap):
				reference(regulation="3", **gap).validate()
