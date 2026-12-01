// Copyright (c) 2026, BuFf0k and contributors
// For license information, please see license.txt

frappe.ui.form.on("Safety Legal Appointment", {
	setup(frm) {
		// Only submitted statutory / regulation references can be appointed under.
		frm.set_query("appointment_reference", () => ({ filters: { docstatus: 1 } }));
	},

	appointment_type(frm) {
		frm.set_value("appointment_reference", null);
	},
});
