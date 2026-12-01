// Copyright (c) 2026, BuFf0k and contributors
// For license information, please see license.txt

const DOCUMENT_REGISTER_METHOD = "safety.safety.doctype.document_register.document_register";

frappe.ui.form.on("Document Register", {
	async refresh(frm) {
		await frappe.require("document_register_editor.bundle.js");
		const editor = await safety.document_register_editor.attach(frm);
		if (editor) {
			editor.on_after_change = frappe.utils.debounce(() => sync_markdown_from_editor(frm), 600);
		}
		add_legacy_import_button(frm);
	},

	effective_from(frm) {
		set_revision_date(frm);
	},

	document_subclass(frm) {
		set_revision_date(frm);
	},

	// Markdown tab -> editor, unless this change is the editor's own echo.
	document_markdown: frappe.utils.debounce((frm) => {
		const markdown = frm.doc.document_markdown || "";
		if (markdown === frm.__drw_markdown_from_editor || frm.doc.docstatus !== 0) return;
		frappe
			.xcall(`${DOCUMENT_REGISTER_METHOD}.markdown_to_wording`, { document_markdown: markdown })
			.then(({ document_wording, errors }) => {
				const editor = frm.__drw_editor;
				if (editor) {
					editor.set_value(document_wording);
					editor.last_synced = document_wording;
				}
				frm.set_value("document_wording", document_wording);
				frm.dashboard.clear_comment();
				if (errors.length) {
					frm.dashboard.add_comment(errors.join("<br>"), "orange", true);
				}
			});
	}, 800),
});

function sync_markdown_from_editor(frm) {
	frappe
		.xcall(`${DOCUMENT_REGISTER_METHOD}.wording_to_markdown`, { document_wording: frm.doc.document_wording })
		.then((markdown) => {
			frm.__drw_markdown_from_editor = markdown;
			if (markdown !== frm.doc.document_markdown) frm.set_value("document_markdown", markdown);
		});
}

// Drafts that still only have the old Text Editor contents can convert them.
function add_legacy_import_button(frm) {
	if (frm.is_new() || frm.doc.docstatus !== 0 || !frm.doc.contents || !frm.perm[0]?.write) return;
	frm.add_custom_button(__("Import Legacy Contents"), () => {
		const run = () =>
			frappe
				.xcall(`${DOCUMENT_REGISTER_METHOD}.import_legacy_contents`, { name: frm.doc.name })
				.then((document_wording) => {
					const editor = frm.__drw_editor;
					if (editor) {
						editor.set_value(document_wording);
						editor.last_synced = document_wording;
					}
					frm.set_value("document_wording", document_wording);
					sync_markdown_from_editor(frm);
					frm.scroll_to_field("contents_editor");
					frappe.show_alert({
						message: __("Imported. Check the numbering and footnotes, then save."),
						indicator: "green",
					});
				});
		const has_wording = (JSON.parse(frm.doc.document_wording || '{"ops":[]}').ops || []).length > 1;
		if (has_wording) {
			frappe.confirm(__("Replace the current Document Contents with the imported legacy contents?"), run);
		} else {
			run();
		}
	});
}

function set_revision_date(frm) {
	if (!frm.doc.effective_from || !frm.doc.document_subclass) {
		frm.set_value("revision_date", null);
		return;
	}

	frappe.db.get_value(
		"Document Register Subclass",
		frm.doc.document_subclass,
		"valid_for"
	).then((r) => {
		const valid_for = parseInt(r.message?.valid_for || 0, 10);

		if (valid_for <= 0) {
			frm.set_value("revision_date", null);
			return;
		}

		let revision_date = frappe.datetime.add_months(frm.doc.effective_from, valid_for);
		revision_date = frappe.datetime.add_days(revision_date, -1);

		frm.set_value("revision_date", revision_date);
	});
}