# Copyright (c) 2026, BuFf0k and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = []

EMPLOYEE = frappe._dict(employee_name="Jane Doe", designation="Mine Manager", company="Isambane Mining (Pty) Ltd")


def fake_get_value(appointment):
	def get_value(doctype, name, fields=None, as_dict=False):
		if doctype == "Employee":
			return EMPLOYEE
		if doctype == "Company":
			return "Isambane Mining"
		if doctype == "Safety Legal Appointment":
			return appointment

	return get_value


def appointee(*rows):
	return frappe.get_doc(
		{"doctype": "Safety Legal Appointee", "employee": "HR-EMP-0001", "legal_appointments_carried": list(rows)}
	)


def row(**values):
	return {"legal_appointment": "Mine Manager (MHSA s 3(1)(a))", "valid_from": "2026-01-01", **values}


def appointment(must_report=0, is_temp=0, docstatus=1):
	return frappe._dict(must_report=must_report, is_temp=is_temp, docstatus=docstatus)


class UnitTestSafetyLegalAppointee(UnitTestCase):
	def validate(self, doc, appt):
		with patch.object(frappe.db, "get_value", side_effect=fake_get_value(appt)):
			doc.validate()
		return doc

	def test_pulls_employee_company_and_letter_head(self):
		doc = self.validate(appointee(), appointment())
		self.assertEqual(
			(doc.employee_name, doc.designation, doc.company, doc.letter_head),
			("Jane Doe", "Mine Manager", "Isambane Mining (Pty) Ltd", "Isambane Mining"),
		)

	def test_row_pulls_flags_and_clears_hidden_values(self):
		doc = self.validate(
			appointee(row(must_report=1, is_temporary=1, reporting_freq="Monthly", valid_to="2026-12-31")),
			appointment(),
		)
		r = doc.legal_appointments_carried[0]
		self.assertEqual((r.must_report, r.is_temporary, r.reporting_freq, r.valid_to), (0, 0, None, None))

	def test_row_requirements(self):
		ok = self.validate(
			appointee(row(reporting_freq="Monthly", valid_to="2026-06-30")), appointment(must_report=1, is_temp=1)
		)
		self.assertEqual(ok.legal_appointments_carried[0].reporting_freq, "Monthly")

		refused = [
			(row(valid_from=None), appointment()),  # Valid From always required
			(row(), appointment(must_report=1)),  # reporting frequency required
			(row(), appointment(is_temp=1)),  # Valid To required
			(row(valid_to="2025-12-31"), appointment(is_temp=1)),  # Valid To before Valid From
			(row(), appointment(docstatus=0)),  # draft appointment
			(row(), None),  # missing appointment
		]
		for values, appt in refused:
			with self.assertRaises(frappe.ValidationError, msg=(values, appt)):
				self.validate(appointee(values), appt)
