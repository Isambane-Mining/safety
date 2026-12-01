# Copyright (c) 2026, BuFf0k and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import add_days, add_months, getdate, today

from safety.controllers import legal_appointment_reminders as reminders

ON = getdate("2026-12-01")


def row(employee="E1", appointment_status="Active", reporting_status="Up to Date", **values):
	return {
		"appointee": f"A-{employee}",
		"employee": employee,
		"employee_name": f"Name {employee}",
		"legal_appointment": "Mine Manager (MHSA s 3(1))",
		"appointment_status": appointment_status,
		"reporting_status": reporting_status,
		"valid_to": None,
		"days_left": None,
		"next_due": "2026-11-15",
		"outstanding": 1,
		**values,
	}


class UnitTestReminderItems(UnitTestCase):
	def test_what_gets_a_reminder(self):
		items = reminders.reminder_items(
			[
				row("E1"),  # nothing to say
				row("E2", reporting_status="Due Soon"),
				row("E3", reporting_status="Overdue", appointment_status="Expiring", valid_to="2026-12-20", days_left=19),
				row("E4", appointment_status="Expired", valid_to="2026-11-28"),  # 3 days ago
				row("E5", appointment_status="Expired", valid_to="2026-11-01", reporting_status="Overdue"),  # long gone
				row("E6", reporting_status="Not Required", appointment_status="Not Yet Valid"),
			],
			ON,
		)
		self.assertEqual(
			[(i.employee, i.kind, i.status) for i in items],
			[("E3", "report", "Overdue"), ("E4", "appointment", "Expired"), ("E2", "report", "Due Soon"), ("E3", "appointment", "Expiring")],
		)

	def test_digests(self):
		items = reminders.reminder_items(
			[row("E1", reporting_status="Overdue"), row("E2", reporting_status="Due Soon"), row("E3", reporting_status="Overdue")],
			ON,
		)
		emails = {"E1": "e1@example.com", "E2": "boss@example.com", "E3": None}
		with patch.object(reminders, "_get_employee_email", side_effect=emails.get):
			out = reminders.digests(items, {"boss@example.com"})
		self.assertEqual(len(out["boss@example.com"]), 3)  # a manager gets everything, once
		self.assertEqual([i.employee for i in out["e1@example.com"]], ["E1"])
		self.assertEqual(set(out), {"boss@example.com", "e1@example.com"})  # E3 has no email

	def test_subject_and_message(self):
		items = reminders.reminder_items(
			[row("E1", reporting_status="Overdue"), row("E2", appointment_status="Expiring", valid_to="2026-12-20", days_left=19)],
			ON,
		)
		self.assertEqual(
			reminders.digest_subject(items),
			"Legal Appointments: 1 statutory report(s) overdue, 1 appointment(s) expiring",
		)
		own = reminders.digest_message(items, for_manager=False)
		self.assertNotIn("Name E1", own)  # no appointee column in their own digest
		self.assertIn("1 statutory report(s) outstanding", own)
		self.assertIn("Name E1", reminders.digest_message(items, for_manager=True))


class IntegrationTestDailyReminders(UnitTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_send_daily_reminders(self):
		frappe.set_user("Administrator")
		employee = frappe.db.get_value("Employee", {"status": "Active"}, "name")

		def submitted(values):
			doc = frappe.get_doc(values).insert(ignore_permissions=True)
			doc.submit()
			return doc

		statute = submitted(
			{"doctype": "Safety Statute", "short_title": "Test Reminder Act", "abbreviation": "TRA", "act_no": 97, "year": 1997}
		)
		reference = submitted({"doctype": "Safety Statutory Reference", "statute": statute.name, "section": "4"})
		appointment = submitted(
			{
				"doctype": "Safety Legal Appointment",
				"appointment_type": "Safety Statutory Reference",
				"appointment_reference": reference.name,
				"common_name": "Test Reminder Appointment",
				"must_report": 1,
				"is_temp": 1,
			}
		)
		submitted(
			{
				"doctype": "Safety Legal Appointee",
				"employee": employee,
				"legal_appointments_carried": [
					{
						"legal_appointment": appointment.name,
						"valid_from": add_months(today(), -2),
						"valid_to": add_days(today(), 5),
						"reporting_freq": "Monthly",
					}
				],
			}
		)

		with (
			patch.object(reminders, "_get_employee_email", return_value="appointee@example.com"),
			patch.object(reminders, "safety_manager_emails", return_value={"manager@example.com"}),
			patch.object(reminders.frappe, "sendmail") as sendmail,
		):
			reminders.send_daily_reminders()

		sent = {call.kwargs["recipients"][0]: call.kwargs for call in sendmail.call_args_list}
		self.assertEqual(set(sent), {"appointee@example.com", "manager@example.com"})
		for mail in sent.values():
			self.assertIn("statutory report(s) overdue", mail["subject"])
			self.assertIn("appointment(s) expiring", mail["subject"])
			self.assertIn(appointment.name, mail["message"])
