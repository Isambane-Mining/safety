import io
import re
from collections import defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import getdate
from frappe.desk.query_report import (
    _export_query,
    get_report_doc,
)
from frappe.desk.utils import provide_binary_file
from openpyxl import load_workbook
from openpyxl.styles import (
    Alignment,
    Border,
    Font,
    PatternFill,
    Side,
)


# ---------------------------------------------------------
# REPORT CONFIGURATION
# ---------------------------------------------------------

CATEGORY_TYPES = {
    "LTI": {
        "Lost Time Injury (LTI)",
    },
    "First Aid Case": {
        "FA",
        "First Aid Case (FAC)",
    },
    "Medical Treatment": {
        "Medical Treatment Case (MTC)",
    },
    "TMM Incidents": {
        "Trackless Mobile Machinery (TMM)",
    },
    "Property Damage": {
        "Property Damage",
    },
    # MONTHLY SHE FOG CLASSIFICATION V1
    "FOG": {
        "Fall of Ground (FOG)",
    },
    # MONTHLY SHE SEPARATE INJURY CATEGORIES V1
    "Fatality": {
        "FATAL",
        "Fatality",
    },
    "NIHL": {
        "NIHL",
    },
    "Occupational Disease": {
        "Ocuupational Disease",
        "Occupational Disease",
    },
}

INJURY_TYPES = {
    "Lost Time Injury (LTI)",
    "FA",
    "First Aid Case (FAC)",
    "Medical Treatment Case (MTC)",
}

LTI_TYPES = {
    "Lost Time Injury (LTI)",
}

PDI_TYPES = {
    "Trackless Mobile Machinery (TMM)",
    "Property Damage",
}

STATUS_NAMES = {
    0: "Draft",
    1: "Submitted",
}


# ---------------------------------------------------------
# MONTH HELPERS
# ---------------------------------------------------------

def shift_month(year, month, offset):
    index = year * 12 + month - 1 + offset
    return index // 12, index % 12 + 1


def month_field(year, month):
    return f"m_{year}_{month:02d}"


def get_months(from_year, to_year):
    return [
        (year, month)
        for year in range(from_year, to_year + 1)
        for month in range(1, 13)
    ]


def get_rolling_months(year, month):
    return [
        shift_month(year, month, offset)
        for offset in range(-11, 1)
    ]


def complete_sum(values):
    if not values or any(value is None for value in values):
        return None

    return round(sum(values), 2)


def calculate_rate(count, hours):
    if hours is None or hours <= 0:
        return None

    return round((count * 1000000) / hours, 2)


# ---------------------------------------------------------
# SITE AUTHORIZATION
# ---------------------------------------------------------

def resolve_report_sites(filters):
    operation = (
        filters.get("operation")
        or "Mining and Workshop"
    )

    if operation not in (
        "Mining",
        "Workshop",
        "Mining and Workshop",
    ):
        frappe.throw(_("Invalid operation selected."))

    selected_site = filters.get("site")

    requested = (
        [selected_site]
        if selected_site
        else None
    )

    from safety.safety.report.site_safe_days.site_safe_days import (
        resolve_safety_dashboard_sites,
    )

    sites = resolve_safety_dashboard_sites(
        requested=requested,
        operation=operation,
    )

    if not sites:
        frappe.throw(
            _("No authorized sites are available for this report.")
        )

    if selected_site and selected_site not in sites:
        frappe.throw(
            _("You are not authorized to report on this site."),
            frappe.PermissionError,
        )

    return sorted(set(sites))


# ---------------------------------------------------------
# REPORT FILTER VALIDATION
# ---------------------------------------------------------

def normalize_filters(filters):
    filters = frappe._dict(filters or {})

    try:
        from_year = int(filters.get("from_year") or 2025)
        to_year = int(filters.get("to_year") or 2026)
    except (TypeError, ValueError):
        frappe.throw(_("Enter valid reporting years."))

    if from_year < 2000 or to_year > 2100:
        frappe.throw(_("Reporting years must be between 2000 and 2100."))

    if from_year > to_year:
        frappe.throw(_("From Year cannot be after To Year."))

    if to_year - from_year > 9:
        frappe.throw(_("Maximum reporting range is 10 years."))

    filters.from_year = from_year
    filters.to_year = to_year

    return filters


# ---------------------------------------------------------
# INCIDENT DATA
# ---------------------------------------------------------

def fetch_incidents(sites, start_date, end_date):
    start_datetime = f"{start_date} 00:00:00"
    end_datetime = f"{end_date} 23:59:59"

    incidents = frappe.get_all(
        "Incident Report",
        filters={
            "site": ["in", sites],
            "datetime_incident": [
                "between",
                [start_datetime, end_datetime],
            ],
            "docstatus": ["in", [0, 1]],
        },
        fields=[
            "name",
            "site",
            "datetime_incident",
            "docstatus",
        ],
        limit_page_length=0,
    )

    names = [row.name for row in incidents]

    types_by_parent = defaultdict(set)

    if names:
        children = frappe.get_all(
            "Classify Type of Incident",
            filters={
                "parent": ["in", names],
                "parenttype": "Incident Report",
                "parentfield": "select_type_of_incident",
            },
            fields=[
                "parent",
                "type_of_incident",
            ],
            limit_page_length=0,
        )

        for child in children:
            if child.type_of_incident:
                types_by_parent[child.parent].add(
                    child.type_of_incident.strip()
                )

    return incidents, types_by_parent


def aggregate_incidents(incidents, types_by_parent):
    category_sets = defaultdict(set)
    injury_sets = defaultdict(set)
    lti_sets = defaultdict(set)
    pdi_sets = defaultdict(set)
    status_incident_sets = defaultdict(set)

    for incident in incidents:
        incident_name = incident.name

        types = types_by_parent.get(
            incident_name,
            set(),
        )

        status = STATUS_NAMES.get(
            int(incident.docstatus),
        )

        if not status:
            continue

        incident_date = getdate(
            incident.datetime_incident
        )

        month_key = (
            incident_date.year,
            incident_date.month,
        )

        status_incident_sets[status].add(
            incident_name
        )

        for category, accepted_types in CATEGORY_TYPES.items():
            if types.intersection(accepted_types):
                category_sets[
                    (month_key, category, status)
                ].add(incident_name)

        if types.intersection(INJURY_TYPES):
            injury_sets[
                (month_key, status)
            ].add(incident_name)

        if types.intersection(LTI_TYPES):
            lti_sets[
                (month_key, status)
            ].add(incident_name)

        if types.intersection(PDI_TYPES):
            pdi_sets[
                (month_key, status)
            ].add(incident_name)

    return (
        category_sets,
        injury_sets,
        lti_sets,
        pdi_sets,
        status_incident_sets,
    )


# ---------------------------------------------------------
# VERIFIED MONTHLY SHE DATA
# ---------------------------------------------------------


def get_draft_hours_months(sites, start_date, end_date):
    """Return months containing recorded Draft working hours."""
    if not sites:
        return set()

    records = frappe.get_all(
        "Monthly SHE Data",
        filters={
            "site": ["in", sites],
            "reporting_month": [
                "between",
                [start_date, end_date],
            ],
            "verification_status": "Draft",
            "hours_recorded": 1,
        },
        fields=["reporting_month"],
        limit_page_length=0,
    )

    return {
        (
            getdate(row.reporting_month).year,
            getdate(row.reporting_month).month,
        )
        for row in records
    }


def fetch_verified_monthly_data(
    sites,
    start_date,
    end_date,
):
    records = frappe.get_all(
        "Monthly SHE Data",
        filters={
            "site": ["in", sites],
            "reporting_month": [
                "between",
                [start_date, end_date],
            ],
            "verification_status": ["in", ["Draft", "Verified"]],
        },
        fields=[
            "site",
            "reporting_month",
            "hours_recorded",
            "hours_worked",
            "workforce_recorded",
            "workforce",
        ],
        limit_page_length=0,
    )

    by_site_month = {}

    for row in records:
        reporting_month = getdate(
            row.reporting_month
        )

        key = (
            row.site,
            reporting_month.year,
            reporting_month.month,
        )

        if key in by_site_month:
            frappe.throw(
                _("Duplicate verified Monthly SHE Data found.")
            )

        by_site_month[key] = row

    hours_by_month = {}
    workforce_by_month = {}
    # MONTHLY SHE PARTIAL AGGREGATION V1
    complete_hours_by_month = {}

    start_year = getdate(start_date).year
    start_month = getdate(start_date).month

    end_year = getdate(end_date).year
    end_month = getdate(end_date).month

    current = (start_year, start_month)
    final = (end_year, end_month)

    while current <= final:
        year, month = current

        site_rows = [
            by_site_month.get((site, year, month))
            for site in sites
        ]

        hours_complete = all(
            row is not None
            and row.hours_recorded
            and row.hours_worked is not None
            for row in site_rows
        )

        workforce_complete = all(
            row is not None
            and row.workforce_recorded
            and row.workforce is not None
            for row in site_rows
        )

        key = (year, month)

        # Sum only explicitly recorded monthly inputs.
        # Missing values are never treated as zero.
        recorded_hours_rows = [
            row for row in site_rows
            if row is not None
            and row.hours_recorded
            and row.hours_worked is not None
        ]

        recorded_workforce_rows = [
            row for row in site_rows
            if row is not None
            and row.workforce_recorded
            and row.workforce is not None
        ]

        hours_by_month[key] = (
            round(
                sum(
                    float(row.hours_worked)
                    for row in recorded_hours_rows
                ),
                2,
            )
            if recorded_hours_rows
            else None
        )

        workforce_by_month[key] = (
            sum(
                int(row.workforce)
                for row in recorded_workforce_rows
            )
            if recorded_workforce_rows
            else None
        )

        # Rate denominators require complete coverage.
        # Partial hours may be displayed but must not
        # produce misleading LTIFR or TIFR values.
        complete_hours_by_month[key] = (
            hours_by_month[key]
            if hours_complete
            else None
        )

        current = shift_month(year, month, 1)

    return (
        hours_by_month,
        workforce_by_month,
        complete_hours_by_month,
    )


# ---------------------------------------------------------
# REPORT COLUMNS
# ---------------------------------------------------------

def get_columns(months):
    columns = [
        {
            "label": _("Category"),
            "fieldname": "category",
            "fieldtype": "Data",
            "width": 250,
            "pinned": 1,
        }
    ]

    for year, month in months:
        columns.append({
            "label": date(year, month, 1).strftime("%B %Y"),
            "fieldname": month_field(year, month),
            "fieldtype": "Float",
            "precision": 2,
            "width": 200,
        })

    return columns


# ---------------------------------------------------------
# REPORT ROW BUILDING
# ---------------------------------------------------------


# Shared Safety reporting calculations.
# Callers must resolve authorized sites before fetching records.

def combined_incident_count(counter, year, month):
    """Count Draft and Submitted incidents for one month."""
    return sum(
        len(counter.get(((year, month), status), set()))
        for status in ("Draft", "Submitted")
    )


def combined_category_count(category_sets, category, year, month):
    """Count distinct incident reports within a category."""
    return sum(
        len(category_sets.get(
            ((year, month), category, status),
            set(),
        ))
        for status in ("Draft", "Submitted")
    )


def ytd_incident_count(counter, year, month):
    """Count incidents from January to the reporting month."""
    return sum(
        combined_incident_count(counter, year, period)
        for period in range(1, month + 1)
    )


def calculate_ytd_ltifr(lti_sets, complete_hours, year, month):
    """Calculate YTD LTIFR using complete monthly hours only."""
    return calculate_rate(
        ytd_incident_count(lti_sets, year, month),
        complete_sum([
            complete_hours.get((year, period))
            for period in range(1, month + 1)
        ]),
    )


# Shared Safety presentation reporting.

def build_safety_kpis(
    historical_incidents, incident_types, sites, end_date
):
    """Build recorded annual and cumulative SHE incident counts."""
    from datetime import date

    from frappe.utils import getdate

    start_date = date(2021, 1, 1)
    end_date = getdate(end_date)

    result = {
        "sites": list(sites),
        "annual": [],
        "unclassified_count": 0,
        "message": None,
    }

    if not sites:
        result["message"] = "No authorized sites for Safety KPIs."
        return result

    if end_date < start_date:
        result["message"] = "Safety KPI reporting starts in 2021."
        return result

    # Reuse existing SHE category definitions and status policy.
    categories = {
        "fatal": "Fatality",
        "lti": "LTI",
        "mtc": "Medical Treatment",
        "fa": "First Aid Case",
    }

    allowed_sites = set(sites)
    scoped_incidents = []
    year_counts = {}

    for row in historical_incidents:
        if row.site not in allowed_sites:
            continue

        if int(row.docstatus) not in STATUS_NAMES:
            continue

        incident_date = getdate(row.datetime_incident)

        if not start_date <= incident_date <= end_date:
            continue

        scoped_incidents.append(row)

        year = incident_date.year
        year_counts[year] = year_counts.get(year, 0) + 1

        if not incident_types.get(row.name):
            result["unclassified_count"] += 1

    # Reuse existing aggregation and incident-name deduplication.
    category_sets = aggregate_incidents(
        scoped_incidents,
        incident_types,
    )[0]

    cumulative = {key: 0 for key in categories}

    for year in range(start_date.year, end_date.year + 1):
        year_end = min(end_date, date(year, 12, 31))

        counts = {}

        for key, category in categories.items():
            counts[key] = sum(
                combined_category_count(
                    category_sets, category, year, month
                )
                for month in range(1, year_end.month + 1)
            )

            cumulative[key] += counts[key]

        result["annual"].append({
            "year": year,
            "counts": counts,
            "cumulative": dict(cumulative),
            "record_count": year_counts.get(year, 0),
            "is_ytd": year_end < date(year, 12, 31),
        })

    return result


def get_safety_presentation_data(
    requested, safe_days_sites, selected_date
):
    """Return centralized Safety presentation reporting data.

    HOD callers must apply their own report-access checks first.
    Safety permissions are independently enforced here.
    """
    from frappe.utils import getdate, nowdate
    from safety.safety.report.site_safe_days.site_safe_days import (
        resolve_safety_dashboard_sites,
    )

    if not safe_days_sites:
        frappe.throw(
            "No authorized sites available for Safety.",
            frappe.PermissionError,
        )

    selected_date = getdate(selected_date)

    if selected_date > getdate(nowdate()):
        frappe.throw("Safety End Date cannot be in the future.")

    allowed = set(resolve_safety_dashboard_sites(
        requested=safe_days_sites,
    ))

    if not set(safe_days_sites).issubset(allowed):
        frappe.throw(
            "Access denied for selected Safety sites.",
            frappe.PermissionError,
        )

    return _build_safety_presentation_data(requested, safe_days_sites, selected_date)


def _get_hod_site_safety_totals(sites, selected_date):
    """Internal totals only; entry point must enforce HOD report and site access."""
    if not sites:
        raise ValueError("At least one authorized HOD site is required.")
    from safety.safety.report.site_safe_days.site_safe_days import get_site_start_config

    configured = get_site_start_config()
    allowed_sites = [site for site in sites if isinstance(configured.get(site), dict)]
    if not allowed_sites:
        return {"aggregate_only": True, "unavailable": True, "safe_days_sites": []}
    return _build_safety_presentation_data(
        allowed_sites, allowed_sites, getdate(selected_date), aggregate_only=True
    )


def _build_safety_presentation_data(requested, safe_days_sites, selected_date, *, aggregate_only=False):
    """Use the same calculations for full and aggregate-only presentations."""
    import calendar
    from safety.safety.report.site_safe_days import site_safe_days as safe_days_report

    config = frappe.get_single("Site Start Dates")

    operations = {
        row.get("site"): row.get("operation")
        for row in config.get("site_and_start_date", [])
    }

    # Only classified sites contribute to Mining/Workshop graphs.
    graph_sites = [
        site for site in safe_days_sites
        if operations.get(site) in ("Mining", "Workshop")
    ]

    groups = {
        "mining": [
            site for site in graph_sites
            if operations[site] == "Mining"
        ],
        "workshop": [
            site for site in graph_sites
            if operations[site] == "Workshop"
        ],
        "combined": graph_sites,
    }
    # END HOD_SHE_INDEPENDENT_SAFETY_SCOPE_V1

    # HOD_SHE_HISTORICAL_X_AXIS_V1
    first_month = date(selected_date.year, 1, 1)
    history_start = date(selected_date.year - 2, 1, 1)
    months = list(range(1, selected_date.month + 1))

    def build_graph(group_sites):
        if not group_sites:
            return {
                "sites": [],
                "months": [],
                "message": "No sites selected for this operation.",
            }

        incidents, types_by_parent = fetch_incidents(
            group_sites,
            history_start,
            selected_date,
        )

        aggregates = aggregate_incidents(
            incidents,
            types_by_parent,
        )

        lti_sets = aggregates[2]

        # Preserve the existing Safety report's distinction between
        # Draft and Submitted incident documents.
        monthly_lti = {
            month: combined_incident_count(
                lti_sets, selected_date.year, month
            )
            for month in months
        }

        # Only full reporting months may supply an LTIFR rate.
        last_day = calendar.monthrange(
            selected_date.year, selected_date.month
        )[1]

        complete_month = (
            selected_date.month
            if selected_date.day == last_day
            else selected_date.month - 1
        )

        complete_hours = {}
        draft_months = set()

        if complete_month:
            last_complete = date(
                selected_date.year,
                complete_month,
                calendar.monthrange(
                    selected_date.year, complete_month
                )[1],
            )

            _, _, complete_hours = fetch_verified_monthly_data(
                group_sites,
                first_month,
                last_complete,
            )

            draft_months = get_draft_hours_months(
                group_sites,
                first_month,
                last_complete,
            )

        result_months = []
        provisional = False

        for month in months:
            key = (selected_date.year, month)
            is_complete_month = month <= complete_month

            if key in draft_months:
                provisional = True

            rate = (
                calculate_ytd_ltifr(
                    lti_sets,
                    complete_hours,
                    selected_date.year,
                    month,
                )
                if is_complete_month
                else None
            )

            result_months.append({
                "month": f"{selected_date.year}-{month:02d}",
                "label": calendar.month_abbr[month],
                "lti": monthly_lti[month],
                "ytd_ltifr": rate,
                "provisional": bool(rate is not None and provisional),
                "complete_period": is_complete_month,
            })

        # HOD_SHE_JAN_TO_DEC_X_AXIS_V1
        # Keep future months visible without inventing actual results.
        # Append only after all actual-period calculations are complete.
        for month in range(selected_date.month + 1, 13):
            result_months.append({
                "month": f"{selected_date.year}-{month:02d}",
                "label": calendar.month_abbr[month],
                "lti": None,
                "ytd_ltifr": None,
                "provisional": False,
                "complete_period": False,
            })
        # END HOD_SHE_JAN_TO_DEC_X_AXIS_V1

        annual = []

        for year in range(selected_date.year - 2, selected_date.year + 1):
            final_month = (
                selected_date.month
                if year == selected_date.year
                else 12
            )

            annual_lti = ytd_incident_count(
                lti_sets, year, final_month
            )

            if year == selected_date.year:
                last_result = result_months[selected_date.month - 1]
                annual_rate = last_result["ytd_ltifr"]
                annual_provisional = last_result["provisional"]
            else:
                year_start = date(year, 1, 1)
                year_end = date(year, 12, 31)

                _, _, annual_hours = fetch_verified_monthly_data(
                    group_sites,
                    year_start,
                    year_end,
                )

                annual_rate = calculate_ytd_ltifr(
                    lti_sets, annual_hours, year, 12
                )

                annual_provisional = False

                if annual_rate is not None:
                    annual_provisional = bool(
                        get_draft_hours_months(
                            group_sites,
                            year_start,
                            year_end,
                        )
                    )

            annual.append({
                "year": year,
                "label": str(year),
                "lti": annual_lti,
                "ytd_ltifr": annual_rate,
                "provisional": annual_provisional,
                "period_type": (
                    "annual_ytd"
                    if year == selected_date.year
                    else "annual"
                ),
            })

        return {
            "sites": group_sites,
            "annual": annual,
            "months": result_months,
            "message": None,
        }

    graphs = {
        name: build_graph(group_sites)
        for name, group_sites in groups.items()
    }

    # HOD_SHE_TARGET_MAPPING_V1
    # Reuse each site's configured LTIFR target.
    # Do not average targets or substitute the company target.
    site_targets = {
        row.get("site"): row.get("ltifr_target")
        for row in config.get("site_and_start_date", [])
    }

    for group_name, group_sites in groups.items():
        values = [site_targets.get(site) for site in group_sites]

        target = None

        if values and all(value is not None for value in values):
            numeric_values = [float(value) for value in values]

            if all(value == numeric_values[0] for value in numeric_values):
                target = numeric_values[0]

        graphs[group_name]["target"] = target
    # END HOD_SHE_TARGET_MAPPING_V1

    # HOD_SHE_ALL_SITE_TABLES_V1
    # Reuse the authorized Safety sites resolved above.
    filters = {"site": safe_days_sites, "to_date": selected_date.isoformat()}
    if aggregate_only:
        # This internal report call may see source rows, but only the two
        # counters per authorized site are copied into the HOD payload.
        filters["from_date"] = safe_days_report.get_default_from_date(safe_days_sites)
        _, rows = safe_days_report.execute(filters)
        snapshot = {"rows": {
            row["site"]: row for row in rows
            if row.get("site") in safe_days_sites and row.get("date") == selected_date
        }}
    else:
        snapshot = safe_days_report.get_filtered_snapshot(filters)

    safe_days = {}
    for site in safe_days_sites:
        row = (snapshot.get("rows") or {}).get(site) or {}
        safe_days[site] = {
            "lti_free_days": row.get("lti_free_days"),
            "scratch_free_days": row.get("tif_days"),
        }

    historical_incidents, incident_types = fetch_incidents(
        safe_days_sites, date(2000, 1, 1), selected_date
    )
    safety_kpis = build_safety_kpis(
        historical_incidents, incident_types,
        [site for site in safe_days_sites if site in requested], selected_date,
    )
    if aggregate_only:
        return {
            "aggregate_only": True,
            "end_date": selected_date.isoformat(),
            "sites": requested,
            "graphs": graphs,
            "safe_days_sites": safe_days_sites,
            "safe_days": safe_days,
            "safety_kpis": safety_kpis,
            "ltifr_method": "YTD",
            "draft_hours_policy": "Provisional",
        }

    incident_names = [row.name for row in historical_incidents]

    incident_details = frappe.get_all(
        "Incident Report",
        filters={
            "name": ["in", incident_names],
            "site": ["in", safe_days_sites],
        } if incident_names else {
            "name": ["=", "__NO_INCIDENT__"],
        },
        fields=[
            "name",
            "site",
            "company",
            "datetime_incident",
            "description_of_the_event",
            "event_category",
        ],
        limit_page_length=0,
    )

    categories = {
        "mtc": CATEGORY_TYPES["Medical Treatment"],
        "first_aid": CATEGORY_TYPES["First Aid Case"],
        "damage": (
            CATEGORY_TYPES["Property Damage"]
            | CATEGORY_TYPES["TMM Incidents"]
        ),
    }

    latest = {key: None for key in categories}
    qualified = []

    for incident in incident_details:
        # Match Site Safe Days' incident-only event policy.
        event_category = (incident.event_category or "").strip()

        if event_category and event_category != "Incident (INC)":
            continue

        types = incident_types.get(incident.name, set())

        # Reuse the Monthly SHE injury classifications.
        incident_is_tif = bool(types.intersection(INJURY_TYPES))

        if incident_is_tif:
            qualified.append(incident)

        # HOD_SHE_SELECTED_MONTH_INCIDENT_CARDS_V1
        # Keep historical incidents for Free Days calculations.
        # Restrict only MTC, First Aid and Damage cards to
        # the selected reporting month.
        incident_date = getdate(incident.datetime_incident)

        if (
            incident_date.year != selected_date.year
            or incident_date.month != selected_date.month
        ):
            continue
        # END HOD_SHE_SELECTED_MONTH_INCIDENT_CARDS_V1

        for category, accepted in categories.items():
            if not types.intersection(accepted):
                continue

            previous = latest[category]

            if (
                previous is None
                or incident.datetime_incident > previous.datetime_incident
            ):
                latest[category] = incident

    def latest_summary(incident):
        if incident is None:
            return None

        description = " ".join(
            str(incident.description_of_the_event or "").split()
        )

        return {
            "site": incident.site,
            "date": str(incident.datetime_incident)[:10],
            "description": description[:220],
        }

    mining_sites = set(groups["mining"])
    authorized_sites = set(graph_sites)

    group_definitions = {
        "mining": {
            "sites": mining_sites,
            "company": None,
        },
        "isambane": {
            "sites": authorized_sites,
            "company": "Isambane Mining (Pty) Ltd",
        },
        "plot22": {
            "sites": authorized_sites
                & {"Plot 22", "Plot 22 Workshop"},
            "company": None,
        },
    }

    # A days-since-last-incident value requires an actual
    # qualifying incident or a reliable group reporting baseline.
    configured_starts = {
        row.get("site"): getdate(row.get("start_date"))
        for row in config.get("site_and_start_date", [])
        if row.get("site") and row.get("start_date")
    }

    def scratch_free_days(definition):
        selected_sites = definition["sites"]

        if not selected_sites:
            return None

        # HOD_SHE_GROUP_SCRATCH_DAYS_ALIGNMENT_V1
        # Match Site Safe Days: today's streak is evaluated
        # using incidents from previous days.
        matching = [
            incident
            for incident in qualified
            if incident.site in selected_sites
            and getdate(incident.datetime_incident) < selected_date
            and (
                definition["company"] is None
                or incident.company == definition["company"]
            )
        ]

        if matching:
            last_date = max(
                getdate(row.datetime_incident)
                for row in matching
            )
            return max((selected_date - last_date).days - 1, 0)

        # All sites need a known start date before an
        # incident-free period can be established.
        if not all(site in configured_starts for site in selected_sites):
            return None

        first_start = min(
            configured_starts[site] for site in selected_sites
        )

        return max((selected_date - first_start).days, 0)

    incident_summary = {
        "mtc": latest_summary(latest["mtc"]),
        "mining": scratch_free_days(group_definitions["mining"]),
        "isambane": scratch_free_days(group_definitions["isambane"]),
        "plot22": scratch_free_days(group_definitions["plot22"]),
        "first_aid": latest_summary(latest["first_aid"]),
        "damage": latest_summary(latest["damage"]),
    }
    # END HOD_SHE_INCIDENT_CARDS_V1

    # HOD_SHE_MONTHLY_LOGS_V1
    # Reuse the existing HOD and Safety authorized site scope.
    # Include every authorized site with logs for the month.
    logs_sites = safe_days_sites

    reporting_month = date(
        selected_date.year,
        selected_date.month,
        1,
    )

    monthly_logs = []

    if logs_sites:
        log_records = frappe.get_all(
            "Monthly SHE Data",
            filters={
                "site": ["in", logs_sites],
                "reporting_month": reporting_month,
            },
            fields=["site", "logs"],
            order_by="site asc",
            limit_page_length=0,
        )

        monthly_logs = [
            {
                "site": row.site,
                "logs": row.logs.strip(),
            }
            for row in log_records
            if row.logs and row.logs.strip()
        ]
    # END HOD_SHE_MONTHLY_LOGS_V1

    return {
        "end_date": selected_date.strftime("%Y-%m-%d"),
        "sites": requested,
        "graphs": graphs,
        "safe_days_sites": safe_days_sites,
        "safe_days": safe_days,
        "incident_summary": incident_summary,
        "monthly_logs": monthly_logs,
        "safety_kpis": safety_kpis,
        "ltifr_method": "YTD",
        "draft_hours_policy": "Provisional",
    }


def get_monthly_safety_metrics(sites, end_date):
    """Return monthly and YTD metrics for authorized sites."""
    import calendar

    from safety.safety.report.site_safe_days.site_safe_days import (
        resolve_safety_dashboard_sites,
    )

    end_date = getdate(end_date)

    if end_date > getdate():
        frappe.throw(_("End Date cannot be in the future."))

    if not sites:
        return {"by_site": {}, "combined": {}}

    sites = list(dict.fromkeys(sites))

    allowed = set(resolve_safety_dashboard_sites(
        requested=sites,
    ))

    if not set(sites).issubset(allowed):
        frappe.throw(
            _("Unauthorized Safety sites."),
            frappe.PermissionError,
        )

    start_date = date(end_date.year, 1, 1)

    complete_month = (
        end_date.month
        if end_date.day == calendar.monthrange(
            end_date.year, end_date.month
        )[1]
        else end_date.month - 1
    )

    incidents, types = fetch_incidents(
        sites, start_date, end_date
    )

    def build_metrics(group_sites, group_incidents):
        lti_sets = aggregate_incidents(
            group_incidents, types
        )[2]

        complete_hours = {}
        draft_months = set()

        if complete_month:
            last_complete = date(
                end_date.year,
                complete_month,
                calendar.monthrange(
                    end_date.year, complete_month
                )[1],
            )

            _, _, complete_hours = fetch_verified_monthly_data(
                group_sites,
                start_date,
                last_complete,
            )

            draft_months = get_draft_hours_months(
                group_sites,
                start_date,
                last_complete,
            )

        monthly = {}

        for month in range(1, end_date.month + 1):
            year = end_date.year
            key = (year, month)

            count = combined_incident_count(
                lti_sets, year, month
            )

            hours = (
                complete_hours.get(key)
                if month <= complete_month
                else None
            )

            monthly_rate = calculate_rate(count, hours)

            ytd_rate = (
                calculate_ytd_ltifr(
                    lti_sets, complete_hours, year, month
                )
                if month <= complete_month
                else None
            )

            monthly_provisional = (
                key in draft_months
                or bool(lti_sets.get((key, "Draft")))
            )

            ytd_provisional = any(
                (year, m) in draft_months
                or bool(
                    lti_sets.get(((year, m), "Draft"))
                )
                for m in range(1, month + 1)
            )

            monthly[f"{year}-{month:02d}"] = {
                "lti": count,
                "hours": hours,
                "monthly_ltifr": monthly_rate,
                "ytd_ltifr": ytd_rate,
                "monthly_provisional": bool(
                    monthly_rate is not None
                    and monthly_provisional
                ),
                "ytd_provisional": bool(
                    ytd_rate is not None
                    and ytd_provisional
                ),
            }

        return monthly

    by_site = {
        site: build_metrics(
            [site],
            [row for row in incidents if row.site == site],
        )
        for site in sites
    }

    return {
        "by_site": by_site,
        "combined": build_metrics(sites, incidents),
    }


def build_rows(
    months,
    category_sets,
    injury_sets,
    lti_sets,
    pdi_sets,
    hours_by_month,
    workforce_by_month,
    complete_hours_by_month,
):
    data = []

    def append_row(label, getter):
        row = {"category": label}

        for year, month in months:
            row[month_field(year, month)] = getter(
                year,
                month,
            )

        data.append(row)

    def category_count(category, year, month, status):
        return len(
            category_sets.get(
                ((year, month), category, status),
                set(),
            )
        )

    def injury_count(year, month, status):
        return len(
            injury_sets.get(
                ((year, month), status),
                set(),
            )
        )

    def lti_count(year, month, status):
        return len(
            lti_sets.get(
                ((year, month), status),
                set(),
            )
        )

    def pdi_count(year, month, status):
        return len(
            pdi_sets.get(
                ((year, month), status),
                set(),
            )
        )

    def combined_count(counter, year, month):
        return combined_incident_count(counter, year, month)

    # 1. Incident categories with status separation.
    for category in CATEGORY_TYPES:
        for status in ("Draft", "Submitted"):
            append_row(
                f"{category} - {status}",
                lambda y, m, c=category, s=status:
                    category_count(c, y, m, s),
            )

        append_row(
            f"{category} - Total",
            lambda y, m, c=category:
                combined_category_count(
                    category_sets, c, y, m
                ),
        )


    # 2. Total injuries.
    for status in ("Draft", "Submitted"):
        append_row(
            f"Total Injuries - {status}",
            lambda y, m, s=status:
                injury_count(y, m, s),
        )

    append_row(
        "Total Injuries",
        lambda y, m:
            combined_count(injury_sets, y, m),
    )

    # 3. Cumulative total injuries, reset each calendar year.
    for status in ("Draft", "Submitted", "Total"):
        def cumulative_injuries(y, m, selected_status=status):
            selected = (
                ("Draft", "Submitted")
                if selected_status == "Total"
                else (selected_status,)
            )

            return sum(
                injury_count(y, month, s)
                for month in range(1, m + 1)
                for s in selected
            )

        append_row(
            f"Cumm Total Injuries - {status}",
            cumulative_injuries,
        )

    # 4. Total PDI: distinct incidents across TMM and Property Damage.
    for status in ("Draft", "Submitted"):
        append_row(
            f"Total PDI - {status}",
            lambda y, m, s=status:
                pdi_count(y, m, s),
        )

    append_row(
        "Total PDI",
        lambda y, m:
            combined_count(pdi_sets, y, m),
    )

    data.append({"category": ""})

    # 5. Monthly hours and workforce.
    append_row(
        "Hours Worked",
        lambda y, m: hours_by_month.get((y, m)),
    )

    def ytd_hours(y, m):
        return complete_sum([
            hours_by_month.get((y, month))
            for month in range(1, m + 1)
        ])

    append_row(
        "Cumm Hours YTD",
        ytd_hours,
    )

    def rolling_hours(y, m):
        # MONTHLY SHE PARTIAL ROLLING HOURS DISPLAY V1
        # Display available hours in the preceding 12 months.
        # This is for display only, not LTIFR or TIFR.
        if hours_by_month.get((y, m)) is None:
            return None

        values = [
            hours_by_month.get(key)
            for key in get_rolling_months(y, m)
        ]

        return round(
            sum(
                float(value)
                for value in values
                if value is not None
            ),
            2,
        )

    append_row(
        "Cumm Hours Rolling",
        rolling_hours,
    )

    # 6. LTI monthly and cumulative counts.
    append_row(
        "LTI",
        lambda y, m:
            combined_count(lti_sets, y, m),
    )

    def ytd_lti(y, m):
        return ytd_incident_count(lti_sets, y, m)

    append_row(
        "Cumm LTI YTD",
        ytd_lti,
    )

    def rolling_lti(y, m):
        return sum(
            lti_count(year, month, status)
            for year, month in get_rolling_months(y, m)
            for status in ("Draft", "Submitted")
        )

    append_row(
        "Cumm LTI 12 Mnt Rolling",
        rolling_lti,
    )

    # Use complete monthly hours for frequency rates.
    # Displayed cumulative hours remain separate.
    def complete_rolling_hours(y, m):
        return complete_sum([
            complete_hours_by_month.get(key)
            for key in get_rolling_months(y, m)
        ])

    # 7. Rolling LTIFR.
    def rolling_ltifr(y, m):
        hours = complete_rolling_hours(y, m)
        count = rolling_lti(y, m)
        return calculate_rate(count, hours)

    append_row(
        "12 Mnt Rolling LTIFR",
        rolling_ltifr,
    )

    # 8. Rolling TIFR.
    def rolling_tifr(y, m):
        hours = complete_rolling_hours(y, m)

        count = sum(
            injury_count(year, month, status)
            for year, month in get_rolling_months(y, m)
            for status in ("Draft", "Submitted")
        )

        return calculate_rate(count, hours)

    append_row(
        "TIFR - 12 Mnt Rolling",
        rolling_tifr,
    )

    # 9. YTD LTIFR.
    def ytd_ltifr(y, m):
        return calculate_ytd_ltifr(
            lti_sets, complete_hours_by_month, y, m
        )

    append_row(
        "YTD LTIFR",
        ytd_ltifr,
    )

    # 10. Workforce.
    append_row(
        "Workforce",
        lambda y, m: workforce_by_month.get((y, m)),
    )

    return data


# ---------------------------------------------------------
# SCRIPT REPORT ENTRY POINT
# ---------------------------------------------------------

def execute(filters=None):
    filters = normalize_filters(filters)

    sites = resolve_report_sites(filters)

    from_year = filters.from_year
    to_year = filters.to_year

    # Include the previous 11 months for rolling calculations.
    rolling_start_year, rolling_start_month = shift_month(
        from_year,
        1,
        -11,
    )

    rolling_start = date(
        rolling_start_year,
        rolling_start_month,
        1,
    )

    end_date = date(to_year, 12, 31)

    output_months = get_months(
        from_year,
        to_year,
    )

    incidents, types_by_parent = fetch_incidents(
        sites,
        rolling_start,
        end_date,
    )

    (
        category_sets,
        injury_sets,
        lti_sets,
        pdi_sets,
        status_incident_sets,
    ) = aggregate_incidents(
        incidents,
        types_by_parent,
    )

    hours_by_month, workforce_by_month, complete_hours_by_month = (
        fetch_verified_monthly_data(
            sites,
            rolling_start,
            end_date,
        )
    )

    columns = get_columns(output_months)

    data = build_rows(
        output_months,
        category_sets,
        injury_sets,
        lti_sets,
        pdi_sets,
        hours_by_month,
        workforce_by_month,
        complete_hours_by_month,
    )

    # MONTHLY SHE SUMMARY SELECTED PERIOD V1
    # Exclude historical rolling lookback records from
    # the headline incident summary.
    report_start = date(from_year, 1, 1)
    report_end = date(to_year, 12, 31)

    reporting_incidents = [
        incident
        for incident in incidents
        if report_start <= getdate(incident.datetime_incident)
        <= report_end
    ]

    draft_count = sum(
        1 for incident in reporting_incidents
        if int(incident.docstatus) == 0
    )

    submitted_count = sum(
        1 for incident in reporting_incidents
        if int(incident.docstatus) == 1
    )
    # END MONTHLY SHE SUMMARY SELECTED PERIOD V1

    message = None

    report_summary = [
        {
            "label": _("Draft Incident Reports"),
            "value": draft_count,
            "datatype": "Int",
            "indicator": "Orange",
        },
        {
            "label": _("Submitted Incident Reports"),
            "value": submitted_count,
            "datatype": "Int",
            "indicator": "Green",
        },
        {
            "label": _("Total Incident Reports"),
            "value": draft_count + submitted_count,
            "datatype": "Int",
            "indicator": "Blue",
        },
    ]

    # MONTHLY SHE COMBINED INCIDENT DISPLAY V1
    # Preserve existing calculations: Draft + Submitted = Total.
    # Remove the individual status rows from the presentation only.

    existing_labels = {
        row.get("category")
        for row in data
        if isinstance(row.get("category"), str)
    }

    for incident_category in CATEGORY_TYPES:
        expected = f"{incident_category} - Total"
        if expected not in existing_labels:
            frappe.throw(
                _("Missing combined incident row: {0}").format(
                    expected
                )
            )

    combined_rows = []

    for row in data:
        label = row.get("category")

        if isinstance(label, str):
            if label.endswith((" - Draft", " - Submitted")):
                continue

            if label.endswith(" - Total"):
                combined_label = label[:-len(" - Total")]

                if combined_label == "LTI":
                    combined_label = "LTI's"

                if combined_label in existing_labels:
                    # An existing row may already contain the
                    # combined Draft + Submitted incident count.
                    originals = [
                        existing for existing in data
                        if existing.get("category") == combined_label
                    ]

                    if len(originals) != 1:
                        frappe.throw(
                            _("Duplicate original rows: {0}").format(
                                combined_label
                            )
                        )

                    monthly_fields = [
                        column.get("fieldname")
                        for column in columns
                        if column.get("fieldname") != "category"
                    ]

                    if any(
                        originals[0].get(field) != row.get(field)
                        for field in monthly_fields
                    ):
                        frappe.throw(
                            _(
                                "Conflicting monthly totals for {0}. "
                                "The rows cannot safely be combined."
                            ).format(combined_label)
                        )

                    # The existing row has identical totals.
                    # Keep it and do not add a duplicate.
                    continue

                row = dict(row)
                row["category"] = combined_label

        combined_rows.append(row)

    data = combined_rows

    # Keep only the combined incident count in the report summary.
    combined_summary = []

    for item in report_summary:
        label = item.get("label")

        if label in (
            _("Draft Incident Reports"),
            _("Submitted Incident Reports"),
        ):
            continue

        if label == _("Total Incident Reports"):
            item = dict(item)
            item["label"] = _("Incident Reports")

        combined_summary.append(item)

    report_summary = combined_summary
    # END MONTHLY SHE COMBINED INCIDENT DISPLAY V1

    # MONTHLY SHE EXCEL ROW ORDER V1
    # Match the original SHE spreadsheet without changing
    # monthly totals or rate calculations.

    incident_rows = [
        "LTI's",
        "First Aid Case",
        "Medical Treatment",
        "FOG",
        "TMM Incidents",
        "Property Damage",
        "Total Injuries",
        "Cumm Total Injuries",
        "Total PDI",
        "Fatality",
        "NIHL",
        "Occupational Disease",
    ]

    hours_rows = [
        "12 Mnt Rolling LTIFR",
        "Hours Worked",
        "Cumm Hours YTD",
        "Cumm Hours Rolling",
        "LTI",
        "Cumm LTI YTD",
        "Cumm LTI 12 Mnt Rolling",
    ]

    closing_rows = [
        "TIFR - 12 Mnt Rolling",
        "YTD LTIFR",
        "Workforce",
    ]

    expected_labels = (
        incident_rows + hours_rows + closing_rows
    )

    rows_by_label = {}

    for report_row in data:
        label = report_row.get("category")

        if not label:
            continue

        if label in rows_by_label:
            frappe.throw(
                _("Duplicate SHE row: {0}").format(label)
            )

        rows_by_label[label] = report_row

    missing = [
        label for label in expected_labels
        if label not in rows_by_label
    ]

    unexpected = [
        label for label in rows_by_label
        if label not in expected_labels
    ]

    if missing or unexpected:
        frappe.throw(
            _(
                "SHE layout mismatch. Missing: {0}. "
                "Unexpected: {1}."
            ).format(
                ", ".join(missing) or "None",
                ", ".join(unexpected) or "None",
            )
        )

    # Both LTI rows represent the same monthly incident
    # count but appear in different spreadsheet sections.
    # Use report columns because months is not in execute() scope.
    month_fields = [
        column["fieldname"]
        for column in columns
        if column.get("fieldname", "").startswith("m_")
    ]

    if not month_fields:
        frappe.throw(_("No monthly report columns found."))

    for field in month_fields:

        if (
            rows_by_label["LTI's"].get(field)
            != rows_by_label["LTI"].get(field)
        ):
            frappe.throw(
                _("LTI count mismatch for {0}").format(field)
            )

    data = (
        [rows_by_label[label] for label in incident_rows]
        + [{"category": ""}]
        + [rows_by_label[label] for label in hours_rows]
        + [{"category": ""}]
        + [rows_by_label[label] for label in closing_rows]
    )

    # END MONTHLY SHE EXCEL ROW ORDER V1

    # MONTHLY SHE CATEGORY FILTER V1
    selected_category = filters.get("category") or "All Categories"

    if not isinstance(selected_category, str):
        frappe.throw(_("Invalid category filter."))

    if selected_category != "All Categories":
        if selected_category not in expected_labels:
            frappe.throw(_("Invalid category filter."))

        data = [
            row for row in data
            if row.get("category") == selected_category
        ]
    # END MONTHLY SHE CATEGORY FILTER V1

    return columns, data, message, None, report_summary


# ---------------------------------------------------------
# MONTHLY SHE XLSX BORDER LAYOUT V2
# Applies to the standard Frappe Excel export only.
# Does not change incident counts or report calculations.
# ---------------------------------------------------------

def get_xlsx_styles(metadata):
    # MONTHLY SHE XLSX BORDER LAYOUT V2
    # Standard XLSX export only; no data/calculation changes.
    from frappe.utils.xlsxutils import XLSXStyleBuilder

    builder = XLSXStyleBuilder(metadata, default_styling=False)

    category_col = builder.field_index_map.get("category")
    if category_col is None:
        raise ValueError("Monthly SHE category column missing.")

    columns = sorted(metadata.column_map)

    # MONTHLY SHE BOUNDED EXPORT STYLES V3
    # Style only actual report columns, never entire Excel rows.
    def style_report_row(row_index, style_id):
        for column_index in columns:
            builder.style_cell(
                row_index,
                column_index,
                style_id,
            )


    month_columns = [
        idx for idx in columns
        if str(
            metadata.column_map[idx].get("fieldname", "")
        ).startswith("m_")
    ]

    if not month_columns:
        raise ValueError("Monthly SHE month columns missing.")

    last_col = max(columns)

    integer_rows = {
        "LTI's",
        "First Aid Case",
        "Medical Treatment",
        "FOG",
        "TMM Incidents",
        "Property Damage",
        "Total Injuries",
        "Cumm Total Injuries",
        "Total PDI",
        "Fatality",
        "NIHL",
        "Occupational Disease",
        "LTI",
        "Cumm LTI YTD",
        "Cumm LTI 12 Mnt Rolling",
        "Workforce",
    }

    row_colours = {
        "Total Injuries": "#A7C8E8",
        "Cumm Total Injuries": "#D1D5DB",
        "Total PDI": "#D1D5DB",
    }

    # Normal light borders, as in the SHE spreadsheet.
    thin_grid = builder.register_style({
        "border": 1,
        "border_color": "#444444",
    })

    # Strong black boundary for Category and year sections.
    category_edge = builder.register_style({
        "left": 2,
        "right": 2,
        "left_color": "#111111",
        "right_color": "#111111",
    })

    year_edge = builder.register_style({
        "left": 2,
        "left_color": "#111111",
    })

    right_edge = builder.register_style({
        "right": 2,
        "right_color": "#111111",
    })

    header_band = builder.register_style({
        "bold": True,
        "bg_color": "#ECEFF2",
        "top": 2,
        "bottom": 2,
        "top_color": "#111111",
        "bottom_color": "#111111",
    })

    heavy_top = builder.register_style({
        "top": 2,
        "top_color": "#111111",
    })

    heavy_bottom = builder.register_style({
        "bottom": 2,
        "bottom_color": "#111111",
    })

    blank_separator = builder.register_style({
        "bg_color": "#FFFFFF",
        "top": 2,
        "bottom": 2,
        "top_color": "#111111",
        "bottom_color": "#111111",
    })

    decimal_format = builder.register_style({
        "num_format": "#,##0.00",
        "align": "right",
    })

    integer_format = builder.register_style({
        "num_format": "#,##0",
        "align": "right",
    })

    bold_style = builder.register_style({
        "bold": True,
    })

    background_styles = {
        label: builder.register_style({
            "bg_color": colour,
            "bold": True,
        })
        for label, colour in row_colours.items()
    }

    major_top_rows = {
        "Total Injuries",
        "12 Mnt Rolling LTIFR",
        "TIFR - 12 Mnt Rolling",
        "Workforce",
    }

    major_bottom_rows = {
        "Occupational Disease",
        "Cumm LTI 12 Mnt Rolling",
        "YTD LTIFR",
        "Workforce",
    }

    # Determine first monthly column for each calendar year.
    year_start_columns = []
    previous_year = None

    for col_idx in month_columns:
        fieldname = metadata.column_map[col_idx]["fieldname"]
        year = fieldname.split("_")[1]

        if year != previous_year:
            year_start_columns.append(col_idx)
            previous_year = year

    # Header and every report row receive the light grid.
    header_idx = metadata.get_header_index()

    for row_idx in [header_idx, *metadata.row_map.keys()]:
        style_report_row(row_idx, thin_grid)

        builder.style_cell(
            row_idx,
            category_col,
            category_edge,
        )

        for col_idx in year_start_columns:
            builder.style_cell(
                row_idx,
                col_idx,
                year_edge,
            )

        builder.style_cell(
            row_idx,
            last_col,
            right_edge,
        )

    style_report_row(header_idx, header_band)

    # Apply category-specific borders and colours.
    for row_idx, row in metadata.row_map.items():

        if isinstance(row, dict):
            category = row.get("category")

        elif isinstance(row, (list, tuple)):
            category = (
                row[category_col]
                if category_col < len(row)
                else None
            )

        else:
            continue

        category = str(category or "").strip()

        if not category:
            style_report_row(
                row_idx,
                blank_separator,
            )
            continue

        if category in background_styles:
            style_report_row(
                row_idx,
                background_styles[category],
            )

        if category in major_top_rows:
            style_report_row(
                row_idx,
                heavy_top,
            )

        if category in major_bottom_rows:
            style_report_row(
                row_idx,
                heavy_bottom,
            )

        if category in (
            "Total Injuries",
            "Cumm Total Injuries",
            "Total PDI",
        ):
            builder.style_cell(
                row_idx,
                category_col,
                bold_style,
            )

        for col_idx in month_columns:
            builder.style_cell(
                row_idx,
                col_idx,
                integer_format
                if category in integer_rows
                else decimal_format,
            )

    return builder.result

# END MONTHLY SHE XLSX BORDER LAYOUT V2


REPORT_NAME = "Monthly SHE Performance"

MONTHS = (
    "January February March April May June July "
    "August September October November December"
).split()


def build_year_header_xlsx(filters=None):
    """Generate an authorized report export with merged year headings."""

    if isinstance(filters, str):
        filters = frappe.parse_json(filters)

    if filters is None:
        filters = {}

    if not isinstance(filters, dict):
        frappe.throw(_("Invalid SHE report filters."))

    # Use the same report permissions as the standard download.
    report = get_report_doc(REPORT_NAME)

    frappe.permissions.can_export(
        report.ref_doctype,
        raise_exception=True,
    )

    normalized = normalize_filters(filters)

    permitted_filters = {
        "from_year": normalized.from_year,
        "to_year": normalized.to_year,
        "operation": (
            normalized.get("operation")
            or "Mining and Workshop"
        ),
    }

    if normalized.get("site"):
        permitted_filters["site"] = normalized.site

    if normalized.get("category"):
        permitted_filters["category"] = normalized.category

    # The standard report execution enforces site restrictions.
    params = frappe._dict({
        "report_name": REPORT_NAME,
        "file_format_type": "Excel",
        "filters": frappe.as_json(permitted_filters),
        "custom_columns": "[]",
        "include_indentation": 0,
        "include_filters": 0,
        "include_hidden_columns": 0,
        "visible_idx": [],
        "ignore_visible_idx": 1,
        "applied_filters": None,
    })

    _, extension, content = _export_query(
        params,
        {},
        populate_response=False,
    )

    if extension != "xlsx":
        frappe.throw(_("Expected an XLSX report export."))

    wb = load_workbook(io.BytesIO(content))
    ws = wb.active

    if ws.cell(1, 1).value != "Category":
        frappe.throw(_("Unexpected Excel report header."))

    # Validate all month columns before modifying the workbook.
    year_columns = {}

    for col in range(2, ws.max_column + 1):
        label = str(ws.cell(1, col).value or "").strip()

        match = re.fullmatch(
            r"(" + "|".join(MONTHS) + r")\s+(\d{4})",
            label,
        )

        if not match:
            frappe.throw(
                _("Unexpected month heading: {0}").format(label)
            )

        month_name, year_text = match.groups()
        year = int(year_text)

        year_columns.setdefault(year, []).append(
            (col, MONTHS.index(month_name) + 1)
        )

    expected_years = list(range(
        normalized.from_year,
        normalized.to_year + 1,
    ))

    if list(year_columns) != expected_years:
        frappe.throw(_("Unexpected Excel reporting years."))

    for year, positions in year_columns.items():
        if [month for _, month in positions] != list(range(1, 13)):
            frappe.throw(
                _("Incomplete monthly columns for {0}").format(year)
            )

    # Insert a dedicated year heading above the existing months.
    ws.insert_rows(1)

    black = Side(style="medium", color="111111")

    ws["A1"] = "Year"
    ws["A1"].font = Font(bold=True)
    ws["A1"].alignment = Alignment(horizontal="left")
    ws["A1"].fill = PatternFill(
        "solid", fgColor="D9D9D9"
    )
    ws["A1"].border = Border(
        left=black,
        right=black,
        top=black,
        bottom=black,
    )

    for index, (year, positions) in enumerate(year_columns.items()):
        start_col = positions[0][0]
        end_col = positions[-1][0]

        colour = "D9D9D9" if index % 2 == 0 else "A7C8E8"
        fill = PatternFill("solid", fgColor=colour)

        for col in range(start_col, end_col + 1):
            cell = ws.cell(1, col)
            cell.fill = fill
            cell.border = Border(
                top=black,
                bottom=black,
                left=black if col == start_col else Side(),
                right=black if col == end_col else Side(),
            )

        ws.merge_cells(
            start_row=1,
            start_column=start_col,
            end_row=1,
            end_column=end_col,
        )

        anchor = ws.cell(1, start_col)
        anchor.value = year
        anchor.font = Font(bold=True, size=12, color="111111")
        anchor.alignment = Alignment(
            horizontal="center",
            vertical="center",
        )
        anchor.fill = fill

    ws.row_dimensions[1].height = 26

    # MONTHLY SHE UNIFORM MONTH WIDTH V1
    # Keep all month columns equal, including January 2025.
    # Do not change the Category column or any cell values.
    for positions in year_columns.values():
        for col_index, _ in positions:
            column_letter = ws.cell(
                row=2,
                column=col_index,
            ).column_letter

            ws.column_dimensions[column_letter].width = 18

    # END MONTHLY SHE UNIFORM MONTH WIDTH V1

    # Preserve the existing report's numeric values and styles.
    ws.freeze_panes = "B3"
    ws.print_title_rows = "1:2"
    ws.sheet_view.showGridLines = False

    output = io.BytesIO()
    wb.save(output)
    wb.close()

    return output.getvalue()


@frappe.whitelist()
def download_excel(filters=None):
    """Download the report without bypassing report/site permissions."""

    content = build_year_header_xlsx(filters)

    provide_binary_file(
        "Monthly SHE Performance - Year Headers",
        "xlsx",
        content,
    )
