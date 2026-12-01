# Copyright (c) 2026, BuFf0k and Contributors
# See license.txt

"""Builds a real statute -> regulation -> appointment -> appointee chain and
files reports against it; everything is rolled back after each test."""

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import add_days, today

from safety.permissions import statutory_report_has_permission

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = []

PROOF = "/files/proof-of-submission.pdf"


def users_with(role, count):
	"""Active employees whose users have `role` but no manager role (and, for
	the Employee role, no Safety role either)."""
	excluded = ("Safety Manager", "System Manager") + (("Safety User",) if role == "Employee" else ())
	return frappe.db.sql(
		"""
		select e.name, e.user_id from `tabEmployee` e
		where e.status = 'Active' and ifnull(e.user_id, '') != ''
			and exists (select 1 from `tabHas Role` r where r.parent = e.user_id and r.role = %(role)s)
			and not exists (select 1 from `tabHas Role` r where r.parent = e.user_id and r.role in %(excluded)s)
		limit %(count)s
		""",
		{"role": role, "excluded": excluded, "count": count},
		as_dict=True,
	)


def submitted(values):
	doc = frappe.get_doc(values)
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc


class IntegrationTestSafetyStatutoryReport(UnitTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		safety_users, employees = users_with("Safety User", 2), users_with("Employee", 1)
		if len(safety_users) < 2 or not employees:
			self.skipTest("needs two Safety-User-only and one Employee-only active employee user")
		self.appointee_user, self.other_user = safety_users
		self.employee_user = employees[0]

		statute = submitted(
			{"doctype": "Safety Statute", "short_title": "Test Mine Safety Act", "abbreviation": "TMSA", "act_no": 99, "year": 1999}
		)
		self.statutory_reference = submitted(
			{"doctype": "Safety Statutory Reference", "statute": statute.name, "section": "98", "subsection": "1"}
		)
		self.regulation = submitted(
			{"doctype": "Safety Regulation", "statutory_reference": self.statutory_reference.name, "regulation": "Test Mine Regulations"}
		)
		self.regulation_reference = submitted(
			{"doctype": "Safety Regulation Reference", "safety_regulation": self.regulation.name, "regulation": "2", "subregulation": "13", "paragraph": "1"}
		)
		self.appointment = submitted(
			{
				"doctype": "Safety Legal Appointment",
				"appointment_type": "Safety Regulation Reference",
				"appointment_reference": self.regulation_reference.name,
				"common_name": "Test Competent Person",
				"must_report": 1,
			}
		)
		self.appointee = submitted(
			{
				"doctype": "Safety Legal Appointee",
				"employee": self.appointee_user.name,
				"legal_appointments_carried": [
					{"legal_appointment": self.appointment.name, "valid_from": add_days(today(), -60), "reporting_freq": "Monthly"}
				],
			}
		)
		self.statute = statute
		self.employee_appointee = submitted(
			{
				"doctype": "Safety Legal Appointee",
				"employee": self.employee_user.name,
				"legal_appointments_carried": [
					{"legal_appointment": self.appointment.name, "valid_from": add_days(today(), -60), "reporting_freq": "Monthly"}
				],
			}
		)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def report(self, days_ago=0, **values):
		return frappe.get_doc(
			{
				"doctype": "Safety Statutory Report",
				"appointee": self.appointee.name,
				"legal_appointment": self.appointment.name,
				"report_type": self.report_type(),
				"submission_date": add_days(today(), -days_ago),
				**values,
			}
		)

	def report_type(self):
		if not frappe.db.exists("Safety Statutory Report Type", "Test Monthly Report"):
			frappe.get_doc({"doctype": "Safety Statutory Report Type", "report_type": "Test Monthly Report"}).insert(
				ignore_permissions=True
			)
		return "Test Monthly Report"

	def last_report_date(self):
		return frappe.db.get_value(
			"Safety Legal Appointee Appointment", self.appointee.legal_appointments_carried[0].name, "last_report_date"
		)

	def test_snapshot_of_appointment_and_authority(self):
		doc = self.report().insert(ignore_permissions=True)
		self.assertEqual(doc.employee, self.appointee_user.name)
		self.assertEqual(doc.reporting_freq, "Monthly")
		self.assertEqual(doc.appointee_row, self.appointee.legal_appointments_carried[0].name)
		self.assertEqual(
			(doc.appointment_type, doc.regulation_reference, doc.regulation, doc.statutory_reference, doc.statute),
			(
				"Safety Regulation Reference",
				self.regulation_reference.name,
				self.regulation.name,
				self.statutory_reference.name,
				self.statute.name,
			),
		)

	def test_refusals(self):
		for values in (
			{"days_ago": -1},  # submission date in the future
			{"days_ago": 90},  # before the appointment was held
			{"period_from": today(), "period_to": add_days(today(), -1)},
		):
			with self.assertRaises(frappe.ValidationError, msg=values):
				self.report(**values).insert(ignore_permissions=True)
		doc = self.report().insert(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			doc.submit()  # no proof of submission

	def test_last_report_date_follows_submitted_reports(self):
		older = self.report(days_ago=20, proof_of_submission=PROOF).insert(ignore_permissions=True)
		older.submit()
		self.assertEqual(str(self.last_report_date()), add_days(today(), -20))

		newer = self.report(days_ago=5, proof_of_submission=PROOF).insert(ignore_permissions=True)
		newer.submit()
		self.assertEqual(str(self.last_report_date()), add_days(today(), -5))

		newer.cancel()
		self.assertEqual(str(self.last_report_date()), add_days(today(), -20))
		older.cancel()
		self.assertIsNone(self.last_report_date())

	def test_safety_user_reports_only_as_the_appointee(self):
		frappe.set_user(self.appointee_user.user_id)
		own = self.report().insert()  # no ignore_permissions: a Safety User filing their own
		self.assertEqual(own.owner, self.appointee_user.user_id)
		with self.assertRaises(frappe.PermissionError):
			self.report(appointee=self.employee_appointee.name).insert()

		# Another Safety User reads it, but cannot change it.
		frappe.set_user(self.other_user.user_id)
		self.assertIn(own.name, frappe.get_list("Safety Statutory Report", pluck="name"))
		self.assertTrue(frappe.has_permission("Safety Statutory Report", "read", doc=own.name))
		self.assertFalse(frappe.has_permission("Safety Statutory Report", "write", doc=own.name))
		with self.assertRaises(frappe.PermissionError):
			self.report().insert()  # not their appointee record

	def test_safety_manager_reports_for_anyone(self):
		frappe.set_user("Administrator")
		doc = self.report(appointee=self.employee_appointee.name).insert()
		self.assertEqual(doc.employee, self.employee_user.name)

	def test_employee_reads_only_reports_about_them(self):
		about_employee = self.report(appointee=self.employee_appointee.name).insert(ignore_permissions=True)
		about_safety_user = self.report().insert(ignore_permissions=True)

		frappe.set_user(self.employee_user.user_id)
		visible = frappe.get_list("Safety Statutory Report", pluck="name")
		self.assertIn(about_employee.name, visible)
		self.assertNotIn(about_safety_user.name, visible)
		self.assertTrue(frappe.has_permission("Safety Statutory Report", "read", doc=about_employee.name))
		self.assertFalse(frappe.has_permission("Safety Statutory Report", "write", doc=about_employee.name))
		self.assertFalse(frappe.has_permission("Safety Statutory Report", "create"))
		self.assertFalse(
			statutory_report_has_permission(
				frappe.get_doc("Safety Statutory Report", about_safety_user.name), "read", self.employee_user.user_id
			)
		)
