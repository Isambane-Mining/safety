frappe.pages["safety-dashboard"].on_page_load = function (wrapper) {
  const page = frappe.ui.make_app_page({
    parent: wrapper,
    title: "Safety Dashboard",
    single_column: true
  });

  const root = document.createElement("div");
  root.className = "isd-wrap hod-performance-dashboard isd-safety-presentation";
  page.main[0].appendChild(root);

  let lastData = null;

  // SAFETY DASHBOARD FILTERS START

  const endDateFilter = page.add_field({
    fieldname: "to_date",
    label: __("End Date"),
    fieldtype: "Date",
    reqd: 1,
    default: frappe.datetime.get_today(),
    change: () => load()
  });

  const sitesFilter = page.add_field({
    fieldname: "site",
    label: __("Sites"),
    fieldtype: "MultiSelectList",
    get_data: function (txt) {
      return frappe.db.get_link_options("Branch", txt);
    },
    change: () => load()
  });

  const summaryTypeFilter = page.add_field({
    fieldname: "summary_type",
    label: __("Summary Type"),
    fieldtype: "Select",
    options: [
      "LTIFR Performance",
      "LTI Free Days",
      "Scratch Free Days",
      "Safety Overview"
    ],
    default: "LTIFR Performance",
    reqd: 1,
    change: () => load()
  });

  const operationFilter = page.add_field({
    fieldname: "operation",
    label: __("Operation"),
    fieldtype: "Select",
    options: [
      "Mining",
      "Workshop",
      "Mining and Workshop"
    ],
    default: "Mining and Workshop",
    reqd: 1,
    change: () => load()
  });

  function getSafetyFilters() {
    return {
      to_date:
        endDateFilter.get_value() ||
        frappe.datetime.get_today(),

      site: sitesFilter.get_value() || [],

      summary_type:
        summaryTypeFilter.get_value() ||
        "LTIFR Performance",

      operation:
        operationFilter.get_value() ||
        "Mining and Workshop"
    };
  }

  // SAFETY DASHBOARD FILTERS END

  page.add_inner_button(__("Export PNG"), () => export_png(root), __("Export"));
  page.add_inner_button(__("Export Excel"), () => export_excel(getSafetyFilters()), __("Export"));

  // ---------------------------
  // On-the-hour refresh helpers
  // ---------------------------
  let refreshTimer = null;

  function ms_until_next_hour() {
    const now = new Date();
    const next = new Date(now);
    next.setMinutes(0, 0, 0);
    next.setHours(now.getHours() + 1);
    return Math.max(0, next.getTime() - now.getTime());
  }

  function schedule_on_the_hour_refresh(loadFn) {
    // Clear any existing timer(s)
    if (refreshTimer) {
      clearTimeout(refreshTimer);
      refreshTimer = null;
    }

    const wait = ms_until_next_hour();

    // First tick aligns to next whole hour,
    // then we re-schedule again so it stays aligned even if load time varies.
    refreshTimer = setTimeout(async () => {
      try {
        await loadFn();
      } finally {
        schedule_on_the_hour_refresh(loadFn);
      }
    }, wait);
  }

  // SAFETY DASHBOARD STALE LOAD PROTECTION V1
  let safetyLoadVersion = 0;

  async function load() {
    const currentLoad = ++safetyLoadVersion;
    root.innerHTML = `<div class="isd-loading">Loading…</div>`;

    const r = await frappe.call({
      method: "safety.safety.page.safety_dashboard.safety_dashboard.get_she_dashboard_snapshot",
      args: { filters: getSafetyFilters() }
    });

    if (currentLoad !== safetyLoadVersion) return;

    const payload = r.message || {};
    lastData = payload;
    const rows = payload.rows || {};
    const authorizedSites = Array.isArray(payload.sites)
      ? payload.sites
      : [];
    const complexBySite = payload.complex_by_site || {};
    const colorBySite = payload.color_by_site || {};
    const companyColor = (payload.company_colour || "").trim();

    const companyRow = rows["Company"] || null;

    // SAFETY COMPLEX GROUPING START
    // Membership and order come from Site Start Dates.
    const groups = Object.create(null);

    const allowedSites = new Set(authorizedSites);

    const orderedSites = [...new Set([
      ...(payload.site_order || []),
      ...authorizedSites
    ])].filter(site =>
      allowedSites.has(site) && site !== "Company"
    );

    const displayComplex = site => {
      const value = String(
        complexBySite[site] || "Other"
      ).trim() || "Other";

      return ["Middelburg", "Ermelo"].includes(value)
        ? `${value} Complex`
        : value;
    };

    const workshopNames = orderedSites.filter(
      site => displayComplex(site) === "Workshop"
    );

    orderedSites.forEach(site => {
      const complex = displayComplex(site);

      if (!groups[complex]) groups[complex] = [];

      groups[complex].push(site);
    });

    const preferredComplexOrder = [
      "Middelburg Complex",
      "Ermelo Complex",
      "Workshop",
      "Other"
    ];

    const complexNames = [
      ...preferredComplexOrder,
      ...Object.keys(groups)
        .filter(name =>
          !preferredComplexOrder.includes(name)
        )
        .sort((a, b) => a.localeCompare(b))
    ].filter(name => groups[name]?.length);

    // SAFETY COMPLEX GROUPING END

    // SAFETY PRESENTATION LAYOUT START
    root.innerHTML = "";

    // Production-style presentation header.
    const header = document.createElement("div");
    header.className = "hod-brand";

    const logo = document.createElement("img");
    logo.src = "/assets/is_production/images/isambane_logo.png";
    logo.alt = "Isambane Mining";

    const title = document.createElement("h2");
    title.textContent = "Isambane SHE Performance";

    header.appendChild(logo);
    header.appendChild(title);
    root.appendChild(header);

    // Reporting period.
    const period = document.createElement("div");
    period.className = "hod-period";

    const dateLabel = document.createElement("strong");
    dateLabel.textContent =
      __("Reporting Date") + ": " + getSafetyFilters().to_date;

    period.appendChild(dateLabel);
    root.appendChild(period);

    // SAFETY COMPACT SUMMARY START
    const selectedSummary = summaryTypeFilter.get_value();

    const summaryFields = {
      "LTI Free Days": "lti_free_days",
      "Scratch Free Days": "tif_days"
    };

    const metricField = summaryFields[selectedSummary];

    // SAFETY OVERVIEW SITE LTIFR GRAPHS V1
    const sitePanels = new Map();
    const renderSiteCards = () => {
    // Site cards grouped by mining complex.
    const siteContainer = document.createElement("div");
    siteContainer.className = "isd-presentation-sites";

    complexNames.forEach(complex => {
      const section = document.createElement("section");
      section.className = "isd-presentation-section";

      const heading = document.createElement("div");
      heading.className = "hod-domain-heading";

      const headingTitle = document.createElement("h3");
      headingTitle.textContent = complex.toUpperCase();

      heading.appendChild(headingTitle);

      // SAFETY COMPLEX LEGEND START
      const legend = document.createElement("div");
      legend.className = "isd-complex-legend";

      const legendItems = [
        ["neutral", __("Informational")],
        ["good", __("Within Target")],
        ["bad", __("Above Target")]
      ];

      legendItems.forEach(([tone, label]) => {
        const item = document.createElement("span");
        item.className = "isd-complex-legend-item";

        const dot = document.createElement("span");
        dot.className = "isd-complex-legend-dot";
        dot.classList.add("isd-kpi--" + tone);

        const text = document.createElement("span");
        text.textContent = label;

        item.appendChild(dot);
        item.appendChild(text);
        legend.appendChild(item);
      });

      heading.appendChild(legend);
      // SAFETY COMPLEX LEGEND END

      section.appendChild(heading);

      const cards = document.createElement("div");
      cards.className = "isd-presentation-site-grid";

      (groups[complex] || []).forEach(site => {
        // Reuse Monthly SHE YTD rates independently of
        // Safe Days start-date configuration.
        const metrics = payload.she_metrics || {};
        const reportingMonths = metrics.months || [];
        const currentMonth =
          reportingMonths[reportingMonths.length - 1];

        const row = {
          ...(rows[site] || {}),
          ltifr_target:
            metrics.ltifr_targets?.[site] ??
            rows[site]?.ltifr_target ??
            null,
          ltifr:
            metrics.ytd_rates?.[site]?.[currentMonth] ??
            null,
          ltifr_provisional:
            metrics.ytd_provisional?.[site]?.[currentMonth]
            === true
        };

        const siteColor = (colorBySite[site] || "").trim();

        const sitePanel = document.createElement("div");
        sitePanel.className = "isd-site-with-ltifr";
        sitePanel.classList.add("isd-site-stack");

        sitePanel.appendChild(
          render_site_card(site, row, siteColor)
        );

        cards.appendChild(sitePanel);
        sitePanels.set(site, sitePanel);
      });

      section.appendChild(cards);
      siteContainer.appendChild(section);
    });

    root.appendChild(siteContainer);

    };

    // SAFETY COMBINED OVERVIEW THREE SECTIONS V1
    const combinedOverview =
      selectedSummary === "Safety Overview" &&
      getSafetyFilters().operation === "Mining and Workshop";

    // SAFETY LTIFR GRAPH START
    if (
      selectedSummary === "LTIFR Performance" ||
      selectedSummary === "Safety Overview"
    ) {
      // SAFETY COMBINED SINGLE KPI CARD V1
      if (combinedOverview) {
        // The Workshop sites have no reporting start dates.
        // Do not sum site safe-day counters or use the
        // incomplete Company row as a combined result.
        const missing = __("Missing Data");

        // SAFETY COMBINED KPI COMPANY DATA V1
        // Company streaks are calculated from merged
        // incident records, not sums of site-day counters.
        // The backend only exposes Company when permitted.
        const companySummary = rows["Company"] || {};

        const availableValue = value =>
          value === null ||
          value === undefined ||
          value === ""
            ? missing
            : value;

        const combinedRow = {
          ltifr_target: availableValue(
            companySummary.ltifr_target
          ),

          ltifr: availableValue(
            payload.she_metrics?.combined_ytd
          ),

          tif_days: availableValue(
            companySummary.tif_days
          ),
          lti_free_days: availableValue(
            companySummary.lti_free_days
          ),
          mtc_days: availableValue(
            companySummary.mtc_days
          ),
          fac_days: availableValue(
            companySummary.fac_days
          ),
          pdi_days: availableValue(
            companySummary.pdi_days
          )
        };
        // END SAFETY COMBINED KPI COMPANY DATA V1

        const siteContainer = document.createElement("div");
        siteContainer.className = "isd-presentation-sites";

        const section = document.createElement("section");
        section.className = "isd-presentation-section";

        const cards = document.createElement("div");
        cards.className = "isd-presentation-site-grid";
        cards.classList.add("isd-single-column");

        const card = render_site_card(
          "Mining and Workshop",
          combinedRow,
          companyColor
        );

        card.classList.add("isd-combined-card");
        cards.appendChild(card);
        section.appendChild(cards);
        siteContainer.appendChild(section);
        root.appendChild(siteContainer);

      } else if (selectedSummary === "Safety Overview") {
        renderSiteCards();
      }
      // END SAFETY COMBINED SINGLE KPI CARD V1
      const chartData = payload.she_metrics || {};

      // SAFETY WORKSHOP OVERVIEW PANELS V1
      // Create overview panels for authorized incident-only
      // sites that have no Site Safe Days configuration.
      // Keep individual Workshop cards out of combined mode.
      if (
        selectedSummary === "Safety Overview" &&
        !combinedOverview
      ) {
        const missingSites = Object.keys(
          chartData.by_site || {}
        ).filter(site => !sitePanels.has(site));

        if (missingSites.length) {
          const siteContainer = root.querySelector(
            ".isd-presentation-sites"
          );

          if (!siteContainer) {
            throw new Error(
              "Safety Overview site container not found."
            );
          }

          const section = document.createElement("section");
          section.className = "isd-presentation-section";

          const heading = document.createElement("div");
          heading.className = "hod-domain-heading";

          const headingTitle = document.createElement("h3");
          headingTitle.textContent = __("WORKSHOP");
          heading.appendChild(headingTitle);
          section.appendChild(heading);

          const cards = document.createElement("div");
          cards.className = "isd-presentation-site-grid";

          missingSites.forEach(site => {
            const panel = document.createElement("div");
            panel.className = "isd-site-with-ltifr";
            panel.classList.add("isd-site-stack");

            // SAFETY WORKSHOP MISSING DATA KPI V1
            // These sites have no configured safe-day start date.
            // Do not convert unavailable calculations into zero.
            const card = document.createElement("div");
            card.className = "isd-workshop-overview-card";
            card.classList.add("isd-workshop-card");

            const title = document.createElement("div");
            title.textContent = site;
            title.classList.add("isd-workshop-title");

            card.appendChild(title);

            const addTile = (parent, label, value) => {
              const tile = document.createElement("div");
              tile.classList.add("isd-missing-tile");

              const labelEl = document.createElement("div");
              labelEl.textContent = label;
              labelEl.classList.add("isd-missing-label");

              const valueEl = document.createElement("div");
              valueEl.textContent = value;
              valueEl.classList.add("isd-missing-value");

              tile.appendChild(labelEl);
              tile.appendChild(valueEl);
              parent.appendChild(tile);
            };

            const firstRow = document.createElement("div");
            firstRow.classList.add("isd-metrics-row");

            addTile(firstRow, "LTIFR TARGET",
              __("Missing Data"));
            addTile(firstRow, "LTIFR ACTUAL",
              __("Missing Data"));
            addTile(firstRow, "SCRATCH FREE DAYS",
              __("Missing Data"));

            card.appendChild(firstRow);

            const heading = document.createElement("div");
            heading.textContent = __("SAFE DAYS");
            heading.classList.add("isd-days-heading");

            card.appendChild(heading);

            const secondRow = document.createElement("div");
            secondRow.classList.add("isd-days-row");

            addTile(secondRow, "LTI",
              __("Missing Data"));
            addTile(secondRow, "MTC",
              __("Missing Data"));
            addTile(secondRow, "FA",
              __("Missing Data"));
            addTile(secondRow, "Property Damage - TMM",
              __("Missing Data"));

            card.appendChild(secondRow);
            panel.appendChild(card);
            // END SAFETY WORKSHOP MISSING DATA KPI V1

            cards.appendChild(panel);
            sitePanels.set(site, panel);
          });

          section.appendChild(cards);
          siteContainer.appendChild(section);
        }
      }
      // END SAFETY WORKSHOP OVERVIEW PANELS V1

      // Shared Monthly SHE reporting results.
      const ltifrHoursFailed = !payload.she_metrics;

      const combinedGraph =
        (
          selectedSummary === "LTIFR Performance" ||
          combinedOverview
        ) &&
        getSafetyFilters().operation === "Mining and Workshop";

      let ltifrActual = chartData.monthly_rates || {};

      if (combinedGraph) {
        const combinedName = "Mining and Workshop";

        chartData.by_site = {
          [combinedName]: chartData.combined_incidents || {}
        };

        // SAFETY COMBINED COMPANY LTIFR TARGET V1
        // Use the configured Company target, never an
        // average of individual site targets.
        // Company data is subject to backend permissions.
        const rawCompanyTarget =
          companyRow?.ltifr_target;

        const companyTargetValid =
          rawCompanyTarget !== null &&
          rawCompanyTarget !== undefined &&
          String(rawCompanyTarget).trim() !== "" &&
          Number.isFinite(Number(rawCompanyTarget)) &&
          Number(rawCompanyTarget) >= 0;

        chartData.ltifr_targets = {
          [combinedName]: companyTargetValid
            ? Number(rawCompanyTarget)
            : null
        };
        // END SAFETY COMBINED COMPANY LTIFR TARGET V1

        ltifrActual = {
          [combinedName]: chartData.combined_rates || {}
        };
      }

      if (currentLoad !== safetyLoadVersion) return;

      const allActualRates = Object.values(ltifrActual)
        .flatMap(values => Object.values(values))
        .filter(value =>
          typeof value === "number" &&
          Number.isFinite(value)
        );

      const months = chartData.months || [];
      const labels = chartData.labels || [];

      const graphContainer = document.createElement("div");
      graphContainer.className = "isd-ltifr-graphs";

      if (combinedOverview) {
        graphContainer.classList.add("isd-combined-graphs");
      }

      if (!months.length) {
        graphContainer.textContent = __("No reporting months available.");
      }

      // Separate incident-only reporting group.
      const chartGroups = combinedGraph
        ? {"Mining and Workshop": ["Mining and Workshop"]}
        : {...groups};

      const chartGroupNames = combinedGraph
        ? ["Mining and Workshop"]
        : complexNames;

      // SAFETY INDIVIDUAL SITE GRAPHS V2
      chartGroupNames.forEach(complex => {
        const sites = chartGroups[complex] || [];
        if (!sites.length || !months.length) return;

        // Show the complex heading once.
        const complexHeading = document.createElement("div");
        complexHeading.className =
          "hod-domain-heading isd-ltifr-complex-heading";

        const complexTitle = document.createElement("h3");
        complexTitle.textContent = complex.toUpperCase();

        complexHeading.appendChild(complexTitle);
        // SAFETY REMOVE COMBINED GRAPH GROUP HEADING V1
        // Hide only the redundant Mining and Workshop
        // heading above the combined LTIFR graph.
        if (
          complex !== "Mining and Workshop" &&
          (
            selectedSummary === "LTIFR Performance" ||
            sites.some(site => !sitePanels.has(site))
          )
        ) {
          graphContainer.appendChild(complexHeading);
        }

        // Each site gets its own graph.
        sites.forEach(site => {

        const section = document.createElement("section");
        section.className = "isd-ltifr-graph-section";

        const heading = document.createElement("div");
        heading.className = "hod-domain-heading";

        const headingTitle = document.createElement("h3");
        headingTitle.textContent =
          site === "Mining and Workshop"
            ? "LTIFR PERFORMANCE"
            : site.toUpperCase() + " - LTIFR PERFORMANCE";

        heading.appendChild(headingTitle);
        section.appendChild(heading);

        const chartHost = document.createElement("div");
        chartHost.className = "isd-ltifr-chart-host";

        const siteData = chartData.by_site?.[site] || {};

        const values = months.map(month =>
          Number(siteData[month] || 0)
        );

        const totalLti = values.reduce((a, b) => a + b, 0);

        const summary = document.createElement("div");
        summary.className = "isd-ltifr-graph-summary";

        const countLabel = document.createElement("strong");
        countLabel.textContent =
          __("Total LTIs") + ": " + totalLti;

        // Keep only Total LTIs in the summary bar.
        summary.appendChild(countLabel);

        section.appendChild(summary);

        // SAFETY THREE ITEM LTIFR LEGEND V1
        const legend = document.createElement("div");
        legend.className = "isd-lti-graph-legend";

        legend.classList.add("isd-graph-legend");

        const legendItems = [
          {
            label: __("Number of LTIs"),
            kind: "count"
          },
          {
            label: __("LTIFR Actual"),
            kind: "actual"
          },
          {
            label: __("LTIFR Target"),
            kind: "target"
          }
        ];

        legendItems.forEach(item => {
          const wrapper = document.createElement("span");
          wrapper.classList.add("isd-legend-item");

          const swatch = document.createElement("span");
          swatch.className = "isd-swatch isd-swatch-" + item.kind;

          const label = document.createElement("span");
          label.textContent = item.label;

          wrapper.appendChild(swatch);
          wrapper.appendChild(label);
          legend.appendChild(wrapper);
        });

        section.appendChild(legend);
        section.appendChild(chartHost);

        if (selectedSummary === "Safety Overview") {
          const panel = sitePanels.get(site);

          if (panel) {
            panel.appendChild(section);
          } else {
            graphContainer.appendChild(section);
          }
        } else {
          graphContainer.appendChild(section);
        }

        // Render after the chart container enters the page.
        if (
          selectedSummary === "LTIFR Performance" ||
          graphContainer.querySelector(".isd-ltifr-graph-section")
        ) {
          if (!graphContainer.parentNode) {
            root.appendChild(graphContainer);
          }
        }

        if (typeof frappe.Chart === "function") {
          // SAFETY LTI GRAPH PRESENTATION V1
          new frappe.Chart(chartHost, {
            type: "bar",
            height: 300,
            animate: 0,
            valuesOverPoints: 1,
            colors: [getComputedStyle(root).getPropertyValue("--isd-count").trim()],
            data: {
              labels: labels,
              datasets: [{
                name: __("No. of LTIs"),
                values: values
              }]
            },
            barOptions: {
              stacked: 0,
              spaceRatio: 0.5
            },
            axisOptions: {
              xAxisMode: "tick",
              yAxisMode: "span"
            },
            tooltipOptions: {
              formatTooltipY: d => String(d) + " LTIs"
            }
          });

          // SAFETY IN-CHART LTIFR TARGET V4
        // Overlay the independently scaled LTIFR target on
        // the existing monthly LTI chart without changing its data.

        const rawTarget = chartData.ltifr_targets?.[site];

        const hasTarget =
          rawTarget !== null &&
          rawTarget !== undefined &&
          String(rawTarget).trim() !== "" &&
          Number.isFinite(Number(rawTarget)) &&
          Number(rawTarget) >= 0;

        if (hasTarget) {
          const targetValue = Number(rawTarget);

          const allTargets = Object.values(
            chartData.ltifr_targets || {}
          )
            .filter(value =>
              value !== null &&
              value !== undefined &&
              String(value).trim() !== "" &&
              Number.isFinite(Number(value)) &&
              Number(value) >= 0
            )
            .map(Number);

          const ltifrScaleMax =
            Math.max(1, ...allTargets, ...allActualRates) * 1.2;

          chartHost.classList.add("isd-chart-host");

          const targetOverlay = document.createElement("div");
          targetOverlay.className = "isd-in-chart-target-overlay";
          targetOverlay.classList.add("isd-target-overlay");

          const targetLine = document.createElement("div");
          targetLine.classList.add("isd-target-line");

          const targetLabel = document.createElement("span");
          targetLabel.textContent =
            __("LTIFR Target") + ": " +
            targetValue.toFixed(2);

          targetLabel.classList.add("isd-target-label");

          const scaleTop = document.createElement("span");
          scaleTop.textContent = ltifrScaleMax.toFixed(2);
          scaleTop.classList.add("isd-target-scale");

          const scaleBottom = document.createElement("span");
          scaleBottom.textContent = "0.00";
          scaleBottom.classList.add("isd-target-scale");

          targetOverlay.appendChild(targetLine);
          targetOverlay.appendChild(targetLabel);
          targetOverlay.appendChild(scaleTop);
          targetOverlay.appendChild(scaleBottom);

          const positionTargetLine = () => {
            const svg = chartHost.querySelector("svg");
            if (!svg) return false;

            const hostRect = chartHost.getBoundingClientRect();

            if (!hostRect.width || !hostRect.height) {
              return false;
            }

            const texts = Array.from(
              svg.querySelectorAll("text")
            );

            const firstMonth = texts.find(node =>
              node.textContent.trim() === labels[0]
            );

            const lastMonth = texts.find(node =>
              node.textContent.trim() === labels[labels.length - 1]
            );

            const axisTicks = texts.filter(node => {
              if (node.classList.contains("data-point-value")) {
                return false;
              }

              const value = node.textContent.trim();
              return /^\d+(\.\d+)?$/.test(value);
            });

            const zeroTick = axisTicks.find(node =>
              Number(node.textContent.trim()) === 0
            );

            const positiveTicks = axisTicks.filter(node =>
              Number(node.textContent.trim()) > 0
            );

            if (
              !firstMonth ||
              !lastMonth ||
              !zeroTick ||
              !positiveTicks.length
            ) {
              return false;
            }

            const centerX = node => {
              const r = node.getBoundingClientRect();
              return r.left + r.width / 2 - hostRect.left;
            };

            const centerY = node => {
              const r = node.getBoundingClientRect();
              return r.top + r.height / 2 - hostRect.top;
            };

            const left = centerX(firstMonth);
            const right = centerX(lastMonth);
            const bottom = centerY(zeroTick);

            const topTick = positiveTicks.reduce(
              (best, current) =>
                Number(current.textContent.trim()) >
                Number(best.textContent.trim())
                  ? current
                  : best
            );

            const top = centerY(topTick);

            if (
              !Number.isFinite(left) ||
              !Number.isFinite(right) ||
              !Number.isFinite(top) ||
              !Number.isFinite(bottom) ||
              right <= left ||
              bottom <= top
            ) {
              return false;
            }

            const targetY =
              bottom -
              (targetValue / ltifrScaleMax) *
              (bottom - top) -
              (targetValue === 0 ? 2 : 0);

            targetLine.style.setProperty("--isd-left", left + "px");
            targetLine.style.setProperty("--isd-top", targetY + "px");
            targetLine.style.setProperty("--isd-width", (right - left) + "px");

            targetLabel.style.setProperty("--isd-left", Math.max(left, right - 125) + "px");

            targetLabel.style.setProperty("--isd-top", Math.max(0, targetY - 23) + "px");

            scaleTop.style.setProperty("--isd-left", Math.min(hostRect.width - 30, right + 9) + "px");
            scaleTop.style.setProperty("--isd-top", (top - 7) + "px");

            scaleBottom.style.setProperty("--isd-left", Math.min(hostRect.width - 30, right + 9) + "px");
            scaleBottom.style.setProperty("--isd-top", (bottom - 7) + "px");

            if (!targetOverlay.isConnected) {
              chartHost.appendChild(targetOverlay);
            }

            return true;
          };

          // Frappe Charts renders its SVG asynchronously.
          // Wait for the SVG and its axis labels before positioning.
          const targetObserver = new MutationObserver(() => {
            if (positionTargetLine()) {
              targetObserver.disconnect();
            }
          });

          targetObserver.observe(chartHost, {
            childList: true,
            subtree: true
          });

          if (positionTargetLine()) {
            targetObserver.disconnect();
          }

          // The overlay is attached by positionTargetLine()
          // after the chart SVG is available.

          // Re-align on responsive layout changes.
          if (typeof ResizeObserver !== "undefined") {
            const resizeObserver = new ResizeObserver(() => {
              if (!chartHost.isConnected) {
                resizeObserver.disconnect();
                targetObserver.disconnect();
                return;
              }
              positionTargetLine();
            });

            resizeObserver.observe(chartHost);
          }
        }
        // END SAFETY IN-CHART LTIFR TARGET V4

        // SAFETY LTIFR ACTUAL V5 START
        const actualValues = months.map(
          month => ltifrActual[site]?.[month] ?? null
        );

        const hasActual = actualValues.some(v => v !== null);

        if (!hasActual) {
          const actualStatus = document.createElement("div");
          actualStatus.className = "isd-ltifr-actual-status";
          actualStatus.classList.add("isd-actual-status");

          actualStatus.textContent = ltifrHoursFailed
            ? __("LTIFR Actual: N/A - SHE data unavailable.")
            : __("LTIFR Actual: N/A - no recorded working hours.");

          chartHost.insertAdjacentElement(
            "afterend", actualStatus
          );
        } else {
          const ns = "http://www.w3.org/2000/svg";
          const actualSvg = document.createElementNS(ns, "svg");

          actualSvg.classList.add("isd-ltifr-actual-overlay");
          actualSvg.classList.add("isd-actual-overlay");

          chartHost.classList.add("isd-chart-host");

          const drawActual = () => {
            const chartSvg = Array.from(
              chartHost.querySelectorAll("svg")
            ).find(el =>
              el !== actualSvg &&
              !el.closest(".isd-in-chart-target-overlay")
            );

            if (!chartSvg) return false;

            const host = chartHost.getBoundingClientRect();
            if (!host.width || !host.height) return false;

            const texts = Array.from(
              chartSvg.querySelectorAll("text")
            );

            const first = texts.find(el =>
              el.textContent.trim() === labels[0]
            );
            const last = texts.find(el =>
              el.textContent.trim() === labels[labels.length - 1]
            );

            const ticks = texts.filter(el =>
              !el.classList.contains("data-point-value") &&
              /^\d+(\.\d+)?$/.test(el.textContent.trim())
            );

            const zero = ticks.find(el =>
              Number(el.textContent.trim()) === 0
            );

            const positive = ticks.filter(el =>
              Number(el.textContent.trim()) > 0
            );

            if (!first || !last || !zero || !positive.length) {
              return false;
            }

            const highest = positive.reduce((a, b) =>
              Number(a.textContent.trim()) >=
              Number(b.textContent.trim()) ? a : b
            );

            const x = el => {
              const r = el.getBoundingClientRect();
              return r.left + r.width / 2 - host.left;
            };

            const y = el => {
              const r = el.getBoundingClientRect();
              return r.top + r.height / 2 - host.top;
            };

            const left = x(first);
            const right = x(last);
            const top = y(highest);
            const bottom = y(zero);

            if (
              ![left, right, top, bottom].every(Number.isFinite) ||
              bottom <= top ||
              right < left
            ) return false;

            const targets = Object.values(
              chartData.ltifr_targets || {}
            ).filter(v =>
              v !== null &&
              v !== undefined &&
              String(v).trim() !== "" &&
              Number.isFinite(Number(v)) &&
              Number(v) >= 0
            ).map(Number);

            const scaleMax =
              Math.max(1, ...targets, ...allActualRates) * 1.2;

            actualSvg.setAttribute(
              "viewBox",
              `0 0 ${host.width} ${host.height}`
            );
            actualSvg.replaceChildren();

            let previous = null;

            actualValues.forEach((rate, index) => {
              if (rate === null) {
                previous = null;
                return;
              }

              const px = actualValues.length > 1
                ? left + index * (right - left) /
                  (actualValues.length - 1)
                : left;

              const py =
                bottom - (rate / scaleMax) * (bottom - top);

              if (previous) {
                const line = document.createElementNS(ns, "line");

                line.setAttribute("x1", previous.x);
                line.setAttribute("y1", previous.y);
                line.setAttribute("x2", px);
                line.setAttribute("y2", py);
                actualSvg.appendChild(line);
              }

              const point = document.createElementNS(ns, "circle");
              point.setAttribute("cx", px);
              point.setAttribute("cy", py);
              point.setAttribute("r", "3.5");
              actualSvg.appendChild(point);

              previous = {x: px, y: py};
            });

            if (!actualSvg.isConnected) {
              chartHost.appendChild(actualSvg);
            }

            return true;
          };

          const observer = new MutationObserver(() => {
            if (drawActual()) observer.disconnect();
          });

          observer.observe(chartHost, {
            childList: true,
            subtree: true
          });

          if (drawActual()) observer.disconnect();

          if (typeof ResizeObserver !== "undefined") {
            const resizeObserver = new ResizeObserver(() => {
              if (!chartHost.isConnected) {
                observer.disconnect();
                resizeObserver.disconnect();
                return;
              }
              drawActual();
            });

            resizeObserver.observe(chartHost);
          }
        }
        // SAFETY LTIFR ACTUAL V5 END

          // SAFETY LTI INTEGER AXIS AND LABEL CLEANUP V2
          // Hide fractional axis labels and zero bar value labels.
          // Never modify the actual incident counts.
          const cleanLtiChartLabels = () => {
            const svg = chartHost.querySelector("svg");
            if (!svg) return;

            svg.querySelectorAll("text").forEach(label => {
              const text = (label.textContent || "").trim();

              if (label.classList.contains("data-point-value")) {
                if (text === "0") {
                  label.classList.add("isd-hidden-tick");
                }
                return;
              }

              // Axis labels have no class in this Frappe Charts version.
              // Fractional numeric labels are Y-axis ticks.
              const numeric = Number(text);

              if (
                text !== "" &&
                Number.isFinite(numeric) &&
                !Number.isInteger(numeric)
              ) {
                label.classList.add("isd-hidden-tick");
              }
            });
          };

          // SAFETY LTI CHART REDRAW CLEANUP V3
          requestAnimationFrame(cleanLtiChartLabels);

          const labelObserver = new MutationObserver(() => {
            cleanLtiChartLabels();
          });

          labelObserver.observe(chartHost, {
            childList: true,
            subtree: true
          });

          // Disconnect when the chart is removed from the page.
          const cleanupObserver = new MutationObserver(() => {
            if (!chartHost.isConnected) {
              labelObserver.disconnect();
              cleanupObserver.disconnect();
            }
          });

          cleanupObserver.observe(root, {
            childList: true,
            subtree: true
          });
        } else {
          chartHost.textContent =
            __("Frappe Charts is not available on this page.");
        }
        });
      });

      if (
        !graphContainer.parentNode &&
        (
          selectedSummary === "LTIFR Performance" ||
          graphContainer.querySelector(".isd-ltifr-graph-section")
        )
      ) {
        root.appendChild(graphContainer);
      }

      if (combinedOverview) {
        // Authorized sites come from the protected
        // get_filtered_snapshot endpoint.
        const tableGroups = groups;
        const tableGroupNames = complexNames;

        const appendMetricTable = (headingText, field) => {
          const block = document.createElement("div");
          block.className = "isd-compact-summary";

          const blockHeading = document.createElement("div");
          blockHeading.className = "hod-domain-heading";

          const blockTitle = document.createElement("h3");
          blockTitle.textContent = headingText.toUpperCase();

          blockHeading.appendChild(blockTitle);
          block.appendChild(blockHeading);

          tableGroupNames.forEach(groupName => {
            const sites = tableGroups[groupName] || [];
            if (!sites.length) return;

            const section = document.createElement("section");
            section.className = "isd-compact-summary-section";

            const groupHeading = document.createElement("div");
            groupHeading.className = "hod-domain-heading";

            const groupTitle = document.createElement("h3");
            groupTitle.textContent = groupName.toUpperCase();

            groupHeading.appendChild(groupTitle);
            section.appendChild(groupHeading);

            const scroll = document.createElement("div");
            scroll.className = "isd-compact-table-scroll";

            const table = document.createElement("table");
            table.className = "isd-compact-table";

            const thead = document.createElement("thead");
            const headerRow = document.createElement("tr");

            const metricHeader = document.createElement("th");
            metricHeader.textContent = headingText;
            metricHeader.className =
              "isd-compact-metric-heading";

            headerRow.appendChild(metricHeader);

            sites.forEach(site => {
              const th = document.createElement("th");
              th.textContent = site;
              headerRow.appendChild(th);
            });

            thead.appendChild(headerRow);
            table.appendChild(thead);

            const tbody = document.createElement("tbody");
            const valueRow = document.createElement("tr");

            const labelCell = document.createElement("td");
            labelCell.textContent = __("Days");
            labelCell.className = "isd-compact-metric-label";

            valueRow.appendChild(labelCell);

            sites.forEach(site => {
              const td = document.createElement("td");
              const value = rows[site]?.[field];

              const missing =
                value === null ||
                value === undefined ||
                value === "";

              td.textContent = missing
                ? (
                    workshopNames.includes(site)
                      ? __("Missing Data")
                      : "—"
                  )
                : String(value);

              td.className = "isd-compact-value";
              valueRow.appendChild(td);
            });

            tbody.appendChild(valueRow);
            table.appendChild(tbody);

            scroll.appendChild(table);
            section.appendChild(scroll);
            block.appendChild(section);
          });

          root.appendChild(block);

        };

        appendMetricTable("LTI Free Days", "lti_free_days");
        appendMetricTable("Scratch Free Days", "tif_days");

      }

      return;
    }
    // SAFETY LTIFR GRAPH END

    if (metricField) {
      const container = document.createElement("div");
      container.className = "isd-compact-summary";

      // SAFETY COMBINED OPERATION COMPACT TABLE V2
      // authorizedSites comes from the protected backend.
      // Do not add sites outside that authorized list.
      const compactGroups = groups;
      const compactNames = complexNames;

      compactNames.forEach(complex => {
        const sites = compactGroups[complex] || [];
        if (!sites.length) return;

        const section = document.createElement("section");
        section.className = "isd-compact-summary-section";

        const heading = document.createElement("div");
        heading.className = "hod-domain-heading";

        const headingTitle = document.createElement("h3");
        headingTitle.textContent = complex.toUpperCase();

        heading.appendChild(headingTitle);
        section.appendChild(heading);

        const scroll = document.createElement("div");
        scroll.className = "isd-compact-table-scroll";

        const table = document.createElement("table");
        table.className = "isd-compact-table";

        const thead = document.createElement("thead");
        const headerRow = document.createElement("tr");

        const labelHeader = document.createElement("th");
        labelHeader.textContent = selectedSummary;
        labelHeader.className = "isd-compact-metric-heading";
        headerRow.appendChild(labelHeader);

        sites.forEach(site => {
          const th = document.createElement("th");
          th.textContent = site;
          headerRow.appendChild(th);
        });

        thead.appendChild(headerRow);
        table.appendChild(thead);

        const tbody = document.createElement("tbody");
        const valueRow = document.createElement("tr");

        const labelCell = document.createElement("td");
        labelCell.textContent = "Days";
        labelCell.className = "isd-compact-metric-label";
        valueRow.appendChild(labelCell);

        sites.forEach(site => {
          const td = document.createElement("td");
          const value = rows[site]?.[metricField];

          const missing =
            value === null ||
            value === undefined ||
            value === "";

          td.textContent = missing
            ? (
                workshopNames.includes(site)
                  ? __("Missing Data")
                  : "—"
              )
            : String(value);

          td.className = "isd-compact-value";
          valueRow.appendChild(td);
        });

        tbody.appendChild(valueRow);
        table.appendChild(tbody);

        scroll.appendChild(table);
        section.appendChild(scroll);
        container.appendChild(section);
      });

      root.appendChild(container);

      // Compact summaries replace individual site cards.
      return;
    }
    // SAFETY COMPACT SUMMARY END

    renderSiteCards();
    // SAFETY PRESENTATION LAYOUT END
  }

  // Initial load immediately
  load();

  // Refresh exactly on the hour (e.g., 10:00, 11:00, 12:00...)
  schedule_on_the_hour_refresh(load);

  // Optional: clean up timers when navigating away
  if (page && page.wrapper) {
    $(page.wrapper).on("page-change", function () {
      if (refreshTimer) clearTimeout(refreshTimer);
    });
  }
};

// ---------------------------
// Rendering helpers
// ---------------------------
function render_heading(text) {
  const h = document.createElement("div");
  h.className = "isd-heading";
  h.innerText = text;
  return h;
}

function render_divider() {
  const d = document.createElement("div");
  d.className = "isd-divider";
  return d;
}

function render_company_card(row, companyColor) {
  const card = document.createElement("div");
  card.className = "isd-card isd-company";

  if (companyColor && is_valid_hex(companyColor)) {
    card.style.setProperty("--isd-accent", companyColor);
  }

  const ltifrTarget = row?.ltifr_target ?? "";
  const ltifrActual = (row?.ltifr ?? "—");
  const scratchFree = row?.tif_days ?? "—";

  const ltiFree = row?.lti_free_days ?? "";
  const mtcFree = row?.mtc_days ?? "";
  const facFree = row?.fac_days ?? "";
  const pdiFree = row?.pdi_days ?? "";

  card.innerHTML = build_card_html(
    "Isambane Mining",
    ltifrTarget,
    ltifrActual,
    scratchFree,
    ltiFree,
    mtcFree,
    facFree,
    pdiFree
  );
  return card;
}

function render_site_card(site, row, siteColor) {
  const card = document.createElement("div");
  card.className = "isd-card isd-safety-3d-card";

  if (siteColor && is_valid_hex(siteColor)) {
    card.style.setProperty("--isd-accent", siteColor);
  }

  const ltifrTarget = row?.ltifr_target ?? "";
  const ltifrActual = (row?.ltifr ?? "—");
  const scratchFree = row?.tif_days ?? "—";

  const ltiFree = row?.lti_free_days ?? "";
  const mtcFree = row?.mtc_days ?? "";
  const facFree = row?.fac_days ?? "";
  const pdiFree = row?.pdi_days ?? "";

  card.innerHTML = build_card_html(
    site,
    ltifrTarget,
    ltifrActual,
    scratchFree,
    ltiFree,
    mtcFree,
    facFree,
    pdiFree
  );
  return card;
}

function ltifr_tone(target, actual) {
  const t = Number(target);
  const a = Number(actual);
  if (!Number.isFinite(t) || !Number.isFinite(a) || target === "" || actual === "" || actual === "—") {
    return "isd-kpi--neutral";
  }
  return a <= t ? "isd-kpi--good" : "isd-kpi--bad";
}

function build_card_html(siteName, ltifrTarget, ltifrActual, scratchFree, ltiFree, mtcFree, facFree, pdiFree) {
  const actualTone = ltifr_tone(ltifrTarget, ltifrActual);

  return `
    <div class="isd-card-inner">

      <div class="isd-sitebar">
        <div class="isd-site-name">${frappe.utils.escape_html(siteName)}</div>
      </div>

      <div class="isd-kpi-row">
        <div class="isd-kpi isd-kpi--neutral">
          <div class="isd-kpi-label">LTIFR Target</div>
          <div class="isd-kpi-val">${ltifrTarget}</div>
        </div>
        <div class="isd-kpi ${actualTone}">
          <div class="isd-kpi-label">LTIFR Actual</div>
          <div class="isd-kpi-val">${ltifrActual}</div>
        </div>
        <div class="isd-kpi isd-kpi--neutral">
          <div class="isd-kpi-label">Scratch Free Days</div>
          <div class="isd-kpi-val">${scratchFree}</div>
        </div>
      </div>

      <div class="isd-safe-title">Safe Days</div>

      <div class="isd-safe-row">
        <div class="isd-safe-tile">
          <div class="isd-safe-h">LTI</div>
          <div class="isd-safe-v">${ltiFree}</div>
        </div>
        <div class="isd-safe-tile">
          <div class="isd-safe-h">MTC</div>
          <div class="isd-safe-v">${mtcFree}</div>
        </div>
        <div class="isd-safe-tile">
          <div class="isd-safe-h">FA</div>
          <div class="isd-safe-v">${facFree}</div>
        </div>
        <div class="isd-safe-tile">
          <div class="isd-safe-h">Property Damage - TMM</div>
          <div class="isd-safe-v">${pdiFree}</div>
        </div>
      </div>

    </div>
  `;
}

function is_valid_hex(s) {
  return /^#([0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$/.test(s);
}

// ---------------------------
// PNG export (html2canvas)
// ---------------------------
async function ensure_html2canvas() {
  if (window.html2canvas) {
    return;
  }

  await frappe.require("/assets/safety/js/vendor/html2canvas.min.js");

  if (!window.html2canvas) {
    throw new Error(__("html2canvas could not be loaded."));
  }
}

async function export_png(root) {
  if (!root || !root.children.length) {
    frappe.msgprint(__("Wait for the dashboard to finish loading before exporting."));
    return;
  }

  // .isd-wrap paints its own opaque page background (var(--isd-page-bg)) for
  // the on-screen view - html2canvas's backgroundColor:null option only
  // controls the canvas's own base fill, it doesn't override a background
  // the captured element itself sets. So the page background is dropped for
  // the duration of the capture only, then restored.
  root.classList.add("isd-exporting");

  try {
    await ensure_html2canvas();
    const canvas = await window.html2canvas(root, {
      backgroundColor: null,
      scale: 2,
      useCORS: true,
      logging: false,
    });
    const blob = await new Promise((resolve, reject) => {
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error(__("PNG creation failed.")))), "image/png");
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `Safety-Dashboard-${frappe.datetime.now_date()}.png`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (error) {
    frappe.msgprint({ title: __("Export failed"), message: error.message, indicator: "red" });
  } finally {
    root.classList.remove("isd-exporting");
  }
}

// ---------------------------
// Excel export
// ---------------------------
function export_excel(filters = {}) {
  const method =
    "/api/method/safety.safety.page.safety_dashboard.safety_dashboard.download_snapshot_xlsx";

  const url =
    method + "?filters=" +
    encodeURIComponent(JSON.stringify(filters));

  window.open(url, "_blank");
}

// ---------------------------
// CSS Injection
// ---------------------------
