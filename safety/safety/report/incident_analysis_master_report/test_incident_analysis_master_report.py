from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

import frappe

from safety.safety.report.incident_analysis_master_report import incident_analysis_master_report as report


class TestIncidentAnalysisMasterReport(TestCase):
	def setUp(self):
		self.categories = ['Abrasion', 'Laceration', 'Sprain/Strain']
		self.filters = {'from_date': '2026-01-01', 'to_date': '2026-12-31'}
		self.rows = [dict(name='INC-1', datetime_incident=datetime(2026, 2, 3), shift='Day 1')]
		self.patches = [
			patch.object(report, 'get_tms_link_info', return_value=('Injury Detail', 'injury', 'Injury Nature')),
			patch.object(report.frappe, 'get_all', side_effect=self.get_all),
		]
		for mock in self.patches:
			mock.start()
			self.addCleanup(mock.stop)

	def get_all(self, doctype, **kwargs):
		if doctype == 'Injury Nature':
			return [dict(name=name) for name in self.categories]
		if doctype == 'Injury Detail':
			return [dict(parent='INC-1', injury='Laceration')]
		self.fail(f'Unexpected query: {doctype}')

	def execute_with(self, parents, specialist_names=None, **filters):
		with patch.object(report, 'get_parent_rows', return_value=parents), patch.object(
			report, 'apply_specialist_filters',
			side_effect=lambda names, filters: names if specialist_names is None else specialist_names,
		):
			return report.execute(dict(self.filters, **filters))

	def assert_categories(self, data, totals):
		self.assertEqual([row['label'] for row in data[:-1]], self.categories)
		self.assertEqual([row['total'] for row in data[:-1]], totals)
		self.assertEqual(data[-1]['total'], sum(totals))

	def test_empty_date_range_retains_all_categories(self):
		self.assert_categories(self.execute_with([])[1], [0, 0, 0])

	def test_empty_specialist_filter_retains_all_categories(self):
		self.assert_categories(self.execute_with(self.rows, set())[1], [0, 0, 0])

	def test_counts_and_zero_categories_in_every_layout(self):
		for layout in ['Summary', 'Monthly', 'Yearly', 'Matrix']:
			with self.subTest(layout=layout):
				result = self.execute_with(self.rows, layout=layout)
				self.assert_categories(result[1], [0, 1, 0])
				if layout in ('Monthly', 'Matrix'):
					self.assertEqual(result[1][1]['feb'], 1)
				if layout in ('Yearly', 'Matrix'):
					self.assertEqual(result[1][1]['y2026'], 1)

	def test_unwanted_summary_cards_are_absent(self):
		self.assertFalse(self.execute_with(self.rows)[4])

	def test_reversed_dates_remain_invalid(self):
		with self.assertRaises(frappe.ValidationError):
			report.normalize_filters({'from_date': '2026-12-31', 'to_date': '2026-01-01'})
