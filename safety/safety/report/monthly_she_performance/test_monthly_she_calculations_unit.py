"""Regression tests for shared Monthly SHE calculations."""

import unittest

from safety.safety.report.monthly_she_performance import (
    monthly_she_performance as she,
)


class TestSharedSHECalculations(unittest.TestCase):

    def setUp(self):
        self.lti_sets = {
            ((2025, 12), "Draft"): {"OLD"},
            ((2026, 1), "Draft"): {"LTI-1"},
            ((2026, 2), "Submitted"): {"LTI-2"},
            ((2026, 2), "Cancelled"): {"CANCELLED"},
        }

        self.hours = {
            (2026, 1): 100000,
            (2026, 2): 150000,
        }

    def test_monthly_incident_count(self):
        self.assertEqual(
            she.combined_incident_count(
                self.lti_sets, 2026, 1
            ),
            1,
        )

    def test_cancelled_incidents_excluded(self):
        self.assertEqual(
            she.combined_incident_count(
                self.lti_sets, 2026, 2
            ),
            1,
        )

    def test_ytd_incident_count(self):
        self.assertEqual(
            she.ytd_incident_count(
                self.lti_sets, 2026, 2
            ),
            2,
        )

    def test_ytd_resets_in_january(self):
        self.assertEqual(
            she.ytd_incident_count(
                self.lti_sets, 2026, 1
            ),
            1,
        )

    def test_nonzero_ltifr(self):
        self.assertEqual(
            she.calculate_ytd_ltifr(
                self.lti_sets, self.hours, 2026, 2
            ),
            8.0,
        )

    def test_missing_hours_do_not_produce_rate(self):
        self.assertIsNone(
            she.calculate_ytd_ltifr(
                self.lti_sets,
                {(2026, 1): 100000},
                2026,
                2,
            )
        )

    def test_zero_hours_do_not_produce_rate(self):
        self.assertIsNone(
            she.calculate_ytd_ltifr(
                self.lti_sets,
                {(2026, 1): 0},
                2026,
                1,
            )
        )

    def test_zero_incidents_with_hours(self):
        self.assertEqual(
            she.calculate_ytd_ltifr(
                {}, self.hours, 2026, 2
            ),
            0.0,
        )

    def test_combined_category_count(self):
        categories = {
            ((2026, 1), "Medical Treatment", "Draft"): {
                "MTC-1"
            },
            ((2026, 1), "Medical Treatment", "Submitted"): {
                "MTC-2"
            },
        }

        self.assertEqual(
            she.combined_category_count(
                categories, "Medical Treatment", 2026, 1
            ),
            2,
        )

    def test_missing_category_returns_zero(self):
        self.assertEqual(
            she.combined_category_count(
                {}, "Fatality", 2026, 1
            ),
            0,
        )

    def test_incident_name_deduplication(self):
        incidents = {
            ((2026, 1), "Draft"): set([
                "LTI-1",
                "LTI-1",
            ]),
        }

        self.assertEqual(
            she.combined_incident_count(
                incidents, 2026, 1
            ),
            1,
        )

    def test_rate_rounding(self):
        self.assertEqual(
            she.calculate_rate(1, 300000),
            3.33,
        )


if __name__ == "__main__":
    unittest.main()
