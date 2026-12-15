"""Run without a site or database."""
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import MagicMock, patch

from safety.patches import add_monthly_she_site_month_unique as migration


class MonthlyIndexTests(TestCase):
    def setUp(self):
        self.f = MagicMock()
        self.f.local.site = "unit.invalid"
        self.f.throw.side_effect = ValueError
        self.enterContext(patch.object(migration, "frappe", self.f))

    def test_new_table(self):
        self.f.db.sql.side_effect = [[], []]
        migration.execute()
        self.f.db.add_unique.assert_called_once_with(
            "Monthly SHE Data", ["site", "reporting_month"],
            constraint_name="uniq_monthly_she_site_month",
        )

    def test_already_installed(self):
        self.f.db.sql.return_value = [
            SimpleNamespace(non_unique=0, column_name=c) for c in migration.COLUMNS
        ]
        migration.execute()
        self.f.db.add_unique.assert_not_called()

    def test_duplicates_kept_and_retry(self):
        groups = [
            SimpleNamespace(site=s, reporting_month="2026-12-01", total=2)
            for s in ("Gwab", "Koppie")
        ]
        self.f.db.sql.side_effect = [[], groups, [], []]
        with redirect_stdout(StringIO()) as output:
            migration.execute()
        self.f.throw.assert_not_called()
        self.f.log_error.assert_called_once()
        self.f.db.add_unique.assert_not_called()
        self.f.db.delete.assert_not_called()
        self.f.db.set_value.assert_not_called()
        for call in self.f.db.sql.call_args_list:
            self.assertTrue(call.args[0].strip().startswith("SELECT"))
        for row in groups:
            self.assertIn(row.site, output.getvalue())
            self.assertIn(row.site, self.f.log_error.call_args.kwargs["message"])
        migration.execute()
        self.f.db.add_unique.assert_called_once()

    def test_unexpected_index_never_overwritten(self):
        self.f.db.sql.return_value = [SimpleNamespace(non_unique=1, column_name="site")]
        with self.assertRaises(ValueError):
            migration.execute()
        self.f.db.add_unique.assert_not_called()


if __name__ == "__main__":
    main()
