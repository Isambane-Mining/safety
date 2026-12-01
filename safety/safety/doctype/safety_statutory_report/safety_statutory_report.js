// Copyright (c) 2026, BuFf0k and contributors
// For license information, please see license.txt

const SSR_METHOD = "safety.safety.doctype.safety_statutory_report.safety_statutory_report";
const SNAPSHOT_FIELDS = [
	"reporting_freq",
	"appointment_valid_from",
	"appointment_valid_to",
	"appointment_type",
	"appointment_reference",
	"statute",
	"statutory_reference",
	"regulation",
	"regulation_reference",
];

frappe.ui.form.on("Safety Statutory Report", {
	setup(frm) {
		frm.set_query("legal_appointment", () => ({
			query: `${SSR_METHOD}.carried_appointments_query`,
			filters: { appointee: frm.doc.appointee },
		}));
		// Only a Safety Manager reports for someone else.
		frm.set_query("appointee", () =>
			is_manager() ? { filters: { docstatus: 1 } } : { filters: { docstatus: 1, name: ["in", frm.__own_appointees || [""]] } }
		);
	},

	async onload(frm) {
		if (frm.doc.docstatus !== 0 || !frappe.model.can_create("Safety Statutory Report")) return;
		frm.__own_appointees = await frappe.xcall(`${SSR_METHOD}.get_own_appointees`);
		// Filing their own report: start with their own record.
		if (frm.is_new() && !frm.doc.appointee && frm.__own_appointees.length === 1) {
			frm.set_value("appointee", frm.__own_appointees[0]);
		}
	},

	appointee(frm) {
		frm.set_value("legal_appointment", null);
	},

	legal_appointment(frm) {
		refresh_snapshot(frm);
	},

	submission_date(frm) {
		refresh_snapshot(frm);
	},
});

function is_manager() {
	return frappe.user.has_role(["Safety Manager", "System Manager"]) || frappe.session.user === "Administrator";
}

function refresh_snapshot(frm) {
	if (frm.doc.docstatus !== 0) return;
	if (!frm.doc.appointee || !frm.doc.legal_appointment) {
		SNAPSHOT_FIELDS.forEach((f) => frm.set_value(f, null));
		return;
	}
	frappe
		.xcall(`${SSR_METHOD}.get_snapshot`, {
			appointee: frm.doc.appointee,
			legal_appointment: frm.doc.legal_appointment,
			submission_date: frm.doc.submission_date,
		})
		.then((snapshot) => {
			SNAPSHOT_FIELDS.forEach((f) => frm.set_value(f, snapshot[f] || null));
			frm.dashboard.clear_comment();
			if (!snapshot.carried) {
				frm.dashboard.add_comment(
					__("The appointee did not carry this appointment on the Date of Submission."),
					"orange",
					true
				);
			}
		});
}
