// Copyright (c) 2026, BuFf0k and contributors
// For license information, please see license.txt

const LAD_METHOD = "safety.safety.page.legal_appointments_dashboard.legal_appointments_dashboard";

const APPOINTMENT_COLOURS = { Expired: "red", Expiring: "orange", "Not Yet Valid": "blue", Active: "green" };
const REPORTING_COLOURS = {
	Overdue: "red",
	"Due Soon": "orange",
	"No Frequency Set": "yellow",
	"Up to Date": "green",
	"Not Required": "gray",
};

frappe.pages["legal-appointments-dashboard"].on_page_load = function (wrapper) {
	new LegalAppointmentsDashboard(wrapper);
};

class LegalAppointmentsDashboard {
	constructor(wrapper) {
		this.page = frappe.ui.make_app_page({
			parent: wrapper,
			title: __("Legal Appointments Dashboard"),
			single_column: true,
		});
		this.data = { rows: [] };
		this.ensure_css();
		this.make_filters();
		this.$cards = $('<div class="lad-cards"></div>').appendTo(this.page.main);
		this.$table = $('<div class="lad-table-wrap"></div>').appendTo(this.page.main);
		this.page.set_primary_action(__("Refresh"), () => this.refresh(), "refresh");
		this.refresh();
	}

	make_filters() {
		this.filters = {
			company: this.page.add_field({
				fieldname: "company",
				label: __("Company"),
				fieldtype: "Link",
				options: "Company",
				change: () => this.refresh(),
			}),
			appointment_status: this.page.add_field({
				fieldname: "appointment_status",
				label: __("Appointment Status"),
				fieldtype: "Select",
				options: ["", "Active", "Expiring", "Expired", "Not Yet Valid"],
				change: () => this.render(),
			}),
			reporting_status: this.page.add_field({
				fieldname: "reporting_status",
				label: __("Reporting Status"),
				fieldtype: "Select",
				options: ["", "Overdue", "Due Soon", "Up to Date", "No Frequency Set", "Not Required"],
				change: () => this.render(),
			}),
			search: this.page.add_field({
				fieldname: "search",
				label: __("Search appointee or appointment"),
				fieldtype: "Data",
				change: () => this.render(),
			}),
		};
		this.filters.search.$input.on("input", frappe.utils.debounce(() => this.render(), 250));
	}

	refresh() {
		this.$table.html(`<div class="text-muted lad-empty">${__("Loading…")}</div>`);
		frappe
			.xcall(`${LAD_METHOD}.get_dashboard_data`, { company: this.filters.company.get_value() || null })
			.then((data) => {
				this.data = data;
				this.render();
			});
	}

	visible_rows() {
		const appointment_status = this.filters.appointment_status.get_value();
		const reporting_status = this.filters.reporting_status.get_value();
		const term = (this.filters.search.get_value() || "").toLowerCase();
		return this.data.rows.filter(
			(r) =>
				(!appointment_status || r.appointment_status === appointment_status) &&
				(!reporting_status || r.reporting_status === reporting_status) &&
				(!term ||
					[r.employee_name, r.employee, r.designation, r.legal_appointment]
						.join(" ")
						.toLowerCase()
						.includes(term))
		);
	}

	render() {
		this.render_cards();
		this.render_table(this.visible_rows());
	}

	render_cards() {
		const rows = this.data.rows;
		const count = (fn) => rows.filter(fn).length;
		const settings = this.data.settings || {};
		const cards = [
			{ label: __("Appointees"), value: new Set(rows.map((r) => r.appointee)).size },
			{
				label: __("Appointments Held"),
				value: count((r) => ["Active", "Expiring"].includes(r.appointment_status)),
				filter: ["appointment_status", "Active"],
			},
			{
				label: __("Expiring ≤ {0} days", [settings.expiring_within_days]),
				value: count((r) => r.appointment_status === "Expiring"),
				colour: "orange",
				filter: ["appointment_status", "Expiring"],
			},
			{
				label: __("Expired"),
				value: count((r) => r.appointment_status === "Expired"),
				colour: "red",
				filter: ["appointment_status", "Expired"],
			},
			{
				label: __("Reporting Overdue"),
				value: count((r) => r.reporting_status === "Overdue"),
				sub: __("{0} reports outstanding", [rows.reduce((n, r) => n + (r.outstanding || 0), 0)]),
				colour: "red",
				filter: ["reporting_status", "Overdue"],
			},
			{
				label: __("Due ≤ {0} days", [settings.due_soon_within_days]),
				value: count((r) => r.reporting_status === "Due Soon"),
				colour: "orange",
				filter: ["reporting_status", "Due Soon"],
			},
			{
				label: __("Reporting Up to Date"),
				value: count((r) => r.reporting_status === "Up to Date"),
				colour: "green",
				filter: ["reporting_status", "Up to Date"],
			},
		];
		this.$cards.empty();
		cards.forEach((card) => {
			const $card = $(`
				<div class="lad-card ${card.filter ? "clickable" : ""}">
					<div class="lad-card-label">${frappe.utils.escape_html(card.label)}</div>
					<div class="lad-card-value ${card.colour ? `lad-${card.colour}` : ""}">${card.value}</div>
					${card.sub ? `<div class="lad-card-sub">${frappe.utils.escape_html(card.sub)}</div>` : ""}
				</div>`).appendTo(this.$cards);
			if (card.filter) {
				$card.on("click", () => {
					this.filters.appointment_status.set_value("");
					this.filters.reporting_status.set_value("");
					this.filters[card.filter[0]].set_value(card.filter[1]);
				});
			}
		});
	}

	render_table(rows) {
		if (!this.data.rows.length) {
			this.$table.html(
				`<div class="text-muted lad-empty">${__("No submitted Safety Legal Appointees yet.")}</div>`
			);
			return;
		}
		if (!rows.length) {
			this.$table.html(`<div class="text-muted lad-empty">${__("Nothing matches these filters.")}</div>`);
			return;
		}
		const e = frappe.utils.escape_html;
		const date = (d) => (d ? frappe.datetime.str_to_user(d) : "");
		const link = (doctype, name, label) =>
			`<a href="/desk/${frappe.router.slug(doctype)}/${encodeURIComponent(name)}">${e(label || name)}</a>`;
		const pill = (text, colour, sub) =>
			`<span class="indicator-pill ${colour}"><span>${e(__(text))}</span></span>${
				sub ? `<div class="lad-sub">${e(sub)}</div>` : ""
			}`;

		const body = rows
			.map((r, i) => {
				const validity = r.valid_to
					? `${date(r.valid_from)} – ${date(r.valid_to)}`
					: `${date(r.valid_from)} – <span class="text-muted">${__("No end date")}</span>`;
				const days =
					r.days_left == null
						? ""
						: r.days_left < 0
						? __("{0} days ago", [-r.days_left])
						: __("{0} days left", [r.days_left]);
				const reporting_sub =
					r.reporting_status === "Overdue"
						? __("{0} outstanding, since {1}", [r.outstanding, date(r.next_due)])
						: r.next_due
						? __("Next due {0}", [date(r.next_due)])
						: "";
				const can_report = r.must_report && (this.data.can_report_for_all || r.is_own);
				return `
				<tr>
					<td>${link("Safety Legal Appointee", r.appointee, r.employee_name)}
						<div class="lad-sub">${e(r.designation || "")}${r.designation ? " · " : ""}${e(r.employee)}</div></td>
					<td>${link("Safety Legal Appointment", r.legal_appointment)}
						${r.has_signed_appointment ? "" : `<div class="lad-sub lad-orange">${__("No signed appointment attached")}</div>`}</td>
					<td class="lad-nowrap">${validity}</td>
					<td>${pill(r.appointment_status, APPOINTMENT_COLOURS[r.appointment_status], days)}</td>
					<td>${e(r.reporting_freq ? __(r.reporting_freq) : "—")}</td>
					<td class="lad-nowrap">${date(r.last_report_date) || (r.must_report ? `<span class="text-muted">${__("Never")}</span>` : "")}</td>
					<td>${pill(r.reporting_status, REPORTING_COLOURS[r.reporting_status], reporting_sub)}</td>
					<td class="lad-nowrap">${r.reports_submitted}${
						r.reports_draft ? ` <span class="text-muted">(+${r.reports_draft} ${__("draft")})</span>` : ""
					}</td>
					<td>${can_report ? `<button class="btn btn-xs btn-default" data-row="${i}">${__("New Report")}</button>` : ""}</td>
				</tr>`;
			})
			.join("");

		this.$table.html(`
			<table class="table lad-table">
				<thead><tr>
					<th>${__("Appointee")}</th><th>${__("Appointment")}</th><th>${__("Valid")}</th>
					<th>${__("Appointment Status")}</th><th>${__("Frequency")}</th><th>${__("Last Report")}</th>
					<th>${__("Reporting Status")}</th><th>${__("Reports")}</th><th></th>
				</tr></thead>
				<tbody>${body}</tbody>
			</table>`);
		this.$table.find("button[data-row]").on("click", (ev) => {
			const r = rows[Number($(ev.currentTarget).attr("data-row"))];
			frappe.new_doc("Safety Statutory Report", { appointee: r.appointee, legal_appointment: r.legal_appointment });
		});
	}

	ensure_css() {
		if (document.getElementById("lad-styles")) return;
		$(`<style id="lad-styles">
			.lad-cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 12px; margin: 8px 15px 16px; }
			.lad-card { background: var(--card-bg); border: 1px solid var(--border-color); border-radius: var(--border-radius-md); padding: 12px 14px; }
			.lad-card.clickable { cursor: pointer; }
			.lad-card.clickable:hover { border-color: var(--gray-400); }
			.lad-card-label { font-size: var(--text-sm); color: var(--text-muted); }
			.lad-card-value { font-size: 1.75rem; font-weight: 600; line-height: 1.3; }
			.lad-card-sub { font-size: var(--text-xs); color: var(--text-muted); }
			.lad-red { color: var(--red-600); } .lad-orange { color: var(--orange-600); } .lad-green { color: var(--green-600); }
			.lad-table-wrap { overflow-x: auto; margin: 0 15px 15px; background: var(--card-bg); border: 1px solid var(--border-color); border-radius: var(--border-radius-md); }
			.lad-table { margin: 0; font-size: var(--text-sm); }
			.lad-table th { white-space: nowrap; color: var(--text-muted); font-weight: 500; }
			.lad-table td { vertical-align: top; }
			.lad-sub { font-size: var(--text-xs); color: var(--text-muted); margin-top: 2px; }
			.lad-nowrap { white-space: nowrap; }
			.lad-empty { padding: 24px; text-align: center; }
		</style>`).appendTo(document.head);
	}
}
