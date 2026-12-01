# Copyright (c) 2026, BuFf0k and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = []


def regulation(**values):
	return frappe.get_doc(
		{
			"doctype": "Safety Regulation",
			"statutory_reference": "MHSA s 98(1)",
			"regulation": "  Mine Health and Safety Regulations ",
			**values,
		}
	)


class UnitTestSafetyRegulation(UnitTestCase):
	def test_name(self):
		doc = regulation()
		with patch.object(frappe.db, "exists", return_value=False):
			doc.autoname()
		self.assertEqual(doc.name, "MHSA s 98(1): Mine Health and Safety Regulations")
		self.assertEqual(doc.regulation, "Mine Health and Safety Regulations")

	def test_refusals(self):
		with patch.object(frappe.db, "exists", return_value=True), self.assertRaises(frappe.ValidationError):
			regulation().autoname()
		for missing in ({"regulation": "  "}, {"statutory_reference": None}):
			with patch.object(frappe.db, "exists", return_value=False), self.assertRaises(frappe.ValidationError):
				regulation(**missing).autoname()
