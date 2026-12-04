# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import nowdate
from frappe.utils.xlsxutils import make_xlsx

from safety.safety.report.site_safe_days.site_safe_days import get_filtered_snapshot



@frappe.whitelist()
def get_she_dashboard_snapshot(filters=None):
    """Return authorized Safe Days and shared SHE metrics."""
    import calendar

    from frappe.utils import getdate
    from safety.safety.report.monthly_she_performance import (
        monthly_she_performance as she,
    )
    from safety.safety.report.site_safe_days.site_safe_days import (
        resolve_safety_dashboard_sites,
        get_site_start_config,
    )

    if isinstance(filters, str):
        filters = frappe.parse_json(filters)

    filters = dict(filters or {})

    end_date = getdate(
        filters.get("to_date") or getdate()
    )

    if end_date > getdate():
        frappe.throw("End Date cannot be in the future.")

    sites = resolve_safety_dashboard_sites(
        filters.get("site"),
        filters.get("operation"),
    )

    snapshot = get_filtered_snapshot(filters)

    rows = snapshot.get("rows") or {}

    authorized = set(sites)

    if any(
        site not in authorized
        for site in rows
        if site != "Company"
    ):
        frappe.throw(
            "Unexpected Safety site in snapshot.",
            frappe.PermissionError,
        )

    metrics = she.get_monthly_safety_metrics(
        sites, end_date
    )

    months = [
        f"{end_date.year}-{month:02d}"
        for month in range(1, end_date.month + 1)
    ]

    current_month = months[-1]

    for site, row in rows.items():
        values = (
            metrics["combined"]
            if site == "Company"
            else metrics["by_site"].get(site, {})
        )

        current = values.get(current_month, {})

        row["ltifr"] = current.get("ytd_ltifr")

        row["ltifr_provisional"] = bool(
            current.get("ytd_provisional")
        )

    cfg = get_site_start_config()

    snapshot["she_metrics"] = {
        "months": months,
        "labels": [
            calendar.month_abbr[int(month[-2:])]
            for month in months
        ],
        "by_site": {
            site: {
                month: value["lti"]
                for month, value in values.items()
            }
            for site, values in metrics["by_site"].items()
        },
        "ltifr_targets": {
            site: cfg.get(site, {}).get("ltifr_target")
            for site in sites
        },
        "monthly_rates": {
            site: {
                month: value["monthly_ltifr"]
                for month, value in values.items()
            }
            for site, values in metrics["by_site"].items()
        },
        "ytd_rates": {
            site: {
                month: value["ytd_ltifr"]
                for month, value in values.items()
            }
            for site, values in metrics["by_site"].items()
        },
        "monthly_provisional": {
            site: {
                month: value["monthly_provisional"]
                for month, value in values.items()
            }
            for site, values in metrics["by_site"].items()
        },
        "ytd_provisional": {
            site: {
                month: value["ytd_provisional"]
                for month, value in values.items()
            }
            for site, values in metrics["by_site"].items()
        },
        "combined_monthly_provisional": {
            month: value["monthly_provisional"]
            for month, value in metrics["combined"].items()
        },
        "combined_ytd_provisional": bool(
            metrics["combined"].get(
                current_month, {}
            ).get("ytd_provisional")
        ),
        "combined_incidents": {
            month: value["lti"]
            for month, value in metrics["combined"].items()
        },
        "combined_rates": {
            month: value["monthly_ltifr"]
            for month, value in metrics["combined"].items()
        },
        "combined_ytd": metrics["combined"].get(
            current_month, {}
        ).get("ytd_ltifr"),
    }

    snapshot["rows"] = rows

    return snapshot


@frappe.whitelist()
def download_snapshot_xlsx(filters=None):
    """Export the authorized Safety Dashboard snapshot."""

    frappe.permissions.can_export(
        "Incident Report",
        raise_exception=True,
    )

    snapshot = get_she_dashboard_snapshot(filters)

    rows = snapshot.get("rows") or {}
    complex_by_site = snapshot.get("complex_by_site") or {}
    metrics = snapshot.get("she_metrics") or {}

    reporting_date = snapshot["today"]

    authorized_sites = list(dict.fromkeys(
        snapshot.get("sites") or []
    ))

    months = metrics.get("months") or []
    current_month = months[-1] if months else None

    headers = [
        "Complex",
        "Site",
        "LTIFR Target",
        "LTIFR Actual",
        "Scratch Free Days",
        "LTI Free Days",
        "MTC Free Days",
        "FA Free Days",
        "Property Damage - TMM Free Days",
        "Reporting Date",
        "LTIFR Status",
    ]

    def row_values(complex_label, site, row):
        row = row or {}

        rate = row.get("ltifr")

        if rate is None:
            status = "Missing Data"
        elif row.get("ltifr_provisional"):
            status = "Provisional"
        else:
            status = "Calculated - no Draft inputs identified"

        return [
            complex_label,
            site,
            row.get("ltifr_target"),
            rate,
            row.get("tif_days"),
            row.get("lti_free_days"),
            row.get("mtc_days"),
            row.get("fac_days"),
            row.get("pdi_days"),
            reporting_date,
            status,
        ]

    data = [headers]

    # Preserve the existing company-row permission policy.
    if "Company" in rows:
        data.append(
            row_values(
                "Company",
                "Isambane Mining",
                rows["Company"],
            )
        )

    authorized_sites.sort(
        key=lambda site: (
            complex_by_site.get(site) or "Other",
            site,
        )
    )

    for site in authorized_sites:
        if site == "Company":
            continue

        row = dict(rows.get(site) or {})

        # Include authorized sites without Safe Days rows.
        # Never invent missing incident-free day values.
        if site not in rows:
            row["ltifr_target"] = metrics.get(
                "ltifr_targets", {}
            ).get(site)

            row["ltifr"] = metrics.get(
                "ytd_rates", {}
            ).get(site, {}).get(current_month)

            row["ltifr_provisional"] = bool(
                metrics.get(
                    "ytd_provisional", {}
                ).get(site, {}).get(current_month)
            )

        data.append(
            row_values(
                complex_by_site.get(site) or "Other",
                site,
                row,
            )
        )

    xlsx = make_xlsx(data, "Safety Dashboard")

    frappe.response["filename"] = (
        f"Safety-Dashboard-{reporting_date}.xlsx"
    )
    frappe.response["filecontent"] = xlsx.getvalue()
    frappe.response["type"] = "binary"


# SAFETY MONTHLY LTI GRAPH START
@frappe.whitelist()
def get_monthly_lti_chart(filters=None):
    """Monthly LTI counts using the existing Site Safe Days logic."""
    import calendar
    from datetime import date

    from frappe.utils import getdate

    from safety.safety.report.site_safe_days.site_safe_days import (
        fetch_incidents,
        get_site_start_config,
        parse_selected_sites,
    )

    from safety.safety.report.site_safe_days.site_safe_days import (
        resolve_safety_dashboard_sites,
    )

    if isinstance(filters, str):
        filters = frappe.parse_json(filters)

    filters = dict(filters or {})

    end_date = getdate(filters.get("to_date") or getdate())

    if end_date > getdate():
        frappe.throw("End Date cannot be in the future.")

    cfg = get_site_start_config()

    configured_sites = {
        name
        for name, value in cfg.items()
        if isinstance(value, dict)
    }

    # Incident-only sites remain separate from mining complexes.
    configured_sites.update({
        "Plot 22",
        "Plot 22 Workshop",
    })

    sites = resolve_safety_dashboard_sites(
        filters.get("site"),
        filters.get("operation"),
    )

    year = end_date.year
    start_date = date(year, 1, 1)

    months = [
        date(year, month, 1).strftime("%Y-%m")
        for month in range(1, end_date.month + 1)
    ]

    by_site = {
        site: {month: 0 for month in months}
        for site in sites
    }

    if sites:
        incidents = fetch_incidents(
            sites=sites,
            date_from=start_date,
            date_to=end_date,
        )

        for site, daily_records in incidents.items():
            for incident_date, details in daily_records.items():
                month = getdate(incident_date).strftime("%Y-%m")

                if month not in by_site[site]:
                    continue

                counts = details.get("counts") or {}

                by_site[site][month] += int(
                    counts.get("lti") or 0
                )

    return {
        "year": year,
        "end_date": end_date.strftime("%Y-%m-%d"),
        "months": months,
        "labels": [
            calendar.month_abbr[int(month[-2:])]
            for month in months
        ],
        "by_site": by_site,
        "ltifr_targets": {
            site: cfg[site].get("ltifr_target")
            if site in cfg and isinstance(cfg[site], dict)
            else None
            for site in sites
        },
        "ltifr_available": False,
    }

# SAFETY ASSIGNED SITE LTIFR HOURS V2
@frappe.whitelist()
def get_monthly_ltifr_hours(filters=None):
    """
    Monthly Total Normal Time for Safety LTIFR, using the Attendance Dashboard's default normal-hours threshold.

    Safety Manager and Safety User:
      - Require explicit User Permission -> Branch assignments.
      - May request only assigned branches.
      - Receive aggregated monthly hours only.

    Administrator is permitted for LAB administration/testing.

    Attendance Dashboard permissions are not changed.
    """
    from datetime import date

    from frappe.utils import add_days, flt, getdate

    from is_attendance.permissions import (
        responsible_branches_for_user,
    )

    from is_attendance.isambane_attendance.page.attendance_dashboard.attendance_dashboard import (
        _month_buckets,
        DEFAULT_NORMAL_HOURS_THRESHOLD,
    )

    from is_attendance.isambane_attendance.report.attendance_compliance_summary.attendance_compliance_summary import (
        _resolve_employees,
        _get_checkins_grouped,
        _classify_day,
        DEFAULT_START_TIME,
        DEFAULT_END_TIME,
    )

    from safety.safety.report.site_safe_days.site_safe_days import (
        get_site_start_config,
        parse_selected_sites,
    )

    user = frappe.session.user

    if user in (None, "", "Guest"):
        frappe.throw(
            "Login is required to view LTIFR working hours.",
            frappe.PermissionError,
        )

    user_roles = set(frappe.get_roles(user))

    safety_roles = {
        "Safety Manager",
        "Safety User",
    }

    is_administrator = user == "Administrator"

    if not is_administrator and not (
        user_roles & safety_roles
    ):
        frappe.throw(
            "You are not permitted to view Safety LTIFR hours.",
            frappe.PermissionError,
        )

    if isinstance(filters, str):
        filters = frappe.parse_json(filters)

    filters = dict(filters or {})

    end_date = getdate(
        filters.get("to_date") or getdate()
    )

    if end_date > getdate():
        frappe.throw(
            "End Date cannot be in the future."
        )

    cfg = get_site_start_config()

    configured_sites = {
        name
        for name, value in cfg.items()
        if isinstance(value, dict)
    }

    configured_sites.update({
        "Plot 20",
        "Plot 22",
        "Plot 22 Workshop",
    })

    requested = parse_selected_sites(
        filters.get("site")
    )

    invalid_sites = [
        site for site in requested
        if site not in configured_sites
    ]

    if invalid_sites:
        frappe.throw(
            "Invalid LTIFR site selection.",
            frappe.PermissionError,
        )

    if is_administrator:
        allowed_sites = configured_sites
    else:
        assignments = frappe.get_all(
            "User Permission",
            filters={
                "user": user,
                "allow": "Branch",
            },
            pluck="for_value",
        )

        assigned_branches = set(
            branch for branch in assignments
            if branch
        )

        if not assigned_branches:
            frappe.throw(
                "No Branch permissions are assigned for Safety LTIFR.",
                frappe.PermissionError,
            )

        allowed_sites = (
            configured_sites & assigned_branches
        )

        if not allowed_sites:
            frappe.throw(
                "No configured Safety sites are assigned to your account.",
                frappe.PermissionError,
            )

        # Respect additional HR branch restrictions
        # rather than silently reporting zero hours.
        hr_branches = set(
            responsible_branches_for_user(user)
        )

        if hr_branches:
            allowed_sites &= hr_branches

        if not allowed_sites:
            frappe.throw(
                "Your attendance branch restrictions do not permit access to these sites.",
                frappe.PermissionError,
            )

    if requested:
        unauthorized = [
            site for site in requested
            if site not in allowed_sites
        ]

        if unauthorized:
            frappe.throw(
                "You are not permitted to view LTIFR hours for one or more selected sites.",
                frappe.PermissionError,
            )

        sites = list(dict.fromkeys(requested))
    else:
        sites = sorted(allowed_sites)

    from safety.safety.report.site_safe_days.site_safe_days import (
        filter_safety_operation_sites,
    )

    sites = filter_safety_operation_sites(
        sites,
        filters.get("operation"),
    )

    from_date = date(end_date.year, 1, 1)

    months = _month_buckets(
        from_date,
        end_date,
    )

    result = {}

    for site in sites:
        # Same employee eligibility and branch checks
        # as the existing Attendance Dashboard.
        employees = _resolve_employees({
            "branch": site,
        })

        monthly_totals = {
            month["key"]: 0.0
            for month in months
        }

        if employees:
            checkins = _get_checkins_grouped(
                employees,
                from_date,
                end_date,
            )

            for month in months:
                key = month["key"]

                month_start = max(
                    getdate(month["start"]),
                    from_date,
                )

                month_end = min(
                    getdate(month["end"]),
                    end_date,
                )

                site_total = 0.0

                for employee in employees:
                    employee_total = 0.0
                    day = month_start

                    while day <= month_end:
                        classification = _classify_day(
                            checkins.get(
                                (employee, day), []
                            ),
                            DEFAULT_START_TIME,
                            DEFAULT_END_TIME,
                            0,
                        )

                        employee_total += flt(
                            classification.get(
                                "hours_worked"
                            )
                        )

                        day = add_days(day, 1)

                    # Match Attendance Dashboard rounding:
                    # employee/month before site aggregation.
                    # Match Attendance Dashboard Total Normal Time.
                    # Round per employee/month, then apply its
                    # configured default normal-hours threshold.
                    rounded_hours = round(employee_total, 2)

                    site_total += min(
                        rounded_hours,
                        flt(DEFAULT_NORMAL_HOURS_THRESHOLD),
                    )

                monthly_totals[key] = round(
                    site_total, 2
                )

        result[site] = monthly_totals

    return {
        "end_date": end_date.isoformat(),
        "hours_by_site": result,
        "source": "is_attendance Attendance Dashboard calculation logic",
        "hours_method": "total_normal_time",
        "access_scope": "assigned_sites",
    }
# END SAFETY ASSIGNED SITE LTIFR HOURS V2

# SAFETY MONTHLY LTI GRAPH END
