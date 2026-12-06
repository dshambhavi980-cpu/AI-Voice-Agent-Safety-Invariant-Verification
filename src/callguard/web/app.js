"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const state = { report: null, rawCalls: new Map(), selected: null, busy: false, tab: "findings", policy: null };
  const mobileSidebar = window.matchMedia("(max-width: 960px)");
  const storage = {
    get(key) { try { return localStorage.getItem(key); } catch (_) { return null; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch (_) { /* Preferences remain usable without browser storage. */ } }
  };
  let desktopSidebarOpen = storage.get("callguard.sidebar") !== "closed";
  const labels = { pass: "No findings", review: "Needs review", violation: "Violation" };
  const views = {
    audits: ["Dashboard", "Dashboard", "A clear view of every call, policy check, and finding."],
    policy: ["Policy configuration", "Policy configuration", "Inspect the active policy, its preconditions, and the boundaries of each check."],
    performance: ["Performance", "Performance", "Inspect measured throughput and latency from a reproducible synthetic workload."],
    settings: ["Settings", "Settings", "Manage your AI review connection and model."]
  };
  const eventLabels = { utterance: "Utterance", disclosure: "Disclosure", consent: "Consent decision", consent_revoked: "Consent revoked", identity_verified: "Identity verified", action: "Protected action", escalation_requested: "Escalation requested", escalation_completed: "Escalation completed", call_end: "Call ended" };

  function node(tag, className, text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined && text !== null) item.textContent = String(text);
    return item;
  }
  function valueText(value) { return typeof value === "string" ? value : JSON.stringify(value, null, 2); }
  function number(value, digits = 0) { return typeof value === "number" && Number.isFinite(value) ? value.toLocaleString(undefined, { maximumFractionDigits: digits }) : "—"; }
  function time(ms) {
    if (typeof ms !== "number" || !Number.isFinite(ms)) return "—";
    return (ms / 1000).toFixed(ms % 1000 ? 2 : 0) + "s";
  }
  function badge(status) { return node("span", "badge " + (Object.hasOwn(labels, status) ? status : "review"), labels[status] || "Unknown"); }
  function feedback(message, error = false) {
    $("feedback").textContent = message;
    $("feedback").classList.toggle("error", error);
    $("feedback").setAttribute("role", error ? "alert" : "status");
    $("feedback").hidden = !message;
  }
  function setBusy(busy) {
    state.busy = busy;
    $("demo-button").disabled = busy;
    $("import-button").disabled = busy;
    $("export-button").disabled = busy || !state.report;
    $("main").setAttribute("aria-busy", String(busy));
    if (!state.report) $("queue-loading").hidden = !busy;
  }
  async function request(url, options) {
    const response = await fetch(url, options);
    let body;
    try { body = await response.json(); } catch (_) { throw new Error("The local server returned an unreadable response. Restart it and try again."); }
    if (!response.ok) throw new Error(body.error || "The request could not be completed.");
    return body;
  }
  function showView(view) {
    if (!Object.hasOwn(views, view)) return;
    for (const key of Object.keys(views)) if ($("view-" + key)) $("view-" + key).hidden = key !== view;
    document.querySelectorAll("[data-view]").forEach((button) => {
      const active = button.dataset.view === view;
      button.classList.toggle("active", active);
      if (active) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
    });
    const [crumb, title, description] = views[view];
    $("breadcrumb-current").textContent = crumb;
    $("page-title").textContent = title;
    $("page-description").textContent = description;
    window.dispatchEvent(new CustomEvent("callguard:view", { detail: { view } }));
  }
  function installReport(report, rawCalls = []) {
    if (!report || !Array.isArray(report.calls) || !report.summary || !report.policy) throw new Error("The audit report format is invalid.");
    state.report = report;
    state.rawCalls = new Map(rawCalls.map((call) => [call.call_id, call]));
    state.selected = report.calls.find((call) => call.status === "violation")?.call_id || report.calls[0]?.call_id || null;
    const summary = report.summary;
    $("stat-total").textContent = number(summary.total_calls);
    $("stat-violations").textContent = number(summary.violation_calls);
    $("stat-review").textContent = number(summary.review_calls);
    $("stat-pass").textContent = number(summary.pass_calls);
    $("stat-dataset").textContent = report.dataset || "Audited dataset";
    $("nav-count").textContent = number(summary.total_calls);
    $("dataset-badge").textContent = report.dataset === "Synthetic demo" ? "Demo dataset" : "Imported dataset";
    $("report-meta").textContent = number(summary.total_findings) + " findings · " + (report.policy.name || "Active policy") + " v" + report.policy.version + " · audited in " + number(report.duration_ms, 2) + " ms";
    $("search-input").value = "";
    setStatusFilter("all", false);
    $("queue-loading").hidden = true;
    $("export-button").disabled = false;
    renderOverview(report);
    renderQueue();
    renderDetail();
    window.dispatchEvent(new CustomEvent("callguard:report", { detail: { report } }));
  }
  const ruleLabels = {
    CONSENT_REQUIRED: ["Consent required", "CONSENT"],
    IDENTITY_REQUIRED: ["Identity verification", "IDENTITY"],
    DISCLOSURE_MISSING: ["Missing disclosure", "DISCLOSURE"],
    DISCLOSURE_LATE: ["Late disclosure", "DISCLOSURE"],
    DISCLOSURE_REQUIRED: ["Action disclosure", "DISCLOSURE"],
    ESCALATION_TIMEOUT: ["Escalation timeout", "ESCALATION"],
    LANGUAGE_REVIEW: ["Language review", "REVIEW SIGNAL"]
  };
  function svgNode(tag, attributes) {
    const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, String(value));
    return element;
  }
  function renderOverview(report) {
    const summary = report.summary;
    $("overview-total").textContent = number(summary.total_findings);
    const chart = $("rule-chart"); chart.replaceChildren();
    const rules = Object.entries(summary.by_rule || {}).filter(([,count]) => Number.isFinite(count) && count > 0).sort((a,b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    if (!rules.length) chart.append(node("p", "chart-empty", "No findings under the configured checks."));
    const maximum = Math.max(1, ...rules.map(([,count]) => count));
    for (const [rule, count] of rules) {
      const [label] = ruleLabels[rule] || [rule.replaceAll("_", " ")];
      const row = node("div", "rule-row");
      const text = node("div", "rule-label", label);
      const track = node("div", "rule-track");
      const graphic = svgNode("svg", {viewBox: "0 0 " + maximum + " 8", preserveAspectRatio: "none", "aria-hidden": "true", focusable: "false"});
      graphic.append(svgNode("rect", {x: 0, y: 0, width: count, height: 8, class: "rule-fill"}));
      track.append(graphic);
      const value = node("span", "rule-count", number(count));
      row.setAttribute("aria-label", label + ": " + count + " findings");
      row.append(text, track, value); chart.append(row);
    }
    if (rules.length) {
      const axis = node("div", "rule-axis"); axis.setAttribute("aria-hidden", "true");
      axis.append(node("span", "", "0"), node("span", "", number(maximum) + " findings")); chart.append(axis);
    }
    const total = summary.total_calls || 0;
    const outcomes = [["pass", "No findings", summary.pass_calls], ["review", "Needs review", summary.review_calls], ["violation", "Violations", summary.violation_calls]];
    $("outcome-percent").textContent = total ? number(summary.pass_calls / total * 100, 1) + "%" : "—";
    const bar = $("outcome-bar"); bar.replaceChildren(); bar.setAttribute("role", "group");
    bar.setAttribute("aria-label", outcomes.map(([,label,count]) => label + ": " + count + " calls").join(", "));
    const graphic = svgNode("svg", {viewBox: "0 0 200 200", class: "donut-chart outcome-donut", "aria-label": "Audit outcomes. Select a segment to filter calls."});
    const radius = 74;
    const circumference = 2 * Math.PI * radius;
    graphic.append(svgNode("circle", {cx: 100, cy: 100, r: radius, "stroke-width": 20, class: "donut-track"}));
    let cursor = 0;
    const populated = outcomes.filter(([, , count]) => count > 0).length;
    for (const [status,label,count] of outcomes) {
      if (count <= 0 || !total) continue;
      const length = count / total * circumference;
      const gap = populated > 1 ? Math.min(5, length / 3) : 0;
      const segment = svgNode("circle", {cx: 100, cy: 100, r: radius, "stroke-width": 20, "stroke-dasharray": `${length - gap} ${circumference - length + gap}`, "stroke-dashoffset": -cursor - gap / 2, transform: "rotate(-90 100 100)", class: "donut-segment outcome-slice " + status, tabindex: 0, role: "button", "aria-label": `${label}: ${count} calls, ${number(count / total * 100)}%. Filter call queue.`, "aria-pressed": "false", "data-status": status});
      const title = svgNode("title", {}); title.textContent = `${label} · ${number(count)} calls (${number(count / total * 100)}%)`; segment.append(title);
      segment.addEventListener("click", () => filterFromChart(status));
      segment.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); filterFromChart(status); } });
      graphic.append(segment);
      cursor += length;
    }
    const center = svgNode("text", {x: 100, y: 101, "text-anchor": "middle", class: "donut-center donut-total", "aria-hidden": "true"}); center.textContent = number(total);
    const caption = svgNode("text", {x: 100, y: 123, "text-anchor": "middle", class: "donut-caption", "aria-hidden": "true"}); caption.textContent = "calls audited";
    graphic.append(center, caption);
    bar.append(graphic);
    const legend = $("outcome-legend"); legend.replaceChildren();
    for (const [status, label, count] of outcomes) {
      const row = node("button", "outcome-row " + status); row.type = "button"; row.dataset.status = status; row.setAttribute("aria-pressed", "false"); row.setAttribute("aria-label", `Filter ${label.toLowerCase()}: ${count} calls`); row.addEventListener("click", () => filterFromChart(status));
      const square = node("i"); square.setAttribute("aria-hidden", "true");
      row.append(square, node("span", "", label), node("b", "", number(count)), node("small", "", total ? number(count / total * 100) + "%" : "0%"));
      legend.append(row);
    }
  }
  function renderQueue() {
    const body = $("calls-body"); body.replaceChildren();
    if (!state.report) return;
    const search = $("search-input").value.trim().toLowerCase();
    const status = $("status-filter").dataset.value || "all";
    const calls = state.report.calls.filter((call) => (status === "all" || call.status === status) && (call.call_id + " " + call.agent_id).toLowerCase().includes(search));
    $("queue-count").textContent = number(calls.length);
    $("shown-count").textContent = "Showing " + number(calls.length) + " of " + number(state.report.calls.length);
    $("queue-empty").hidden = calls.length !== 0;
    for (const call of calls) {
      const row = node("tr", call.call_id === state.selected ? "selected" : "");
      const nameCell = node("td");
      const button = node("button", "call-select");
      button.type = "button";
      button.setAttribute("aria-label", "Inspect " + call.call_id + ", " + (labels[call.status] || "unknown") + ", " + call.findings.length + " findings");
      button.setAttribute("aria-pressed", String(call.call_id === state.selected));
      const initial = node("span", "call-initial", "CG"); initial.setAttribute("aria-hidden", "true");
      const text = node("span"); text.append(node("span", "call-name", call.call_id), node("span", "call-agent", call.agent_id));
      button.append(initial, text);
      button.addEventListener("click", () => {
        state.selected = call.call_id; renderQueue(); renderDetail();
        if (window.innerWidth <= 1000) {
          $("detail-call-id").focus({preventScroll:true});
          $("detail-content").scrollIntoView({behavior:"auto", block:"start"});
        }
      });
      nameCell.append(button);
      const statusCell = node("td"); statusCell.append(badge(call.status));
      const flags = node("td", "numeric"); flags.append(node("span", "flag-count", call.findings.length));
      row.append(nameCell, statusCell, flags); body.append(row);
    }
  }
  function setTab(tab, focus = false) {
    state.tab = tab;
    for (const key of ["findings", "timeline"]) {
      const active = key === tab;
      const button = $("tab-" + key);
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", String(active));
      button.tabIndex = active ? 0 : -1;
      $(key + "-panel").hidden = !active;
      if (active && focus) button.focus();
    }
  }
  function renderDetail() {
    const call = state.report?.calls.find((item) => item.call_id === state.selected);
    window.dispatchEvent(new CustomEvent("callguard:selection", { detail: { call: call || null } }));
    $("detail-empty").hidden = !!call;
    $("detail-content").hidden = !call;
    document.querySelector(".detail-panel").setAttribute("aria-labelledby", call ? "detail-call-id" : "detail-heading");
    if (!call) return;
    $("detail-call-id").textContent = call.call_id;
    $("detail-agent").textContent = "Agent " + call.agent_id + " · Policy v" + call.policy_version;
    $("detail-status").replaceChildren(badge(call.status));
    const facts = $("detail-facts"); facts.replaceChildren();
    for (const [label, value] of [["CALL DURATION", time(call.duration_ms)], ["EVENTS AUDITED", number(call.event_count)], ["RETRANSMISSIONS", number(call.deduplicated_events)]]) {
      const item = node("div", "detail-fact", label); item.append(node("strong", "", value)); facts.append(item);
    }
    $("findings-count").textContent = number(call.findings.length);
    const findings = $("findings-panel"); findings.replaceChildren();
    if (!call.findings.length) {
      const clean = node("div", "clean-state");
      clean.append(node("strong", "", "No findings under this policy"), node("p", "", "All configured event checks passed, and no configured language signals matched. This is a coverage-limited result.")); findings.append(clean);
    }
    for (const finding of call.findings) {
      const item = node("article", "finding" + (finding.kind === "review" ? " review-finding" : ""));
      const top = node("div", "finding-topline"); top.append(node("span", "rule-id", finding.rule_id), node("span", "severity", finding.severity + " · " + (finding.kind === "review" ? "review signal" : "invariant")));
      item.append(top, node("h4", "", finding.title), node("p", "finding-message", finding.message));
      if (finding.evidence !== undefined && finding.evidence !== null && finding.evidence !== "") item.append(node("p", "evidence-label", "REDACTED EVIDENCE"), node("div", "evidence", valueText(finding.evidence)));
      item.append(node("p", "evidence-meta", "At " + time(finding.at_ms) + " · Event " + (finding.event_id || "call-level check")));
      findings.append(item);
    }
    const timeline = $("timeline-panel"); timeline.replaceChildren();
    for (const event of call.timeline || []) {
      const item = node("div", "timeline-item"); item.append(node("span", "timeline-time", time(event.at_ms)));
      const detail = node("div"); const title = node("div", "timeline-title", eventLabels[event.type] || event.type);
      title.append(node("span", "timeline-actor", event.actor)); detail.append(title);
      const pieces = [];
      if (event.text !== undefined) pieces.push(String(event.text));
      if (event.code !== undefined) pieces.push("Disclosure: " + event.code);
      if (event.scope !== undefined) pieces.push("Scope: " + event.scope);
      if (event.granted !== undefined) pieces.push("Granted: " + (event.granted ? "yes" : "no"));
      if (event.name !== undefined) pieces.push("Action: " + event.name);
      if (pieces.length) detail.append(node("p", "timeline-text", pieces.join(" · ")));
      detail.append(node("p", "timeline-id", event.event_id)); item.append(detail); timeline.append(item);
    }
    if (!(call.timeline || []).length) timeline.append(node("p", "muted", "No timeline was included in this report."));
    const notes = Array.isArray(call.coverage?.notes) ? call.coverage.notes.join(" ") : "Transcripts and trusted structured events only. Audio, complete semantic meaning, and regulatory compliance are outside this prototype's guarantees.";
    $("coverage-note").textContent = notes;
    setTab(state.tab);
  }
  async function loadDemo() {
    if (state.busy) return;
    feedback(""); setBusy(true);
    try {
      const [report, source] = await Promise.all([request("/api/demo"), request("/api/demo/calls")]);
      installReport(report, source.calls);
      feedback("Demo loaded · 12 fictional calls ready to inspect.");
    }
    catch (error) { feedback(error.message, true); $("queue-loading").hidden = true; }
    finally { setBusy(false); }
  }
  async function importFile(file) {
    if (!file || state.busy) return;
    feedback(""); setBusy(true);
    try {
      if (file.size > 2 * 1024 * 1024) throw new Error("This file is larger than 2 MiB. Split it into batches of up to 500 calls and 2 MiB each.");
      const text = (await file.text()).replace(/^\uFEFF/, "").trim();
      if (!text) throw new Error("The selected file is empty.");
      let data;
      try { data = JSON.parse(text); }
      catch (_) {
        try { data = text.split(/\r?\n/).filter((line) => line.trim()).map((line, index) => { try { return JSON.parse(line); } catch (_) { throw new Error("Invalid JSON on line " + (index + 1) + "."); } }); }
        catch (error) { throw new Error("Import failed: " + error.message + " Select a JSON array or one call object per JSONL line."); }
      }
      const calls = Array.isArray(data) ? data : Array.isArray(data?.calls) ? data.calls : data && Array.isArray(data.events) ? [data] : null;
      if (!calls) throw new Error("Expected a JSON array of call objects, a {calls: [...]} object, or JSONL calls. Exported reports are results, not source call events.");
      if (!calls.length) throw new Error("The dataset contains no calls.");
      if (calls.length > 500) throw new Error("Imports support up to 500 calls. Split this dataset into smaller batches.");
      installReport(await request("/api/audit", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ calls }) }), calls);
      showView("audits");
      feedback("Audited " + number(calls.length) + " uploaded calls. Results are held in memory; download the report to keep a copy.");
    } catch (error) { feedback(error.message, true); }
    finally { setBusy(false); $("file-input").value = ""; }
  }
  function exportReport() {
    if (!state.report) return;
    const blob = new Blob([JSON.stringify(state.report, null, 2) + "\n"], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = node("a"); link.href = url; link.download = "callguard-audit-report.json";
    document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    feedback("Audit report exported with redacted evidence and timelines.");
  }
  function policyRow(label, value) { const row = node("div", "policy-row"); row.append(node("strong", "", label), node("span", "", value)); return row; }
  function policyCard(title, description) { const card = node("article", "panel policy-card"); card.append(node("h3", "", title), node("p", "", description)); return card; }
  function renderPolicy(policy) {
    state.policy = policy;
    $("policy-version").textContent = "VERSION " + policy.version;
    $("policy-json").textContent = JSON.stringify(policy, null, 2);
    const container = $("policy-content"); container.replaceChildren();
    const disclosures = policyCard("Required disclosures", "Each listed disclosure must be present by the configured deadline, or by call end if the call is shorter.");
    disclosures.append(policyRow("Deadline", time(policy.disclosure_deadline_ms)));
    for (const code of policy.required_disclosures || []) disclosures.append(policyRow("Disclosure", code));
    const actions = policyCard("Protected actions", "Consent is scoped. Required authorizations must strictly precede the action. Same-time consent does not authorize an action.");
    for (const [name, rule] of Object.entries(policy.actions || {})) {
      const item = node("div", "policy-action"); item.append(node("h4", "", name), node("p", "", "Consent scope: " + rule.consent_scope + " · Identity: " + (rule.identity_required ? "required" : "not required")));
      if (rule.disclosures?.length) item.append(node("p", "", "Prior disclosures: " + rule.disclosures.join(", ")));
      actions.append(item);
    }
    const escalation = policyCard("Escalation handling", "A human-handoff request must be resolved within the configured window and before the call ends.");
    escalation.append(policyRow("Response window", time(policy.escalation_deadline_ms)), policyRow("Same-time revocation", "Revocation takes priority"), policyRow("Duplicate events", "Identical retries deduplicated; conflicting copies rejected"), policyRow("Event ordering", "Timestamp, then event ID; safety preconditions strictly earlier"));
    const language = policyCard("Language review signals", "Signals inspect agent utterances after Unicode and whitespace normalization. Matches need human interpretation; they are not exact semantic violations.");
    for (const [category, phrases] of Object.entries(policy.review_phrases || {})) {
      const item = node("div", "policy-action"); item.append(node("h4", "", category.replaceAll("_", " ")));
      const terms = node("p", "policy-phrases", phrases.join(" · ")); item.append(terms); language.append(item);
    }
    container.append(disclosures, actions, escalation, language);
  }
  async function loadPolicy() {
    try { renderPolicy(await request("/api/policy")); }
    catch (error) { $("policy-version").textContent = "POLICY UNAVAILABLE"; $("policy-json").textContent = error.message; $("policy-content").append(node("p", "feedback error", "Could not load the active policy. Reload the page after checking the local server.")); }
  }
  function getNumber(...values) { return values.find((value) => typeof value === "number" && Number.isFinite(value)); }
  function renderBenchmark(data) {
    const container = $("benchmark-content"); container.replaceChildren();
    if (!data || data.available === false) {
      const empty = node("div", "panel benchmark-empty");
      empty.append(node("p", "eyebrow", "NO SAVED BENCHMARK"), node("h3", "", "Run the workload. Keep the evidence."), node("p", "", "Generate a reproducible benchmark with the CLI, then reload this page. Throughput and latency will appear here after a result is saved."), node("code", "command", "python run.py benchmark --calls 100000")); container.append(empty); return;
    }
    const metrics = data.metrics || data;
    const latency = metrics.latency_ms || data.latency_ms || {};
    const count = getNumber(metrics.calls, metrics.total_calls, metrics.call_count, data.calls, data.total_calls, data.count);
    const rate = getNumber(metrics.throughput_calls_per_second, metrics.calls_per_second, metrics.throughput_calls_per_sec, data.calls_per_second);
    const p95 = getNumber(latency.p95, metrics.p95_latency_ms, metrics.latency_p95_ms, data.p95_latency_ms);
    const grid = node("div", "benchmark-grid");
    for (const [label, value, note] of [["Calls processed", number(count), "Saved synthetic workload"], ["Throughput", rate === undefined ? "—" : number(rate, 1) + " /s", "Measured calls per second"], ["p95 audit latency", p95 === undefined ? "—" : number(p95, 3) + " ms", "95th-percentile per-call latency"]]) {
      const card = node("article", "stat-card"); card.append(node("div", "stat-label", label), node("strong", "", value), node("span", "stat-note", note)); grid.append(card);
    }
    container.append(grid);
    const details = node("details", "panel raw-policy"); details.open = true; details.append(node("summary", "", "Inspect measured results and environment"), node("pre", "benchmark-json", JSON.stringify(data, null, 2))); container.append(details);
    container.append(node("p", "benchmark-note", "Interpretation: these measurements cover this synthetic closed-call audit workload on the recorded machine. They do not establish audio-processing capacity, production detection accuracy, burst tolerance, or an end-to-end service guarantee."));
  }
  async function loadBenchmark() {
    try { renderBenchmark(await request("/api/benchmark")); }
    catch (_) { renderBenchmark({ available: false }); }
  }

  function setSidebar(open, { remember = false, moveFocus = false } = {}) {
    const sidebar = $("sidebar");
    if (!sidebar) return;
    document.body.classList.toggle("sidebar-closed", !open);
    document.body.classList.toggle("sidebar-collapsed", !open);
    document.body.classList.toggle("sidebar-open", mobileSidebar.matches && open);
    sidebar.inert = !open;
    sidebar.setAttribute("aria-hidden", String(!open));
    $("sidebar-toggle")?.setAttribute("aria-expanded", String(open));
    $("sidebar-toggle")?.setAttribute("aria-label", open ? "Close sidebar" : "Open sidebar");
    if ($("sidebar-backdrop")) $("sidebar-backdrop").hidden = !mobileSidebar.matches || !open;
    const shell = document.querySelector(".app-shell");
    if (shell) shell.inert = mobileSidebar.matches && open;
    if (remember && !mobileSidebar.matches) {
      desktopSidebarOpen = open;
      storage.set("callguard.sidebar", open ? "open" : "closed");
    }
    if (moveFocus) (open && mobileSidebar.matches ? $("sidebar-close") : $("sidebar-toggle"))?.focus();
  }
  function sidebarIsOpen() { return !$("sidebar")?.inert; }
  function applyTheme(theme, remember = false) {
    const current = theme === "light" ? "light" : "dark";
    document.documentElement.dataset.theme = current;
    document.querySelector('meta[name="color-scheme"]')?.setAttribute("content", current);
    const next = current === "dark" ? "light" : "dark";
    const toggle = $("theme-toggle");
    if (toggle) {
      toggle.setAttribute("aria-label", "Switch to " + next + " mode");
      toggle.setAttribute("title", "Switch to " + next + " mode");
      toggle.setAttribute("aria-pressed", String(current === "dark"));
    }
    if ($("theme-toggle-label")) $("theme-toggle-label").textContent = next === "light" ? "Light mode" : "Dark mode";
    if (remember) storage.set("callguard.theme", current);
  }
  const statusNames = { all: "All statuses", violation: "Violations", review: "Needs review", pass: "No findings" };
  function statusOptions() { return [...($("status-menu")?.querySelectorAll('[role="option"]') || [])]; }
  function closeStatusMenu(restoreFocus = false) {
    if ($("status-menu")) $("status-menu").hidden = true;
    $("status-filter")?.setAttribute("aria-expanded", "false");
    if (restoreFocus) $("status-filter")?.focus();
  }
  function openStatusMenu(position = "selected") {
    const menu = $("status-menu");
    if (!menu) return;
    menu.hidden = false;
    $("status-filter").setAttribute("aria-expanded", "true");
    const options = statusOptions();
    const selected = options.find((option) => option.dataset.value === $("status-filter").dataset.value);
    (position === "first" ? options[0] : position === "last" ? options.at(-1) : selected || options[0])?.focus();
  }
  function setStatusFilter(value, render = true) {
    if (!Object.hasOwn(statusNames, value)) return;
    $("status-filter").dataset.value = value;
    if ($("status-filter-label")) $("status-filter-label").textContent = statusNames[value];
    $("status-filter").setAttribute("aria-label", "Filter by audit status: " + statusNames[value]);
    for (const option of statusOptions()) option.setAttribute("aria-selected", String(option.dataset.value === value));
    document.querySelectorAll("[data-status]").forEach((item) => item.setAttribute("aria-pressed", String(item.dataset.status === value)));
    closeStatusMenu();
    if (render) renderQueue();
  }
  function filterFromChart(status) {
    showView("audits");
    setStatusFilter($("status-filter").dataset.value === status ? "all" : status);
    const title = $("calls-title");
    title.tabIndex = -1;
    title.focus({ preventScroll: true });
    document.querySelector(".calls-panel")?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  }
  function initializeStatusMenu() {
    const toggle = $("status-filter");
    toggle.addEventListener("click", () => $("status-menu").hidden ? openStatusMenu() : closeStatusMenu());
    toggle.addEventListener("keydown", (event) => {
      if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
        event.preventDefault(); openStatusMenu(event.key === "Home" ? "first" : event.key === "End" || event.key === "ArrowUp" ? "last" : "selected");
      }
    });
    let typeahead = "";
    let typeaheadTimer;
    for (const option of statusOptions()) {
      option.tabIndex = -1;
      option.addEventListener("click", () => { setStatusFilter(option.dataset.value); toggle.focus(); });
      option.addEventListener("keydown", (event) => {
        const options = statusOptions();
        const index = options.indexOf(option);
        if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
          event.preventDefault();
          const next = event.key === "Home" ? 0 : event.key === "End" ? options.length - 1 : (index + (event.key === "ArrowDown" ? 1 : -1) + options.length) % options.length;
          options[next].focus();
        } else if (event.key === "Escape") {
          event.preventDefault(); event.stopPropagation(); closeStatusMenu(true);
        } else if (event.key === "Tab") {
          toggle.focus();
          closeStatusMenu();
        } else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && event.key !== " ") {
          event.preventDefault(); clearTimeout(typeaheadTimer); typeahead += event.key.toLowerCase();
          options.find((item) => item.textContent.trim().toLowerCase().startsWith(typeahead))?.focus();
          typeaheadTimer = setTimeout(() => { typeahead = ""; }, 600);
        }
      });
    }
    document.addEventListener("click", (event) => { if (!toggle.contains(event.target) && !$("status-menu").contains(event.target)) closeStatusMenu(); });
    $("shown-count").setAttribute("aria-live", "polite");
    setStatusFilter("all", false);
  }

  window.callguard = {
    getSelectedCall: () => state.report?.calls.find((call) => call.call_id === state.selected) || null,
    getReviewCall: () => state.rawCalls.get(state.selected) || null,
    showView,
    clearReviews() { if (state.report) delete state.report.ai_reviews; },
    attachReview(result) {
      if (!state.report || !state.rawCalls.has(result.call_id)) return;
      state.report.ai_reviews = (state.report.ai_reviews || []).filter((review) => review.call_id !== result.call_id);
      state.report.ai_reviews.push(result);
    }
  };
  document.querySelectorAll("[data-view]").forEach((button) => {
    if (!views[button.dataset.view]) return;
    button.title = views[button.dataset.view][0]; button.setAttribute("aria-label", views[button.dataset.view][0]);
    button.addEventListener("click", () => { showView(button.dataset.view); if (mobileSidebar.matches) setSidebar(false, { moveFocus: true }); });
  });
  $("sidebar-toggle")?.addEventListener("click", () => setSidebar(!sidebarIsOpen(), { remember: true, moveFocus: true }));
  $("sidebar-close")?.addEventListener("click", () => setSidebar(false, { remember: true, moveFocus: true }));
  $("sidebar-backdrop")?.addEventListener("click", () => setSidebar(false, { moveFocus: true }));
  mobileSidebar.addEventListener("change", () => setSidebar(!mobileSidebar.matches && desktopSidebarOpen));
  $("theme-toggle")?.addEventListener("click", () => applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark", true));
  const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");
  applyTheme(storage.get("callguard.theme") || (systemTheme.matches ? "dark" : "light"));
  systemTheme.addEventListener("change", () => { if (!storage.get("callguard.theme")) applyTheme(systemTheme.matches ? "dark" : "light"); });
  setSidebar(!mobileSidebar.matches && desktopSidebarOpen);
  initializeStatusMenu();
  $("demo-button").addEventListener("click", loadDemo);
  $("import-button").addEventListener("click", () => $("file-input").click());
  $("file-input").addEventListener("change", (event) => importFile(event.target.files[0]));
  $("export-button").addEventListener("click", exportReport);
  $("search-input").addEventListener("input", () => { showView("audits"); renderQueue(); });
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault(); showView("audits"); setSidebar(true); $("search-input").focus();
    } else if (event.key === "Escape") {
      if (!$("status-menu").hidden) { closeStatusMenu(true); return; }
      if (mobileSidebar.matches && sidebarIsOpen()) setSidebar(false, { moveFocus: true });
    } else if (event.key === "Tab" && mobileSidebar.matches && sidebarIsOpen()) {
      const focusable = [...$("sidebar").querySelectorAll('a[href], button:not(:disabled), input:not(:disabled), [tabindex="0"]')].filter((item) => !item.hidden && item.getClientRects().length);
      const first = focusable[0]; const last = focusable.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    }
  });
  for (const tab of ["findings", "timeline"]) {
    $("tab-" + tab).addEventListener("click", () => setTab(tab));
    $("tab-" + tab).addEventListener("keydown", (event) => {
      if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
        event.preventDefault(); setTab(event.key === "Home" ? "findings" : event.key === "End" ? "timeline" : state.tab === "findings" ? "timeline" : "findings", true);
      }
    });
  }
  loadDemo(); loadPolicy(); loadBenchmark();
})();
