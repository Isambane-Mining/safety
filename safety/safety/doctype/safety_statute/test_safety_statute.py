# Copyright (c) 2026, BuFf0k and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import getdate, nowdate

from safety.safety.doctype.safety_statute.safety_statute import statute_name

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = []


def statute(**values):
	return frappe.get_doc({"doctype": "Safety Statute", "short_title": "Mine Health and Safety Act", "act_no": 29, "year": 1996, **values})


class UnitTestSafetyStatute(UnitTestCase):
	def test_name(self):
		self.assertEqual(statute_name(" Mine Health and Safety Act ", 29, 1996), "Mine Health and Safety Act, No 29 of 1996")
		doc = statute(short_title="  Labour Relations Act ", act_no=66, year=1995)
		with patch.object(frappe.db, "exists", return_value=False):
			doc.autoname()
		self.assertEqual(doc.name, "Labour Relations Act, No 66 of 1995")
		self.assertEqual(doc.short_title, "Labour Relations Act")

	def test_duplicate_name_is_refused(self):
		with patch.object(frappe.db, "exists", return_value=True), self.assertRaises(frappe.ValidationError):
			statute().autoname()

	def test_year_must_be_a_past_four_digit_year(self):
		this_year = getdate(nowdate()).year
		for year in (1902, 1995, this_year):
			statute(year=year).validate_year()
		for year in (0, 96, 999, 19960, this_year + 1):
			with self.assertRaises(frappe.ValidationError, msg=year):
				statute(year=year).validate_year()
