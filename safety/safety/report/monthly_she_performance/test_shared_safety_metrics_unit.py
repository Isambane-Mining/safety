"""Regression tests for centralized Safety reporting."""

import unittest
from unittest.mock import patch

import frappe
import frappe.utils.data

from safety.safety.report.monthly_she_performance import (
    monthly_she_performance as she,
)

from safety.safety.report.site_safe_days import (
    site_safe_days as safe,
)


class TestSharedSafetyMetrics(unittest.TestCase):

    def setUp(self):
        self.sites = ["Gwab", "Klipfontein"]

        self.incidents = [
            frappe._dict(
                name="TEST-LTI-1",
                site="Gwab",
                datetime_incident="2026-01-10 10:00:00",
                docstatus=0,
            ),
            frappe._dict(
                name="TEST-LTI-2",
                site="Klipfontein",
                datetime_incident="2026-02-10 10:00:00",
                docstatus=1,
            ),
        ]

        self.types = {
            row.name: {"Lost Time Injury (LTI)"}
            for row in self.incidents
        }

        self.hours = {
            "Gwab": {
                (2026, 1): 100000,
                (2026, 2): 150000,
            },
            "Klipfontein": {
                (2026, 1): 200000,
                (2026, 2): 50000,
            },
        }

        self.draft_hours = {
            "Gwab": set(),
            "Klipfontein": set(),
        }

        patches = [
            patch.object(
                frappe.utils.data,
                "get_system_timezone",
                return_value="Africa/Johannesburg",
            ),
            patch.object(
                safe,
                "resolve_safety_dashboard_sites",
                return_value=self.sites,
            ),
            patch.object(
                she,
                "fetch_incidents",
                return_value=(self.incidents, self.types),
            ),
            patch.object(
                she,
                "fetch_verified_monthly_data",
                side_effect=self.fetch_hours,
            ),
            patch.object(
                she,
                "get_draft_hours_months",
                side_effect=self.fetch_draft_months,
            ),
        ]

        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def fetch_hours(self, sites, start_date, end_date):
        complete = {}

        for month in range(1, end_date.month + 1):
            key = (end_date.year, month)

            values = [
                self.hours[site].get(key)
                for site in sites
            ]

            complete[key] = (
                sum(values)
                if all(v is not None for v in values)
                else None
            )

        return complete, {}, complete

    def fetch_draft_months(
        self, sites, start_date, end_date
    ):
        return {
            key
            for site in sites
            for key in self.draft_hours[site]
            if (
                (start_date.year, start_date.month)
                <= key
                <= (end_date.year, end_date.month)
            )
        }

    def metrics(self, cutoff="2026-02-28"):
        return she.get_monthly_safety_metrics(
            self.sites,
            cutoff,
        )

    def test_individual_monthly_ltifr(self):
        result = self.metrics()

        self.assertEqual(
            result["by_site"]["Gwab"]["2026-01"][
                "monthly_ltifr"
            ],
            10.0,
        )

    def test_individual_ytd_ltifr(self):
        result = self.metrics()

        self.assertEqual(
            result["by_site"]["Gwab"]["2026-02"][
                "ytd_ltifr"
            ],
            4.0,
        )

    def test_combined_monthly_ltifr(self):
        result = self.metrics()

        self.assertEqual(
            result["combined"]["2026-01"][
                "monthly_ltifr"
            ],
            3.33,
        )

        self.assertEqual(
            result["combined"]["2026-02"][
                "monthly_ltifr"
            ],
            5.0,
        )

    def test_combined_ytd_ltifr(self):
        self.assertEqual(
            self.metrics()["combined"]["2026-02"][
                "ytd_ltifr"
            ],
            4.0,
        )

    def test_missing_site_hours_blocks_combined_rate(self):
        self.hours["Klipfontein"][(2026, 2)] = None

        row = self.metrics()["combined"]["2026-02"]

        self.assertIsNone(row["monthly_ltifr"])
        self.assertIsNone(row["ytd_ltifr"])

    def test_missing_hours_do_not_remove_incidents(self):
        self.hours["Klipfontein"][(2026, 2)] = None

        self.assertEqual(
            self.metrics()["combined"]["2026-02"]["lti"],
            1,
        )

    def test_incomplete_month_rate_unavailable(self):
        row = self.metrics(
            "2026-02-15"
        )["combined"]["2026-02"]

        self.assertIsNone(row["monthly_ltifr"])
        self.assertIsNone(row["ytd_ltifr"])
        self.assertFalse(row["monthly_provisional"])
        self.assertFalse(row["ytd_provisional"])

    def test_draft_lti_marks_monthly_rate_provisional(self):
        row = self.metrics()["combined"]["2026-01"]

        self.assertTrue(row["monthly_provisional"])
        self.assertTrue(row["ytd_provisional"])

    def test_draft_lti_provisional_carries_forward(self):
        row = self.metrics()["combined"]["2026-02"]

        self.assertFalse(row["monthly_provisional"])
        self.assertTrue(row["ytd_provisional"])

    def test_draft_hours_mark_rate_provisional(self):
        self.incidents[0].docstatus = 1
        self.draft_hours["Gwab"].add((2026, 1))

        row = self.metrics()["combined"]["2026-01"]

        self.assertTrue(row["monthly_provisional"])
        self.assertTrue(row["ytd_provisional"])

    def test_draft_hours_provisional_carries_forward(self):
        self.incidents[0].docstatus = 1
        self.draft_hours["Gwab"].add((2026, 1))

        row = self.metrics()["combined"]["2026-02"]

        self.assertFalse(row["monthly_provisional"])
        self.assertTrue(row["ytd_provisional"])

    def test_submitted_lti_without_draft_hours(self):
        self.incidents[0].docstatus = 1

        row = self.metrics()["combined"]["2026-02"]

        self.assertEqual(row["ytd_ltifr"], 4.0)
        self.assertFalse(row["monthly_provisional"])
        self.assertFalse(row["ytd_provisional"])

    def test_missing_hours_not_labelled_provisional(self):
        self.hours["Gwab"][(2026, 1)] = None
        self.draft_hours["Gwab"].add((2026, 1))

        row = self.metrics()["combined"]["2026-01"]

        self.assertIsNone(row["monthly_ltifr"])
        self.assertIsNone(row["ytd_ltifr"])
        self.assertFalse(row["monthly_provisional"])
        self.assertFalse(row["ytd_provisional"])

    def test_draft_hours_do_not_change_numeric_rate(self):
        before = self.metrics()["combined"]["2026-02"]

        self.draft_hours["Gwab"].add((2026, 2))

        after = self.metrics()["combined"]["2026-02"]

        self.assertEqual(
            before["monthly_ltifr"],
            after["monthly_ltifr"],
        )

        self.assertEqual(
            before["ytd_ltifr"],
            after["ytd_ltifr"],
        )

        self.assertTrue(after["monthly_provisional"])


if __name__ == "__main__":
    unittest.main()
