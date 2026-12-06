"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg";
  const series = [
    { id: "events", label: "Events observed" },
    { id: "findings", label: "Findings" }
  ];
  const state = { buckets: [], visible: { events: true, findings: true }, step: 1000, calls: 0, active: null, width: 0 };
  const fmt = (value) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });
  function text(tag, className, value) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (value !== undefined) item.textContent = String(value);
    return item;
  }
  function svg(tag, attributes = {}, value) {
    const item = document.createElementNS(NS, tag);
    for (const [key, val] of Object.entries(attributes)) item.setAttribute(key, String(val));
    if (value !== undefined) item.textContent = String(value);
    return item;
  }
  function niceStep(value) {
    if (!(value > 0)) return 1;
    const magnitude = 10 ** Math.floor(Math.log10(value));
    const normalized = value / magnitude;
    return [1, 2, 2.5, 5, 10].find((candidate) => candidate >= normalized) * magnitude;
  }
  function validTime(item) { return item && Number.isFinite(item.at_ms) && item.at_ms >= 0; }
  function elapsed(ms) {
    if (ms >= 60000) return fmt(ms / 60000) + " min";
    return fmt(ms / 1000) + " s";
  }
  function bucketLabel(bucket) { return elapsed(bucket.start) + " to " + elapsed(bucket.end) + " elapsed"; }
  function label(bucket) {
    return bucketLabel(bucket) + ": " + series.filter((item) => state.visible[item.id]).map((item) => fmt(bucket[item.id]) + " " + (item.id === "findings" && bucket[item.id] === 1 ? "finding" : item.label.toLowerCase())).join(", ");
  }
  function hideTooltip() {
    state.active = null;
    const tooltip = $("activity-tooltip");
    if (tooltip) tooltip.hidden = true;
    $("activity-chart")?.querySelectorAll(".activity-crosshair, .activity-marker").forEach((item) => item.setAttribute("visibility", "hidden"));
  }
  function showTooltip(index, x, positions, announce = false) {
    const bucket = state.buckets[index];
    if (!bucket) return;
    state.active = index;
    const tooltip = $("activity-tooltip");
    if (tooltip) {
      tooltip.replaceChildren(text("strong", "activity-tooltip-title", bucketLabel(bucket)));
      for (const item of series.filter((entry) => state.visible[entry.id])) {
        const row = text("span", "activity-tooltip-row " + item.id);
        row.append(text("span", "", item.label), text("b", "", fmt(bucket[item.id])));
        tooltip.append(row);
      }
      tooltip.setAttribute("aria-live", announce ? "polite" : "off");
      tooltip.hidden = false;
    }
    const chart = $("activity-chart");
    const crosshair = chart.querySelector(".activity-crosshair");
    crosshair?.setAttribute("x1", x); crosshair?.setAttribute("x2", x); crosshair?.setAttribute("visibility", "visible");
    for (const item of series) {
      const marker = chart.querySelector(".activity-marker." + item.id);
      if (marker) {
        marker.setAttribute("cx", x);
        marker.setAttribute("cy", positions[item.id]);
        marker.setAttribute("visibility", state.visible[item.id] ? "visible" : "hidden");
      }
    }
  }
  function renderLegend() {
    const legend = $("activity-legend");
    if (!legend) return;
    legend.replaceChildren();
    for (const item of series) {
      const button = text("button", "activity-legend-button " + item.id);
      button.type = "button";
      button.setAttribute("aria-pressed", String(state.visible[item.id]));
      button.setAttribute("aria-label", (state.visible[item.id] ? "Hide " : "Show ") + item.label.toLowerCase());
      const dot = text("i", "activity-legend-dot"); dot.setAttribute("aria-hidden", "true");
      button.append(dot, text("span", "", item.label));
      button.addEventListener("click", () => {
        state.visible[item.id] = !state.visible[item.id];
        // Always retain a visible series so the plot cannot silently lose its scale.
        if (!series.some((entry) => state.visible[entry.id])) state.visible[series.find((entry) => entry.id !== item.id).id] = true;
        renderLegend(); renderChart();
        legend.querySelector(".activity-legend-button." + item.id)?.focus();
      });
      legend.append(button);
    }
  }
  function renderChart() {
    const container = $("activity-chart");
    if (!container) return;
    const width = Math.max(280, Math.round(container.clientWidth || 800));
    const height = width <= 480 ? 200 : width <= 700 ? 220 : width >= 1600 ? 300 : 260;
    state.width = width;
    container.replaceChildren(); hideTooltip();
    if (!state.buckets.length) {
      const empty = text("div", "activity-empty");
      empty.append(text("strong", "", "No activity to display"), text("p", "", "Import calls to see events and findings over elapsed call time."));
      container.append(empty); return;
    }
    const plot = { left: 36, right: width - 16, top: 18, bottom: height - 35 };
    const plotWidth = plot.right - plot.left, plotHeight = plot.bottom - plot.top;
    const maximum = Math.max(1, ...state.buckets.flatMap((bucket) => series.filter((item) => state.visible[item.id]).map((item) => bucket[item.id])));
    const yStep = Math.max(1, Math.ceil(niceStep(maximum / 4)));
    const yMaximum = Math.ceil(maximum / yStep) * yStep;
    const x = (index) => plot.left + (index + .5) / state.buckets.length * plotWidth;
    const y = (count) => plot.bottom - count / yMaximum * plotHeight;
    const chart = svg("svg", { viewBox: `0 0 ${width} ${height}`, class: "activity-svg", role: "group", "aria-labelledby": "activity-svg-title activity-svg-description" });
    chart.append(svg("title", { id: "activity-svg-title" }, "Events and findings by elapsed call time"));
    chart.append(svg("desc", { id: "activity-svg-description" }, `${fmt(state.calls)} calls aggregated into ${elapsed(state.step)} intervals. Counts are totals across calls, not a calendar trend. Use arrow keys on the plot to inspect intervals. Legend buttons toggle series.`));
    const defs = svg("defs");
    for (const item of series) {
      const gradient = svg("linearGradient", { id: "activity-gradient-" + item.id, x1: 0, y1: 0, x2: 0, y2: 1 });
      const color = item.id === "events" ? "var(--activity-events, #da7446)" : "var(--activity-findings, #9eaaa6)";
      gradient.append(svg("stop", { offset: "0%", "stop-color": color, "stop-opacity": item.id === "events" ? .22 : .1 }), svg("stop", { offset: "100%", "stop-color": color, "stop-opacity": 0 }));
      defs.append(gradient);
    }
    chart.append(defs);
    const grid = svg("g", { "aria-hidden": "true" });
    for (let count = 0; count <= yMaximum; count += yStep) {
      grid.append(svg("line", { x1: plot.left, x2: plot.right, y1: y(count), y2: y(count), class: "activity-grid" }));
      grid.append(svg("text", { x: plot.left - 12, y: y(count) + 4, "text-anchor": "end", class: "activity-axis", "font-size": 10 }, fmt(count)));
    }
    const boundaryCount = Math.min(width <= 480 ? 3 : 5, state.buckets.length);
    const tickIndices = new Set([0, state.buckets.length]);
    for (let i = 1; i < boundaryCount; i += 1) tickIndices.add(Math.round(i * state.buckets.length / boundaryCount));
    for (const index of [...tickIndices].sort((a, b) => a - b)) {
      grid.append(svg("text", { x: plot.left + index / state.buckets.length * plotWidth, y: height - 8, "font-size": 10, "text-anchor": index === 0 ? "start" : index === state.buckets.length ? "end" : "middle", class: "activity-axis" }, elapsed(index * state.step)));
    }
    chart.append(grid);
    const paths = svg("g", { "aria-hidden": "true" });
    for (const item of series) {
      if (!state.visible[item.id]) continue;
      const points = state.buckets.map((bucket, index) => [x(index), y(bucket[item.id])]);
      const line = points.map((point, index) => (index ? "L" : "M") + point.join(" ")).join(" ");
      const area = `M${points[0][0]} ${plot.bottom} ${points.map((point) => "L" + point.join(" ")).join(" ")} L${points.at(-1)[0]} ${plot.bottom} Z`;
      paths.append(svg("path", { d: area, class: "activity-area " + item.id, fill: `url(#activity-gradient-${item.id})` }));
      paths.append(svg("path", { d: line, class: "activity-line " + item.id, fill: "none" }));
      if (points.length === 1) paths.append(svg("circle", { cx: points[0][0], cy: points[0][1], r: 4, class: "activity-point " + item.id }));
    }
    chart.append(paths);
    const overlay = svg("g", { "aria-hidden": "true", "pointer-events": "none" });
    overlay.append(svg("line", { x1: 0, x2: 0, y1: plot.top, y2: plot.bottom, class: "activity-crosshair", visibility: "hidden" }));
    for (const item of series) overlay.append(svg("circle", { r: 5, class: "activity-marker " + item.id, visibility: "hidden" }));
    chart.append(overlay);
    const hits = svg("g", { class: "activity-hit-zones" });
    state.buckets.forEach((bucket, index) => {
      const hit = svg("rect", { x: plot.left + index / state.buckets.length * plotWidth, y: plot.top, width: plotWidth / state.buckets.length, height: plotHeight, fill: "transparent", class: "activity-hit", tabindex: index === 0 ? 0 : -1, role: "button", "aria-label": label(bucket) });
      const show = (announce = false) => showTooltip(index, x(index), Object.fromEntries(series.map((item) => [item.id, y(bucket[item.id])])), announce);
      hit.addEventListener("pointerenter", () => show());
      hit.addEventListener("focus", () => show(true));
      hit.addEventListener("click", () => { show(true); hit.focus(); });
      hit.addEventListener("keydown", (event) => {
        if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
          event.preventDefault();
          const targetIndex = event.key === "Home" ? 0 : event.key === "End" ? state.buckets.length - 1 : Math.max(0, Math.min(state.buckets.length - 1, index + (event.key === "ArrowRight" ? 1 : -1)));
          for (const item of hits.children) item.setAttribute("tabindex", "-1");
          const next = hits.children[targetIndex]; next.setAttribute("tabindex", "0"); next.focus();
        } else if (event.key === "Escape") { event.preventDefault(); hideTooltip(); }
        else if (["Enter", " "].includes(event.key)) { event.preventDefault(); show(true); }
      });
      hits.append(hit);
    });
    hits.addEventListener("pointerleave", () => { if (!hits.contains(document.activeElement)) hideTooltip(); });
    hits.addEventListener("focusout", (event) => { if (!hits.contains(event.relatedTarget)) hideTooltip(); });
    chart.append(hits); container.append(chart);
  }
  function renderSignals(report) {
    const summary = report?.summary || {};
    const total = Number.isFinite(summary.total_calls) && summary.total_calls > 0 ? summary.total_calls : 0;
    const counts = { total, pass: summary.pass_calls, violation: summary.violation_calls, review: summary.review_calls };
    document.querySelectorAll(".stat-signal[data-metric]").forEach((signal) => {
      const count = Number.isFinite(counts[signal.dataset.metric]) ? counts[signal.dataset.metric] : 0;
      const share = total ? Math.max(0, Math.min(1, count / total)) : 0;
      const filled = Math.round(32 * share);
      signal.replaceChildren(...Array.from({ length: 32 }, (_, index) => text("i", index < filled ? "filled" : "")));
    });
  }
  function install(report) {
    const calls = Array.isArray(report?.calls) ? report.calls.filter((call) => call && typeof call === "object") : [];
    const events = calls.flatMap((call) => Array.isArray(call.timeline) ? call.timeline.filter(validTime) : []);
    const findings = calls.flatMap((call) => Array.isArray(call.findings) ? call.findings.filter(validTime) : []);
    const maximum = [events, findings].reduce((max, values) => values.reduce((current, item) => Math.max(current, item.at_ms), max), 0);
    state.calls = calls.length;
    state.step = Math.max(1000, niceStep((maximum + 1) / 12));
    const count = events.length || findings.length ? Math.min(16, Math.floor(maximum / state.step) + 1) : 0;
    state.buckets = Array.from({ length: count }, (_, index) => ({ start: index * state.step, end: (index + 1) * state.step, events: 0, findings: 0 }));
    for (const [key, values] of [["events", events], ["findings", findings]]) {
      for (const item of values) state.buckets[Math.min(count - 1, Math.floor(item.at_ms / state.step))][key] += 1;
    }
    if ($("activity-summary")) $("activity-summary").textContent = calls.length ? `${fmt(events.length)} ${events.length === 1 ? "event" : "events"} and ${fmt(findings.length)} ${findings.length === 1 ? "finding" : "findings"} across ${fmt(calls.length)} ${calls.length === 1 ? "call" : "calls"}` : "Import a dataset to explore call activity.";
    if ($("activity-range")) $("activity-range").textContent = count ? `Elapsed call time · ${elapsed(state.step)} intervals · Counts aggregated across calls` : "Elapsed call time";
    renderSignals(report); renderLegend(); renderChart();
  }
  window.addEventListener("signaldesk:report", (event) => {
    try { install(event.detail?.report); }
    catch (_) {
      state.buckets = []; renderChart();
      if ($("activity-summary")) $("activity-summary").textContent = "Activity could not be displayed. Reload the dataset to try again.";
    }
  });
  const chartContainer = $("activity-chart");
  if (chartContainer && typeof ResizeObserver === "function") {
    const observer = new ResizeObserver(() => {
      const nextWidth = Math.max(280, Math.round(chartContainer.clientWidth || 800));
      if (nextWidth !== state.width) renderChart();
    });
    observer.observe(chartContainer);
  }
  install(window.signaldesk?.getReport?.());
})();
