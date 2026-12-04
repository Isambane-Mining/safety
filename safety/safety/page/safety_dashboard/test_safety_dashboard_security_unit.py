"""Security regression tests for centralized Safety Dashboard."""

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

from safety.safety.page.safety_dashboard import (
    safety_dashboard as dashboard,
)


class TestSafetyDashboardSecurity(unittest.TestCase):

    def setUp(self):
        def raise_error(
            message,
            exc=frappe.ValidationError,
            **kwargs
        ):
            raise exc(message)

        patches = [
            patch.object(
                frappe.utils.data,
                "get_system_timezone",
                return_value="Africa/Johannesburg",
            ),
            patch.object(
                frappe,
                "throw",
                side_effect=raise_error,
            ),
            patch.object(
                frappe,
                "_",
                side_effect=lambda message, *a, **kw: message,
            ),
            patch.object(
                she,
                "_",
                side_effect=lambda message, *a, **kw: message,
            ),
        ]

        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_denied_user_cannot_fetch_snapshot(self):
        with patch.object(
            safe,
            "resolve_safety_dashboard_sites",
            side_effect=frappe.PermissionError("Denied"),
        ), patch.object(
            dashboard,
            "get_filtered_snapshot",
        ) as snapshot, patch.object(
            she,
            "get_monthly_safety_metrics",
        ) as metrics:

            with self.assertRaises(frappe.PermissionError):
                dashboard.get_she_dashboard_snapshot({
                    "site": ["Gwab"],
                    "to_date": "2026-06-30",
                })

            snapshot.assert_not_called()
            metrics.assert_not_called()

    def test_unexpected_snapshot_site_is_rejected(self):
        with patch.object(
            safe,
            "resolve_safety_dashboard_sites",
            return_value=["Gwab"],
        ), patch.object(
            dashboard,
            "get_filtered_snapshot",
            return_value={
                "rows": {"Klipfontein": {}},
            },
        ), patch.object(
            she,
            "get_monthly_safety_metrics",
        ) as metrics:

            with self.assertRaises(frappe.PermissionError):
                dashboard.get_she_dashboard_snapshot({
                    "site": ["Gwab"],
                    "to_date": "2026-06-30",
                })

            metrics.assert_not_called()

    def test_shared_metrics_reject_unauthorized_site(self):
        with patch.object(
            safe,
            "resolve_safety_dashboard_sites",
            return_value=["Gwab"],
        ), patch.object(
            she,
            "fetch_incidents",
        ) as incidents:

            with self.assertRaises(frappe.PermissionError):
                she.get_monthly_safety_metrics(
                    ["Klipfontein"],
                    "2026-06-30",
                )

            incidents.assert_not_called()

    def test_excel_propagates_permission_denial(self):
        with patch.object(
            frappe.permissions,
            "can_export",
            return_value=True,
        ), patch.object(
            dashboard,
            "get_she_dashboard_snapshot",
            side_effect=frappe.PermissionError("Denied"),
        ), patch.object(
            dashboard,
            "make_xlsx",
        ) as export:

            with self.assertRaises(frappe.PermissionError):
                dashboard.download_snapshot_xlsx({
                    "site": ["Gwab"],
                })

            export.assert_not_called()

    def test_shared_metrics_not_publicly_exposed(self):
        self.assertNotIn(
            she.get_monthly_safety_metrics,
            frappe.whitelisted,
        )

    def test_future_date_rejected(self):
        with patch.object(
            dashboard,
            "get_filtered_snapshot",
        ) as snapshot:

            with self.assertRaises(frappe.ValidationError):
                dashboard.get_she_dashboard_snapshot({
                    "to_date": "2099-12-31",
                })

            snapshot.assert_not_called()



    def test_export_denied_before_snapshot_query(self):
        with patch.object(
            frappe.permissions,
            "can_export",
            side_effect=frappe.PermissionError("Denied"),
        ) as permission, patch.object(
            dashboard,
            "get_she_dashboard_snapshot",
        ) as snapshot, patch.object(
            dashboard,
            "make_xlsx",
        ) as export:

            with self.assertRaises(frappe.PermissionError):
                dashboard.download_snapshot_xlsx({})

            permission.assert_called_once_with(
                "Incident Report",
                raise_exception=True,
            )

            snapshot.assert_not_called()
            export.assert_not_called()

    def test_legacy_snapshot_propagates_site_denial(self):
        with patch.object(
            safe,
            "resolve_safety_dashboard_sites",
            side_effect=frappe.PermissionError("Denied"),
        ), patch.object(
            safe,
            "execute",
        ) as execute:

            with self.assertRaises(frappe.PermissionError):
                safe.get_today_snapshot({
                    "site": ["Klipfontein"],
                })

            execute.assert_not_called()

    def test_legacy_snapshot_reuses_protected_endpoint(self):
        with patch.object(
            safe,
            "get_filtered_snapshot",
            return_value={"rows": {}},
        ) as snapshot:

            result = safe.get_today_snapshot({
                "site": ["Gwab"],
                "operation": "Mining",
            })

            self.assertEqual(result, {"rows": {}})

            snapshot.assert_called_once()

            filters = snapshot.call_args.args[0]

            self.assertEqual(filters["site"], ["Gwab"])
            self.assertEqual(filters["operation"], "Mining")
            self.assertEqual(
                filters["to_date"],
                safe.getdate().strftime("%Y-%m-%d"),
            )

    def test_legacy_snapshot_rejects_invalid_filters(self):
        with patch.object(
            safe,
            "get_filtered_snapshot",
        ) as snapshot:

            with self.assertRaises(frappe.ValidationError):
                safe.get_today_snapshot(["Gwab"])

            snapshot.assert_not_called()

    def test_legacy_snapshot_does_not_mutate_input(self):
        filters = {
            "site": ["Gwab"],
            "to_date": "2026-01-01",
        }

        with patch.object(
            safe,
            "get_filtered_snapshot",
            return_value={},
        ):
            safe.get_today_snapshot(filters)

        self.assertEqual(
            filters["to_date"],
            "2026-01-01",
        )

    def test_empty_authorized_scope_never_executes_report(self):
        with patch.object(
            safe,
            "resolve_safety_dashboard_sites",
            return_value=[],
        ), patch.object(
            safe,
            "execute",
        ) as execute:

            result = safe.get_filtered_snapshot({
                "operation": "Workshop",
                "to_date": "2026-06-30",
            })

            self.assertEqual(result["rows"], {})
            self.assertEqual(result["sites"], [])
            self.assertEqual(result["complex_by_site"], {})

            execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
