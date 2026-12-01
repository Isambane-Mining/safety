# Copyright (c) 2026, BuFf0k and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = []


def appointment(**values):
	return frappe.get_doc(
		{
			"doctype": "Safety Legal Appointment",
			"appointment_type": "Safety Statutory Reference",
			"appointment_reference": "MHSA s 3(1)(a)",
			"common_name": "  Mine Manager ",
			**values,
		}
	)


class UnitTestSafetyLegalAppointment(UnitTestCase):
	def test_name(self):
		doc = appointment()
		with patch.object(frappe.db, "get_value", return_value=1), patch.object(frappe.db, "exists", return_value=False):
			doc.autoname()
		self.assertEqual(doc.name, "Mine Manager (MHSA s 3(1)(a))")
		self.assertEqual(doc.common_name, "Mine Manager")

	def test_refusals(self):
		cases = [
			({"common_name": " "}, 1, False),  # no common name
			({"appointment_type": "User"}, 1, False),  # not a statutory/regulation reference
			({}, 0, False),  # draft reference
			({}, None, False),  # missing reference
			({}, 1, True),  # duplicate
		]
		for values, docstatus, exists in cases:
			with (
				patch.object(frappe.db, "get_value", return_value=docstatus),
				patch.object(frappe.db, "exists", return_value=exists),
				self.assertRaises(frappe.ValidationError, msg=(values, docstatus, exists)),
			):
				appointment(**values).autoname()
