"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const verdicts = { pass: "No findings", review: "Needs review", violation: "Violation" };
  const state = { settings: null, reviews: new Map(), controller: null, generation: 0, saving: false };
  const providers = {
    custom: { label: "Custom provider", provider: "custom", base: "", model: "" },
    openai: { label: "OpenAI", provider: "openai", base: "https://api.openai.com/v1", model: "" },
    anthropic: { label: "Anthropic", provider: "anthropic", base: "https://api.anthropic.com/v1", model: "" },
    gemini: { label: "Google Gemini", provider: "gemini", base: "https://generativelanguage.googleapis.com/v1beta", model: "" },
    groq: { label: "Groq", provider: "custom", base: "https://api.groq.com/openai/v1", model: "" },
    openrouter: { label: "OpenRouter", provider: "custom", base: "https://openrouter.ai/api/v1", model: "" },
    ollama: { label: "Ollama", provider: "custom", base: "http://localhost:11434/v1", model: "" }
  };

  function element(tag, className, text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined) item.textContent = String(text);
    return item;
  }
  function message(id, text, error = false) {
    const target = $(id);
    target.textContent = text;
    target.classList.toggle("error", error);
    target.setAttribute("role", error ? "alert" : "status");
  }
  async function request(path, body, signal) {
    const response = await fetch(path, body === undefined ? { signal } : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal
    });
    let result;
    try { result = await response.json(); }
    catch (_) { throw new Error("The server returned an unreadable response. Please try again."); }
    if (!response.ok) throw new Error(result.error || "The request could not be completed.");
    return result;
  }
  function selected() { return window.signaldesk?.getSelectedCall(); }
  function closeProviderMenu(restoreFocus = false) {
    $("provider-menu").hidden = true;
    $("provider-trigger").setAttribute("aria-expanded", "false");
    if (restoreFocus) $("provider-trigger").focus();
  }
  function chooseProvider(id, preset = false) {
    const choice = providers[id] || providers.custom;
    $("provider-trigger").dataset.value = id;
    $("provider-label").textContent = choice.label;
    for (const option of $("provider-menu").querySelectorAll('[role="option"]')) option.setAttribute("aria-selected", String(option.dataset.value === id));
    if (preset) {
      $("ai-base-url").value = choice.base;
      $("ai-model").value = choice.model;
      $("api-key").value = "";
      $("api-key").placeholder = "Enter an API key if required";
      message("settings-status", "Enter this provider’s model and credentials, then save. Changing provider or endpoint clears the previous key.");
    }
    closeProviderMenu();
  }
  function initializeProviderMenu() {
    const trigger = $("provider-trigger");
    const options = [...$("provider-menu").querySelectorAll('[role="option"]')];
    function open(position = "selected") {
      $("provider-menu").hidden = false;
      trigger.setAttribute("aria-expanded", "true");
      (position === "first" ? options[0] : position === "last" ? options.at(-1) : options.find(o => o.dataset.value === trigger.dataset.value) || options[0]).focus();
    }
    trigger.addEventListener("click", () => $("provider-menu").hidden ? open() : closeProviderMenu());
    trigger.addEventListener("keydown", (event) => {
      if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
        event.preventDefault(); open(event.key === "Home" ? "first" : ["End", "ArrowUp"].includes(event.key) ? "last" : "selected");
      }
    });
    for (const option of options) {
      option.addEventListener("click", () => { chooseProvider(option.dataset.value, true); trigger.focus(); });
      option.addEventListener("keydown", (event) => {
        if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
          event.preventDefault();
          const next = event.key === "Home" ? 0 : event.key === "End" ? options.length - 1 : (options.indexOf(option) + (event.key === "ArrowDown" ? 1 : -1) + options.length) % options.length;
          options[next].focus();
        } else if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); closeProviderMenu(true); }
        else if (event.key === "Tab") { trigger.focus(); closeProviderMenu(); }
      });
    }
    document.addEventListener("click", (event) => { if (!trigger.contains(event.target) && !$("provider-menu").contains(event.target)) closeProviderMenu(); });
  }
  function setSettings(settings) {
    state.settings = settings;
    $("ai-model").value = settings.model;
    $("ai-base-url").value = settings.base_url;
    const id = Object.keys(providers).find(id => id !== "custom" && providers[id].provider === settings.provider && providers[id].base === settings.base_url) || (Object.hasOwn(providers, settings.provider) ? settings.provider : "custom");
    chooseProvider(id);
    $("api-key").placeholder = settings.has_api_key ? "Key saved · enter a replacement" : "Enter an API key if required";
    $("clear-key").disabled = state.saving || !settings.has_api_key;
    $("save-settings").disabled = state.saving;
    updateSelection();
  }
  async function loadSettings() {
    $("save-settings").disabled = true;
    $("clear-key").disabled = true;
    try {
      const settings = await request("/api/settings");
      setSettings(settings);
      message("settings-status", settings.configured ? "AI connection configured for this session." : "Choose a provider and enter its endpoint, model, and credentials to enable review.");
    } catch (error) { message("settings-status", error.message, true); $("save-settings").disabled = false; }
  }
  function reviewIdentity(call) { return call ? JSON.stringify([call.call_id, call.agent_id, call.timeline]) : null; }
  function evidenceList(ids) {
    return element("p", "review-evidence", ids?.length ? "Evidence: " + ids.join(", ") : "No event references supplied.");
  }
  function renderReview(result) {
    const container = $("review-results");
    container.replaceChildren();
    for (const [index, stage] of result.stages.entries()) {
      const section = element("section", "review-stage");
      const heading = element("div", "review-stage-heading");
      heading.append(element("span", "review-stage-number", String(index + 1).padStart(2, "0")), element("h4", "", stage.title));
      section.append(heading);
      if (stage.agents) {
        const agents = element("div", "review-agents");
        for (const agent of stage.agents) {
          const item = element("article", "review-agent");
          const top = element("div", "review-agent-heading");
          top.append(element("strong", "", agent.name), element("span", "status-label " + agent.verdict, verdicts[agent.verdict] || "Needs review"));
          item.append(top, element("p", "", agent.summary), evidenceList(agent.evidence));
          if (agent.disagreements?.length) item.append(element("p", "review-disagreement", "Discussion: " + agent.disagreements.join(" ")));
          agents.append(item);
        }
        section.append(agents);
      }
      if (stage.conclusion) {
        const conclusion = stage.conclusion;
        const item = element("div", "review-conclusion");
        item.append(element("strong", "status-label " + conclusion.verdict, verdicts[conclusion.verdict] || "Needs review"), element("p", "", conclusion.summary), evidenceList(conclusion.evidence));
        if (conclusion.disagreements?.length) {
          item.append(element("strong", "", "Remaining disagreements"));
          const list = element("ul");
          for (const disagreement of conclusion.disagreements) list.append(element("li", "", disagreement));
          item.append(list);
        }
        section.append(item);
      }
      container.append(section);
    }
    container.append(element("p", "review-meta", result.model + " · " + (result.duration_ms / 1000).toLocaleString(undefined, { maximumFractionDigits: 2 }) + " seconds · Event-rule findings remain authoritative."));
  }
  function updateSelection() {
    const call = selected();
    const running = Boolean(state.controller);
    $("review-button").disabled = !call || running || state.saving || !state.settings;
    $("review-button").textContent = running ? "Reviewing…" : state.settings?.configured ? "Run review" : "Configure AI";
    $("ai-review-panel").setAttribute("aria-busy", String(running));
    const result = state.reviews.get(reviewIdentity(call));
    if (result) renderReview(result);
    else $("review-results").replaceChildren();
    if (!running) message("review-progress", result ? "Three-stage review complete." : state.settings?.configured ? "Three reviewers examine the selected call and discuss their findings." : "Configure an AI provider in Settings to review this call.");
  }
  function cancelReview() {
    state.generation += 1;
    state.controller?.abort();
    state.controller = null;
  }
  async function runReview() {
    if (!state.settings?.configured) {
      window.signaldesk?.showView("settings");
      $("provider-trigger").focus();
      return;
    }
    const source = window.signaldesk?.getReviewCall();
    const call = selected();
    if (!source || !call || state.controller) return;
    const identity = reviewIdentity(call);
    const generation = ++state.generation;
    const controller = new AbortController();
    state.controller = controller;
    updateSelection();
    message("review-progress", "Review in progress: independent checks → peer discussion → conclusion. Reviewer rounds run in parallel.");
    $("review-results").replaceChildren();
    const timeout = setTimeout(() => controller.abort("timeout"), 45000);
    try {
      const result = await request("/api/review", { calls: [source] }, controller.signal);
      if (generation !== state.generation) return;
      state.reviews.set(identity, result);
      window.signaldesk?.attachReview?.(result);
      renderReview(result);
      message("review-progress", "Three-stage review complete.");
    } catch (error) {
      if (generation !== state.generation) return;
      message("review-progress", controller.signal.aborted ? "The review timed out. Please try again." : error.message, true);
    } finally {
      clearTimeout(timeout);
      if (generation === state.generation) {
        state.controller = null;
        $("review-button").disabled = false;
        $("review-button").textContent = "Run review";
        $("ai-review-panel").setAttribute("aria-busy", "false");
      }
    }
  }
  async function saveSettings(event, clear = false) {
    event?.preventDefault();
    if (state.saving) return;
    const model = $("ai-model").value.trim();
    if (!clear && !model) { message("settings-status", "Enter a model name.", true); $("ai-model").focus(); return; }
    const base_url = $("ai-base-url").value.trim();
    if (!clear && !base_url) { message("settings-status", "Enter an API base URL.", true); $("ai-base-url").focus(); return; }
    const provider = (providers[$("provider-trigger").dataset.value] || providers.custom).provider;
    const body = clear ? {} : { provider, base_url, model };
    const key = $("api-key").value.trim();
    if (clear || key) body.api_key = clear ? "" : key;
    state.saving = true;
    cancelReview();
    updateSelection();
    $("save-settings").disabled = true;
    $("clear-key").disabled = true;
    $("api-key").value = "";
    $("api-key").type = "password";
    if ($("toggle-key")) { $("toggle-key").textContent = "Show"; $("toggle-key").setAttribute("aria-pressed", "false"); $("toggle-key").setAttribute("aria-label", "Show API key"); }
    message("settings-status", clear ? "Removing API key…" : "Saving settings…");
    try {
      const settings = await request("/api/settings", body);
      state.reviews.clear();
      window.signaldesk?.clearReviews?.();
      setSettings(settings);
      message("settings-status", settings.configured ? "AI connection saved for this session." : "Settings saved. Add credentials or use a local endpoint to enable review.");
    } catch (error) { message("settings-status", error.message, true); }
    finally {
      state.saving = false;
      $("save-settings").disabled = false;
      $("clear-key").disabled = !state.settings?.has_api_key;
      updateSelection();
    }
  }

  $("settings-form").addEventListener("submit", saveSettings);
  $("clear-key").addEventListener("click", (event) => saveSettings(event, true));
  $("review-button").addEventListener("click", runReview);
  $("toggle-key")?.addEventListener("click", () => {
    const show = $("api-key").type === "password";
    $("api-key").type = show ? "text" : "password";
    $("toggle-key").textContent = show ? "Hide" : "Show";
    $("toggle-key").setAttribute("aria-pressed", String(show));
    $("toggle-key").setAttribute("aria-label", show ? "Hide API key" : "Show API key");
  });
  window.addEventListener("signaldesk:selection", () => { cancelReview(); updateSelection(); });
  window.addEventListener("signaldesk:report", () => { cancelReview(); state.reviews.clear(); updateSelection(); });
  initializeProviderMenu();
  loadSettings();
})();
