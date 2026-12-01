# Copyright (c) 2026, BuFf0k and Contributors
# See license.txt

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import add_days, add_months, getdate, today

from safety.safety.page.legal_appointments_dashboard.legal_appointments_dashboard import (
	appointment_status,
	get_dashboard_data,
	reporting_status,
)

ON = getdate("2026-12-01")


class UnitTestAppointmentStatus(UnitTestCase):
	def test_statuses(self):
		self.assertEqual(appointment_status("2026-01-01", None, ON), "Active")
		self.assertEqual(appointment_status("2026-01-01", "2027-06-30", ON), "Active")
		self.assertEqual(appointment_status("2026-01-01", "2026-12-31", ON), "Expiring")  # 30 days left
		self.assertEqual(appointment_status("2026-01-01", "2026-12-01", ON), "Expiring")  # last day
		self.assertEqual(appointment_status("2026-01-01", "2026-11-30", ON), "Expired")
		self.assertEqual(appointment_status("2026-12-02", None, ON), "Not Yet Valid")


class UnitTestReportingStatus(UnitTestCase):
	def status(self, frequency="Monthly", valid_from="2026-01-01", valid_to=None, last=None, must_report=1):
		return reporting_status(must_report, frequency, valid_from, valid_to, last, ON)

	def test_not_required_or_unscheduled(self):
		self.assertEqual(self.status(must_report=0).status, "Not Required")
		self.assertEqual(self.status(frequency=None).status, "No Frequency Set")

	def test_overdue_counts_every_missed_due_date(self):
		# Monthly from 1 Jan, never reported: due 1 Feb ... 1 Dec = 11 outstanding
		r = self.status()
		self.assertEqual((r.status, r.outstanding, str(r.next_due)), ("Overdue", 11, "2026-02-01"))
		# Last report 15 Oct: 15 Nov missed
		r = self.status(last="2026-10-15")
		self.assertEqual((r.status, r.outstanding, str(r.next_due)), ("Overdue", 1, "2026-11-15"))

	def test_due_soon_and_up_to_date(self):
		r = self.status(last="2026-11-05")  # next due 5 Dec, 4 days away
		self.assertEqual((r.status, r.outstanding, str(r.next_due)), ("Due Soon", 0, "2026-12-05"))
		r = self.status(last="2026-11-20")  # next due 20 Dec
		self.assertEqual((r.status, str(r.next_due)), ("Up to Date", "2026-12-20"))
		r = self.status(frequency="Weekly", last="2026-11-28")
		self.assertEqual((r.status, str(r.next_due)), ("Due Soon", "2026-12-05"))
		r = self.status(frequency="Annually", valid_from="2026-03-01")
		self.assertEqual((r.status, str(r.next_due)), ("Up to Date", "2027-03-01"))

	def test_stops_at_valid_to(self):
		# Expired 31 Mar: only Feb and Mar dues count, and nothing is upcoming
		r = self.status(valid_to="2026-03-31")
		self.assertEqual((r.status, r.outstanding), ("Overdue", 2))
		r = self.status(valid_to="2026-03-31", last="2026-03-15")
		self.assertEqual((r.status, r.next_due), ("Up to Date", None))


class IntegrationTestDashboardData(UnitTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_rows_for_a_real_appointee(self):
		frappe.set_user("Administrator")
		employee = frappe.db.get_value("Employee", {"status": "Active"}, ["name", "company"], as_dict=True)

		def submitted(values):
			doc = frappe.get_doc(values).insert(ignore_permissions=True)
			doc.submit()
			return doc

		statute = submitted(
			{"doctype": "Safety Statute", "short_title": "Test Dashboard Act", "abbreviation": "TDA", "act_no": 98, "year": 1998}
		)
		reference = submitted({"doctype": "Safety Statutory Reference", "statute": statute.name, "section": "7"})
		appointment = submitted(
			{
				"doctype": "Safety Legal Appointment",
				"appointment_type": "Safety Statutory Reference",
				"appointment_reference": reference.name,
				"common_name": "Test Dashboard Appointment",
				"must_report": 1,
				"is_temp": 1,
			}
		)
		appointee = submitted(
			{
				"doctype": "Safety Legal Appointee",
				"employee": employee.name,
				"legal_appointments_carried": [
					{
						"legal_appointment": appointment.name,
						"valid_from": add_months(today(), -3),
						"valid_to": add_days(today(), 10),
						"reporting_freq": "Monthly",
					}
				],
			}
		)

		data = get_dashboard_data(company=employee.company)
		(row,) = [r for r in data["rows"] if r["appointee"] == appointee.name]
		self.assertEqual(row["legal_appointment"], appointment.name)
		self.assertEqual(row["appointment_status"], "Expiring")
		self.assertEqual(row["days_left"], 10)
		self.assertEqual((row["reporting_status"], row["outstanding"]), ("Overdue", 3))
		self.assertEqual((row["reports_submitted"], row["reports_draft"]), (0, 0))
		self.assertTrue(data["can_report_for_all"])
