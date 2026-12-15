"""Enforce one Monthly SHE Data record per site and month."""

import frappe


DOCTYPE = "Monthly SHE Data"
TABLE = "tabMonthly SHE Data"
INDEX = "uniq_monthly_she_site_month"
COLUMNS = ["site", "reporting_month"]


def execute():
    """Create the unique index after DocType synchronization."""

    existing = frappe.db.sql(
        """
        SELECT
            NON_UNIQUE AS non_unique,
            COLUMN_NAME AS column_name
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
          AND INDEX_NAME = %s
        ORDER BY SEQ_IN_INDEX
        """,
        (TABLE, INDEX),
        as_dict=True,
    )

    if existing:
        actual_columns = [
            row.column_name for row in existing
        ]

        if (
            actual_columns != COLUMNS
            or any(int(row.non_unique) != 0 for row in existing)
        ):
            frappe.throw(
                "Monthly SHE unique index exists with an "
                "unexpected definition. Manual review required."
            )

        return

    duplicates = frappe.db.sql(
        """
        SELECT site, reporting_month, COUNT(*) AS total
        FROM `tabMonthly SHE Data`
        GROUP BY site, reporting_month
        HAVING COUNT(*) > 1
        ORDER BY site, reporting_month
        """,
        as_dict=True,
    )

    if duplicates:
        # Keep all originals. Staff must reconcile the source records before
        # retrying this step. Frappe records a returned patch as completed.
        details = "\n".join(
            f"{row.site} | {row.reporting_month} | {row.total} records"
            for row in duplicates
        )
        message = (
            "Monthly SHE unique index deferred. Review these duplicate groups "
            "without deleting verified data. Once resolved, run bench --site "
            f"{frappe.local.site} execute safety.patches.add_monthly_she_site_month_unique.execute"
            f"\n{details}"
        )
        print(message)
        frappe.log_error(title="Monthly SHE duplicates need review", message=message)
        return

    frappe.db.add_unique(
        DOCTYPE,
        COLUMNS,
        constraint_name=INDEX,
    )
