# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

"""Document Register's old Text Editor `contents` -> the new editor format.

Best effort (see document_wording.lines_from_html): the legacy HTML is kept
untouched in `contents`, so a draft can be re-imported from the form's
"Import Legacy Contents" button after any manual fix-up. Records that already
have editor contents are skipped, so re-running is harmless.
"""

import frappe

from safety.safety.doctype.document_register import document_wording as wording


def execute():
	rows = frappe.get_all(
		"Document Register",
		filters={"contents": ["is", "set"]},
		fields=["name", "contents", "document_wording"],
	)
	for row in rows:
		if row.document_wording and wording.has_content(wording.parse_wording(row.document_wording)):
			continue
		lines = wording.lines_from_html(row.contents)
		if not wording.has_content(lines):
			continue
		frappe.db.set_value(
			"Document Register",
			row.name,
			{"document_wording": wording.dump_delta(lines), "document_markdown": wording.to_markdown(lines)},
			update_modified=False,
		)
