frappe.query_reports["Incident Analysis Master Report"] = {
	onload: function (report) {
		report.page.wrapper.addClass("incident-analysis-master-report");
		if (!report.incident_style_route_handler) {
			report.incident_style_route_handler = () => {
				const route = frappe.get_route();
				report.page.wrapper.toggleClass(
					"incident-analysis-master-report",
					route[route.length - 1] === "Incident Analysis Master Report"
				);
			};
			frappe.router.on("change", report.incident_style_route_handler);
		}
		toggle_specialist_filters(report);
		set_incident_section_titles(report);
		report.filters.forEach((filter) => {
			const wrapper = $(filter.wrapper);
			if (wrapper.find(".incident-filter-label").length) return;
			const id = "incident-filter-" + filter.df.fieldname;
			wrapper.find("input, select").first().attr("id", id);
			$("<label>", { class: "incident-filter-label", for: id })
				.text(__(filter.df.label))
				.prependTo(wrapper);
		});
	},

	get_chart_data: function () {
		const report = frappe.query_report;
		const chart = report.raw_data.chart;
		if (!chart || !chart.data) return chart;
		// Canvas charts need a palette; the stylesheet owns the colour value.
		const color = getComputedStyle(report.page.wrapper[0])
			.getPropertyValue("--incident-orange")
			.trim();
		return Object.assign({}, chart, { colors: [color] });
	},

	get_datatable_options: function (options) {
		return Object.assign(options, { layout: "fluid" });
	},

	after_datatable_render: function (datatable) {
		// Keep the row-number column compact when distributing the available width.
		datatable.datamanager.getColumnById("_rowIndex").resizable = false;
		datatable.setDimensions();
		datatable.style.onWindowResize();
		set_incident_section_titles(frappe.query_report);
	},

	filters: [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.year_start(),
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.year_end(),
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "site",
			label: __("Site"),
			fieldtype: "Link",
			options: "Branch",
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "region",
			label: __("Region"),
			fieldtype: "Link",
			options: "Area Setup",
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "departmentx",
			label: __("Department"),
			fieldtype: "Link",
			options: "Department",
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "shift",
			label: __("Shift"),
			fieldtype: "Select",
			options: "\nDay 1\nDay 2\nDay 3\nNight 1\nNight 2\nNight 3",
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "report_mode",
			label: __("Report Mode"),
			fieldtype: "Select",
			reqd: 1,
			default: "Nature of Injury",
			options:
				"\nNature of Injury\nType of Damage\nBody Part\nTask\nType of Incident\nShift Summary\nDay of Week\nDay of Month\nHour of Day\nIncident Type\nSeverity",
			on_change: function () {
				toggle_specialist_filters(frappe.query_report);
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "layout",
			label: __("Layout"),
			fieldtype: "Select",
			reqd: 1,
			default: "Summary",
			options: "\nSummary\nMonthly\nYearly\nMatrix",
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "nature_of_injury_filter",
			label: __("Nature of Injury"),
			fieldtype: "Link",
			options: "Injury Nature",
			hidden: 0,
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "type_of_damage_filter",
			label: __("Type of Damage"),
			fieldtype: "Link",
			options: "Equipment Damages",
			hidden: 1,
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "body_part_filter",
			label: __("Body Part"),
			fieldtype: "Link",
			options: "Body Part Impacted",
			hidden: 1,
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "task_filter",
			label: __("Task"),
			fieldtype: "Link",
			options: "Classify the Task",
			hidden: 1,
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "type_of_incident_filter",
			label: __("Type of Incident"),
			fieldtype: "Link",
			options: "Classify Incident",
			hidden: 1,
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "severity_filter",
			label: __("Severity"),
			fieldtype: "Link",
			options: "Severity Classification",
			hidden: 1,
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
	],
};

function toggle_specialist_filters(report) {
	const mode = report.get_filter_value("report_mode");

	const visibility = {
		nature_of_injury_filter: mode === "Nature of Injury",
		type_of_damage_filter: mode === "Type of Damage",
		body_part_filter: mode === "Body Part",
		task_filter: mode === "Task",
		type_of_incident_filter: mode === "Type of Incident",
		severity_filter: mode === "Severity",
	};

	Object.keys(visibility).forEach((fieldname) => {
		report.toggle_filter_display(fieldname, visibility[fieldname]);

		if (!visibility[fieldname]) {
			report.set_filter_value(fieldname, "");
		}
	});
}

function set_incident_section_titles(report) {
	const mode = report.get_filter_value("report_mode");
	report.$chart.attr("data-section-title", __("Top Incident Categories ({0})", [__(mode)]));
	report.$report.attr("data-section-title", __("Incident Breakdown – {0}", [__(mode)]));
}
