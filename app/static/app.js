(() => {
  const $ = (id) => document.getElementById(id);

  const state = {
    currentTrain: null,
    currentTrainName: "",
    currentFrom: "",
    currentTo: "",
    currentDate: null,
    autoRefreshTimer: null,
    statusVersion: 0,
    statusBusy: false,
    asking: false,
    finished: false,
    searchDebounce: null,
    chatHistory: [],
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function formatDelay(min) {
    if (min <= 5) return "ON TIME";
    if (min < 60) return `DELAYED +${min}m`;
    const h = Math.floor(min / 60);
    const m = min % 60;
    return `DELAYED +${h}h ${m}m`;
  }

  function severityClass(severity) {
    switch (severity) {
      case "MINOR": return "minor";
      case "MODERATE": return "moderate";
      case "SEVERE": return "severe";
      default: return "on-time";
    }
  }

  function updateISTClock() {
    try {
      const now = new Date();
      const ist = new Intl.DateTimeFormat("en-IN", {
        timeZone: "Asia/Kolkata",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      }).format(now);
      $("server-clock").textContent = `IST ${ist}`;
    } catch {
      $("server-clock").textContent = "IST Live";
    }
  }

  const SUN_SVG = '<svg class="ui-icon" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>';
  const MOON_SVG = '<svg class="ui-icon" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79Z"/></svg>';

  function initTheme() {
    const saved = localStorage.getItem("railpulse-theme");
    const theme = saved === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", theme);
    $("theme-icon").innerHTML = theme === "dark" ? SUN_SVG : MOON_SVG;

    $("theme-toggle").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("railpulse-theme", next);
      $("theme-icon").innerHTML = next === "dark" ? SUN_SVG : MOON_SVG;
    });
  }

  function initCardTilt() {
    const card = $("ticket-card");
    if (!card || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    card.addEventListener("mousemove", (e) => {
      if (window.innerWidth < 900) return;
      const rect = card.getBoundingClientRect();
      const x = (e.clientX - rect.left) / rect.width - 0.5;
      const y = (e.clientY - rect.top) / rect.height - 0.5;
      card.style.transform = `perspective(1200px) rotateX(${(-y * 2.2).toFixed(2)}deg) rotateY(${(x * 2.2).toFixed(2)}deg)`;
    });
    card.addEventListener("mouseleave", () => {
      card.style.transform = "";
    });
  }

  function showError(msg) {
    const banner = $("error-banner");
    banner.textContent = msg;
    banner.classList.remove("hidden");
  }

  function hideError() {
    $("error-banner").classList.add("hidden");
  }

  function showNotice(msg) {
    const banner = $("notice-banner");
    if (!msg) {
      banner.classList.add("hidden");
      return;
    }
    banner.textContent = msg;
    banner.classList.remove("hidden");
  }

  async function loadHealth() {
    try {
      const res = await fetch("/api/health");
      if (!res.ok) return;
      const data = await res.json();
      const pill = $("feed-pill");
      const text = $("feed-pill-text");
      if (data.is_demo_default) {
        pill.classList.remove("live");
        text.textContent = `Demo mode · Simulated trains`;
      } else {
        pill.classList.add("live");
        text.textContent = `Live train tracking`;
      }
      pill.title = `Provider: ${data.provider} · Forecast: ${data.delay_model_version}`;
      const snaps = data.telemetry?.snapshots ?? 0;
      const saved = data.cache_stats?.saved_calls ?? 0;
      const hitRate = data.cache_stats?.hit_rate_pct ?? 0;
      $("telemetry-info").textContent =
        `On-demand cache · Saved calls: ${saved} (${hitRate}% hit) · Telemetry: ${snaps}`;
    } catch {
      $("feed-pill-text").textContent = "Backend unreachable";
    }
  }

  function railIcon(name) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("class", "rail-icon");
    svg.setAttribute("width", "18");
    svg.setAttribute("height", "18");
    const use = document.createElementNS(ns, "use");
    use.setAttribute("href", "/static/rail-icons.svg#" + name);
    svg.appendChild(use);
    return svg;
  }

  async function loadPopularTrains() {
    try {
      const res = await fetch("/api/trains/search?q=&limit=8");
      if (!res.ok) return;
      const data = await res.json();
      const wrap = $("popular-chips");
      wrap.replaceChildren();
      for (const t of data.results || []) {
        const btn = el("button", "chip-btn");
        const profile = /vande bharat|shatabdi/i.test(t.train_type) ? "bullet" : "electric";
        btn.innerHTML = `
          <span class="train-id"></span>
          <svg class="train-profile" width="108" height="40" aria-hidden="true" focusable="false">
            <use href="/static/rail-icons.svg#${profile}"/>
          </svg>`;
        btn.querySelector(".train-id").append(t.train_number);
        btn.append(el("span", "quick-name", t.train_name),
                   el("span", "quick-route", `${t.source_code}  →  ${t.destination_code}`));
        btn.type = "button";
        btn.title = t.train_name;
        btn.addEventListener("click", () => {
          $("train-input").value = t.train_number;
          fetchTrainStatus(t.train_number, $("date-input").value || null, false);
        });
        wrap.appendChild(btn);
      }
      const row = wrap.closest(".quick-row");
      if (!row || !wrap.childElementCount) return;
      row.hidden = false;
      const prev = row.querySelector("[data-prev]");
      const next = row.querySelector("[data-next]");
      const sync = () => {
        prev.disabled = wrap.scrollLeft < 1;
        next.disabled = wrap.scrollLeft + wrap.clientWidth >= wrap.scrollWidth - 1;
      };
      function slide(direction) {
        const step = wrap.firstElementChild.offsetWidth + parseFloat(getComputedStyle(wrap).columnGap);
        const page = Math.max(1, Math.round(wrap.clientWidth / step));
        const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
        wrap.scrollBy({ left: direction * page * step, behavior: reduced ? "instant" : "smooth" });
      }
      prev.addEventListener("click", () => slide(-1));
      next.addEventListener("click", () => slide(1));
      wrap.addEventListener("scroll", sync, { passive: true });
      new ResizeObserver(sync).observe(wrap);
      sync();
    } catch {
      // Ignore silently on initial load
    }
  }

  async function handleAutocomplete(query) {
    const list = $("autocomplete-list");
    if (query.trim().length < 2) {
      list.classList.add("hidden");
      return;
    }
    try {
      const res = await fetch(`/api/trains/search?q=${encodeURIComponent(query)}&limit=6`);
      if (!res.ok) return;
      const data = await res.json();
      list.replaceChildren();
      if (!data.results || data.results.length === 0) {
        list.classList.add("hidden");
        return;
      }
      for (const t of data.results) {
        const item = el("button", "ac-item");
        item.type = "button";
        const left = el("div");
        left.appendChild(el("div", "ac-title", `${t.train_number} — ${t.train_name}`));
        left.appendChild(el("div", "ac-sub", `${t.source_name} (${t.source_code}) → ${t.destination_name} (${t.destination_code})`));
        const right = el("span", "type-badge", t.train_type);
        item.appendChild(left);
        item.appendChild(right);
        item.addEventListener("click", () => {
          $("train-input").value = t.train_number;
          list.classList.add("hidden");
          fetchTrainStatus(t.train_number, $("date-input").value || null, false);
        });
        list.appendChild(item);
      }
      list.classList.remove("hidden");
    } catch {
      list.classList.add("hidden");
    }
  }

  function updateUrlParams(trainNumber, dateStr) {
    const url = new URL(window.location.href);
    url.searchParams.set("train", trainNumber);
    url.searchParams.delete("view");
    if (dateStr) {
      url.searchParams.set("date", dateStr);
    } else {
      url.searchParams.delete("date");
    }
    window.history.replaceState({}, "", url.toString());
  }

  function showTrainMap() {
    if (window.RailFlight?.open()) return;
    const card = $("map-card");
    card.focus({ preventScroll: true });
    card.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth", block: "start" });
    window.RailPulseMap?.focusTrain();
  }

  async function fetchTrainStatus(trainNumber, dateStr = null, refresh = false, target = "") {
    const cleaned = String(trainNumber || "").trim();
    if (!/^\d{5}$/.test(cleaned)) {
      showError("Please enter a valid 5-digit Indian Railways train number (for example: 12952).");
      return;
    }

    if (refresh && (state.statusBusy || state.asking)) return;
    const version = ++state.statusVersion;
    state.statusBusy = true;
    if (refresh) {
      $("map-warning").textContent = "Checking for updates…";
    } else {
      hideError();
      $("autocomplete-list").classList.add("hidden");
      $("loading-state").classList.remove("hidden");
    }
    const params = new URLSearchParams();
    if (dateStr) params.set("date", dateStr);
    if (refresh) params.set("refresh", "true");
    const qs = params.toString() ? "?" + params : "";

    try {
      const res = await fetch("/api/trains/" + cleaned + "/status" + qs);
      const payload = await res.json();
      if (version !== state.statusVersion) return;
      if (!res.ok) {
        if (refresh) $("map-warning").textContent = "Refresh failed. Showing the previous status.";
        else showError(payload.detail || "Unable to fetch live train status right now.");
        return;
      }
      state.currentTrain = cleaned;
      state.currentDate = dateStr;
      if (!refresh) updateUrlParams(cleaned, dateStr);
      renderDashboard(payload);
      if (!refresh) loadHealth();
      scheduleAutoRefresh();
      if (target === "map") showTrainMap();
      if (target === "dashboard") $("dashboard").scrollIntoView({ block: "start" });
    } catch {
      if (version !== state.statusVersion) return;
      if (refresh) $("map-warning").textContent = "Refresh failed. Showing the previous status.";
      else showError("Network error while reaching the RailPulse backend.");
    } finally {
      if (version === state.statusVersion) {
        state.statusBusy = false;
        if (!state.asking) $("loading-state").classList.add("hidden");
      }
    }
  }

  async function submitAskQuestion(question, opts = {}) {
    const cleaned = (question || "").trim();
    if (cleaned.length < 2 || state.asking) return;
    const version = state.statusVersion;
    state.asking = true;
    hideError();
    $("loading-state").classList.remove("hidden");
    try {
      const lang = window.RailPulseVoice ? window.RailPulseVoice.getLanguage() : "en";
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: cleaned,
          train_number: state.currentTrain || null,
          history: state.chatHistory.slice(-6),
          language: lang,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        showError(data.detail || "Could not process your question.");
        return;
      }

      state.chatHistory.push({ role: "user", content: cleaned });
      state.chatHistory.push({ role: "assistant", content: data.answer });

      $("ai-answer-card").classList.remove("hidden");
      $("ai-answer-text").textContent = data.answer;
      $("ai-answer-meta").textContent = `Intent: ${data.intent} · ${data.answer_source}`;
      if (data.policy_url?.startsWith("https://contents.irctc.co.in/en/")) {
        const link = el("a", "", "Read the IRCTC rules ↗");
        link.href = data.policy_url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        $("ai-answer-meta").append(" · ", link);
      }
      renderChatThread();
      renderAiSuggestions(data.journey_options?.length ? data.journey_options : data.suggestions || [], data.service_date);
      renderAiQuickActions(data.live_status || null);
      renderFollowUps(data.follow_ups || []);
      $("ask-input").value = "";

      if (data.live_status && version === state.statusVersion) {
        state.statusVersion++;
        state.statusBusy = false;
        state.currentTrain = data.live_status.train_number;
        state.currentDate = null;
        updateUrlParams(data.live_status.train_number, null);
        renderDashboard(data.live_status);
        scheduleAutoRefresh();
      }

      // Speak the assistant reply aloud when voice mode is enabled & question was asked via mic
      if (opts.fromVoice && window.RailPulseVoice && window.RailPulseVoice.isVoiceEnabled()) {
        window.RailPulseVoice.speak(data.answer);
      }
    } catch {
      showError("Network error while asking the assistant.");
    } finally {
      state.asking = false;
      if (!state.statusBusy) $("loading-state").classList.add("hidden");
    }
  }

  // Expose safe bridge for voice.js
  window.railPulseAsk = submitAskQuestion;
  window.showRailPulseNotice = showNotice;

  function renderChatThread() {
    const thread = $("ai-thread");
    if (!thread) return;
    thread.replaceChildren();
    for (const turn of state.chatHistory) {
      thread.appendChild(el("div", `chat-bubble ${turn.role}`, turn.content));
    }
    thread.scrollTop = thread.scrollHeight;
  }

  function renderAiSuggestions(suggestions, serviceDate) {
    const wrap = $("ai-suggestions");
    if (!wrap) return;
    wrap.replaceChildren();
    if (!suggestions || !suggestions.length) {
      wrap.classList.add("hidden");
      return;
    }
    wrap.classList.remove("hidden");
    wrap.appendChild(el("span", "ai-sugg-label", suggestions[0].from_code ? "Track train" : "Similar trains:"));
    for (const s of suggestions) {
      const btn = el("button", "ai-train-pill");
      btn.type = "button";
      btn.appendChild(el("span", "pill-num", s.train_number));
      const shortRoute = s.source_code && s.destination_code ? ` · ${s.source_code}→${s.destination_code}` : "";
      btn.appendChild(el("span", "", `${s.train_name}${shortRoute}`));
      btn.addEventListener("click", () => {
        if (s.from_code) {
          fetchTrainStatus(s.train_number, serviceDate || null, false);
          return;
        }
        submitAskQuestion(`Status of ${s.train_number} ${s.train_name}`);
      });
      wrap.appendChild(btn);
    }
  }

  function renderAiQuickActions(live) {
    const wrap = $("ai-actions");
    if (!wrap) return;
    wrap.replaceChildren();
    if (!live) {
      wrap.classList.add("hidden");
      return;
    }
    const actions = [
      { label: "Live Ticket", target: "ticket-card" },
      { label: "Corridor Map", target: "map-card" },
      { label: "Coach Position", target: "coach-card" },
      { label: "Route Stops", target: "timeline-list" },
    ];
    let added = 0;
    for (const act of actions) {
      const node = $(act.target);
      if (!node || node.classList.contains("hidden")) continue;
      const chip = el("button", "ai-action-chip", act.label);
      chip.type = "button";
      chip.addEventListener("click", () => node.scrollIntoView({ behavior: "smooth", block: "center" }));
      wrap.appendChild(chip);
      added++;
    }
    wrap.classList.toggle("hidden", added === 0);
  }

  function renderFollowUps(items) {
    const wrap = $("ai-followups");
    if (!wrap) return;
    wrap.replaceChildren();
    if (!items || items.length === 0) {
      wrap.classList.add("hidden");
      return;
    }
    wrap.classList.remove("hidden");
    for (const promptText of items) {
      const chip = el("button", "followup-chip", promptText);
      chip.type = "button";
      chip.addEventListener("click", () => {
        $("tab-ask").click();
        submitAskQuestion(promptText);
      });
      wrap.appendChild(chip);
    }
  }

  async function handleAskSubmit(e) {
    e.preventDefault();
    await submitAskQuestion($("ask-input").value);
  }

  function renderDashboard(data) {
    $("dashboard").classList.remove("hidden");
    const heroStage = $("hero-stage");
    if (heroStage) heroStage.classList.add("compact");
    showNotice(data.is_demo && data.data_source === "demo"
      ? "Demo mode · Times and positions are simulated in Indian Standard Time."
      : data.warning || "");

    $("train-number-badge").textContent = data.train_number;
    $("train-type-badge").textContent = data.train_type;

    const srcBadge = $("source-badge");
    const ttl = data.cache_expires_in_seconds || 0;
    const ttlLabel = ttl >= 3600
      ? `${(ttl / 3600).toFixed(ttl % 3600 === 0 ? 0 : 1)}h`
      : ttl >= 60
        ? `${Math.round(ttl / 60)}m`
        : `${ttl}s`;
    if (data.is_demo) {
      srcBadge.textContent = data.data_source === "demo_fallback"
        ? "DEMO FALLBACK"
        : data.cached
          ? `DEMO • CACHED (${ttlLabel})`
          : "DEMO • ON-DEMAND";
      srcBadge.classList.remove("live");
    } else {
      srcBadge.textContent = data.cached ? `LIVE • CACHED (${ttlLabel})` : `LIVE • FRESH (${ttlLabel} TTL)`;
      srcBadge.classList.add("live");
    }

    $("train-name").textContent = data.train_name;
    $("train-route").textContent = `${data.source_name} (${data.source_code}) → ${data.destination_name} (${data.destination_code})`;
    state.currentTrainName = data.train_name || "";
    state.currentFrom = data.source_code || "";
    state.currentTo = data.destination_code || "";
    state.currentDate = data.journey_date || state.currentDate;
    state.finished = ["ARRIVED", "CANCELLED"].includes(data.run_state);
    for (const id of ["auto-refresh", "map-follow"]) {
      $(id).disabled = state.finished;
      if (state.finished) $(id).checked = false;
    }

    const delayPill = $("delay-pill");
    delayPill.className = `led-status ${severityClass(data.delay_severity)}`;
    delayPill.textContent = formatDelay(data.current_delay_minutes);

    $("status-message").textContent = data.status_message;
    $("progress-origin").textContent = data.source_code;
    $("progress-dest").textContent = data.destination_code;
    $("progress-center").textContent = `${data.distance_covered_km} km / ${data.total_distance_km} km (${data.progress_pct}%)`;
    $("progress-fill").style.width = `${data.progress_pct}%`;
    $("train-marker").style.left = `${data.progress_pct}%`;

    const runState = $("metric-state");
    runState.textContent = data.run_state.replaceAll("_", " ");
    runState.closest(".lcd-tile").dataset.state = data.run_state;
    $("metric-next").textContent = data.next_station_code
      ? `${data.next_station_code} · ${data.next_station_eta || "--"}${data.next_station_platform ? ` (PF ${data.next_station_platform})` : ""}`
      : "Destination";
    $("metric-speed").textContent = data.average_speed_kmph > 0 ? `${data.average_speed_kmph} km/h` : "--";
    $("metric-date").textContent = data.journey_date;
    $("metric-updated").textContent = data.last_updated_ist;

    // Sync floating mini status bar
    $("mini-bar-num").textContent = data.train_number;
    $("mini-bar-delay").textContent = formatDelay(data.current_delay_minutes);
    $("mini-bar-fill").style.width = `${data.progress_pct}%`;
    $("mini-bar-pct").textContent = `${Math.round(data.progress_pct)}%`;

    renderGauges(data);
    renderCorridorMap(data);
    window.RailFlight?.update(data);
    renderCoachStrip(data.coach_position);
    renderTimeline(data);
    renderForecast(data.prediction);
    window.RailTools?.update(data);
  }

  function renderGauges(data) {
    const speedHost = $("speed-gauge");
    const ringHost = $("progress-ring");
    if (!speedHost || !ringHost) return;

    const ns = "http://www.w3.org/2000/svg";
    const speed = Math.max(0, Math.min(160, Number(data.average_speed_kmph) || 0));
    const speedFrac = speed / 160;
    $("gauge-speed-val").textContent = speed > 0 ? `${speed.toFixed(1)} km/h` : "--";

    // Semi-circular speedometer
    const sSvg = document.createElementNS(ns, "svg");
    sSvg.setAttribute("viewBox", "0 0 120 72");
    sSvg.setAttribute("width", "112");
    sSvg.setAttribute("height", "68");

    const bgArc = document.createElementNS(ns, "path");
    bgArc.setAttribute("d", "M 14 60 A 46 46 0 0 1 106 60");
    bgArc.setAttribute("fill", "none");
    bgArc.setAttribute("stroke", "rgba(100,116,139,0.28)");
    bgArc.setAttribute("stroke-width", "10");
    bgArc.setAttribute("stroke-linecap", "round");
    sSvg.appendChild(bgArc);

    const arcLen = Math.PI * 46;
    const fgArc = document.createElementNS(ns, "path");
    fgArc.setAttribute("d", "M 14 60 A 46 46 0 0 1 106 60");
    fgArc.setAttribute("fill", "none");
    fgArc.setAttribute("stroke", speed >= 100 ? "#ea580c" : speed >= 50 ? "#0d9488" : "#64748b");
    fgArc.setAttribute("stroke-width", "10");
    fgArc.setAttribute("stroke-linecap", "round");
    fgArc.setAttribute("stroke-dasharray", `${(arcLen * speedFrac).toFixed(1)} ${arcLen.toFixed(1)}`);
    sSvg.appendChild(fgArc);

    const angleRad = Math.PI - speedFrac * Math.PI;
    const nx = 60 + 36 * Math.cos(angleRad);
    const ny = 60 - 36 * Math.sin(angleRad);
    const needle = document.createElementNS(ns, "line");
    needle.setAttribute("x1", "60");
    needle.setAttribute("y1", "60");
    needle.setAttribute("x2", nx.toFixed(1));
    needle.setAttribute("y2", ny.toFixed(1));
    needle.setAttribute("stroke", "var(--text)");
    needle.setAttribute("stroke-width", "3");
    needle.setAttribute("stroke-linecap", "round");
    sSvg.appendChild(needle);

    const hub = document.createElementNS(ns, "circle");
    hub.setAttribute("cx", "60");
    hub.setAttribute("cy", "60");
    hub.setAttribute("r", "5");
    hub.setAttribute("fill", "#ea580c");
    sSvg.appendChild(hub);

    speedHost.replaceChildren(sSvg);

    // Circular progress ring
    const pct = Math.max(0, Math.min(100, Number(data.progress_pct) || 0));
    $("gauge-pct-val").textContent = `${pct.toFixed(1)}%`;

    const rSvg = document.createElementNS(ns, "svg");
    rSvg.setAttribute("viewBox", "0 0 80 80");
    rSvg.setAttribute("width", "68");
    rSvg.setAttribute("height", "68");

    const circ = 2 * Math.PI * 30;
    const rBg = document.createElementNS(ns, "circle");
    rBg.setAttribute("cx", "40");
    rBg.setAttribute("cy", "40");
    rBg.setAttribute("r", "30");
    rBg.setAttribute("fill", "none");
    rBg.setAttribute("stroke", "rgba(100,116,139,0.24)");
    rBg.setAttribute("stroke-width", "8");
    rSvg.appendChild(rBg);

    const rFg = document.createElementNS(ns, "circle");
    rFg.setAttribute("cx", "40");
    rFg.setAttribute("cy", "40");
    rFg.setAttribute("r", "30");
    rFg.setAttribute("fill", "none");
    rFg.setAttribute("stroke", "#0d9488");
    rFg.setAttribute("stroke-width", "8");
    rFg.setAttribute("stroke-linecap", "round");
    rFg.setAttribute("stroke-dasharray", `${(circ * (pct / 100)).toFixed(1)} ${circ.toFixed(1)}`);
    rFg.setAttribute("transform", "rotate(-90 40 40)");
    rSvg.appendChild(rFg);

    const rTxt = document.createElementNS(ns, "text");
    rTxt.setAttribute("x", "40");
    rTxt.setAttribute("y", "44");
    rTxt.setAttribute("text-anchor", "middle");
    rTxt.setAttribute("fill", "var(--text)");
    rTxt.setAttribute("font-size", "13");
    rTxt.setAttribute("font-weight", "800");
    rTxt.textContent = `${Math.round(pct)}%`;
    rSvg.appendChild(rTxt);

    ringHost.replaceChildren(rSvg);
  }

  function classifyCoach(code) {
    const c = code.toUpperCase();
    if (c === "ENG" || c === "LOCO" || c === "WAP") return { cls: "c-eng", label: "Locomotive" };
    if (c.startsWith("H") || c.startsWith("E1") || c.startsWith("E2") || c.startsWith("EC") || c.startsWith("EA")) {
      return { cls: "c-1ac", label: "First AC / Executive" };
    }
    if (c.startsWith("A") && !c.startsWith("AC")) return { cls: "c-2ac", label: "2-Tier AC" };
    if (c.startsWith("B") || c.startsWith("C") || c.startsWith("M") || c.startsWith("BE")) {
      return { cls: "c-3ac", label: "3-Tier AC / Chair Car" };
    }
    if (c === "PC" || c.startsWith("PANTRY")) return { cls: "c-pc", label: "Pantry Car" };
    if (c.startsWith("S") && c !== "SLR" && !c.startsWith("SLR")) return { cls: "c-sl", label: "Sleeper Class" };
    return { cls: "c-gen", label: "General / Luggage / Power Car" };
  }

  function renderCoachStrip(coachPosition) {
    const card = $("coach-card");
    const strip = $("coach-strip");
    if (!card || !strip) return;
    if (!coachPosition || !coachPosition.trim()) {
      card.classList.add("hidden");
      return;
    }
    const codes = coachPosition.split("-").map((s) => s.trim()).filter(Boolean);
    if (!codes.length) {
      card.classList.add("hidden");
      return;
    }
    card.classList.remove("hidden");
    $("coach-count-pill").textContent = `${codes.length} coaches`;
    strip.replaceChildren();
    codes.forEach((code, idx) => {
      const { cls, label } = classifyCoach(code);
      const car = el("div", `coach-car ${cls}`, code);
      car.setAttribute("role", "listitem");
      car.title = `Position #${idx + 1}: ${code} — ${label}`;
      strip.appendChild(car);
    });
  }

  function renderCorridorMap(data) {
    $("route-origin").textContent = data.track_source
      ? "Track geometry · " + data.track_source + "."
      : "Lines connect known points.";
    // Prefer real interactive Leaflet map; fall back cleanly to SVG corridor if CDN is unavailable.
    if (window.RailPulseMap && typeof window.RailPulseMap.render === "function") {
      if (window.RailPulseMap.render(data)) return;
    }
    const card = $("map-card");
    const host = $("corridor-map");
    if (!card || !host) return;
    const pts = (data.stops || []).filter((s) => typeof s.latitude === "number" && typeof s.longitude === "number");
    const pin = data.run_state === "CANCELLED" ? null : data.map_position;
    const extent = pin ? [...pts, pin] : pts;
    if (!extent.length) return;
    card.classList.remove("hidden");
    host.replaceChildren();

    const ns = "http://www.w3.org/2000/svg";
    const W = 720;
    const H = 250;
    const padX = 56;
    const padY = 38;

    const lats = extent.map((p) => p.latitude);
    const lngs = extent.map((p) => p.longitude);
    const minLat = Math.min(...lats);
    const maxLat = Math.max(...lats);
    const minLng = Math.min(...lngs);
    const maxLng = Math.max(...lngs);
    const spanLat = Math.max(1.2, maxLat - minLat);
    const spanLng = Math.max(1.6, maxLng - minLng);

    // Maintain natural aspect ratio inside the SVG viewport
    const scale = Math.min((W - padX * 2) / spanLng, (H - padY * 2) / spanLat);
    const drawW = spanLng * scale;
    const drawH = spanLat * scale;
    const offsetX = (W - drawW) / 2;
    const offsetY = (H - drawH) / 2;

    const proj = (lat, lng) => [
      offsetX + (lng - minLng) * scale,
      offsetY + (maxLat - lat) * scale,
    ];

    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("width", "100%");
    svg.setAttribute("height", "240");

    // Subtle radar grid rings
    for (const [cx, cy, r] of [[W * 0.5, H * 0.5, 110], [W * 0.5, H * 0.5, 190]]) {
      const ring = document.createElementNS(ns, "circle");
      ring.setAttribute("cx", cx);
      ring.setAttribute("cy", cy);
      ring.setAttribute("r", r);
      ring.setAttribute("fill", "none");
      ring.setAttribute("stroke", "rgba(100,116,139,0.12)");
      ring.setAttribute("stroke-dasharray", "4 6");
      svg.appendChild(ring);
    }

    const coords = pts.map((p) => proj(p.latitude, p.longitude));
    const fullPathD = coords.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");

    const line = document.createElementNS(ns, "path");
    line.setAttribute("d", fullPathD);
    line.setAttribute("fill", "none");
    line.setAttribute("stroke", "var(--teal)");
    line.setAttribute("stroke-width", "4");
    svg.appendChild(line);

    // Station nodes + labels
    pts.forEach((p, idx) => {
      const [x, y] = coords[idx];
      const isEnd = idx === 0 || idx === pts.length - 1;
      const dot = document.createElementNS(ns, "circle");
      dot.setAttribute("cx", x);
      dot.setAttribute("cy", y);
      dot.setAttribute("r", isEnd ? "6.5" : "4.5");
      dot.setAttribute("fill", p.status === "DEPARTED" ? "#0d9488" : p.status === "AT_STATION" ? "#ea580c" : "#fff");
      dot.setAttribute("stroke", p.status === "UPCOMING" ? "#64748b" : "#0f172a");
      dot.setAttribute("stroke-width", "2");
      const title = document.createElementNS(ns, "title");
      title.textContent = `${p.station_name} (${p.station_code}) · ${p.distance_km} km · ETA ${p.expected_arrival || p.expected_departure || "--"}`;
      dot.appendChild(title);
      svg.appendChild(dot);

      const showLbl = isEnd || pts.length <= 9 || idx % 2 === 0;
      if (showLbl) {
        const lbl = document.createElementNS(ns, "text");
        lbl.setAttribute("x", x);
        lbl.setAttribute("y", y - 12);
        lbl.setAttribute("text-anchor", "middle");
        lbl.setAttribute("fill", isEnd ? "var(--text)" : "var(--muted)");
        lbl.setAttribute("font-size", isEnd ? "11.5" : "9.5");
        lbl.setAttribute("font-weight", isEnd ? "800" : "700");
        lbl.setAttribute("font-family", "ui-monospace, Menlo, monospace");
        lbl.textContent = p.station_code;
        svg.appendChild(lbl);
      }
    });

    if (pin) {
      const [x, y] = proj(pin.latitude, pin.longitude);
      const marker = document.createElementNS(ns, "circle");
      marker.setAttribute("cx", x);
      marker.setAttribute("cy", y);
      marker.setAttribute("r", "9");
      marker.setAttribute("fill", "#ea580c");
      marker.setAttribute("stroke", "#fff");
      marker.setAttribute("stroke-width", "3");
      svg.appendChild(marker);
    }

    host.appendChild(svg);
  }

  function renderTimeline(data) {
    const wrap = $("timeline-list");
    wrap.replaceChildren();

    let anchorPlaced = false;
    for (const stop of data.stops || []) {
      const statusCls = stop.status.toLowerCase();
      const isCurrentAnchor =
        stop.status === "AT_STATION" ||
        (!anchorPlaced && stop.station_code === data.current_station_code && data.run_state === "IN_TRANSIT");
      if (isCurrentAnchor) anchorPlaced = true;

      const row = el("div", `stop-row ${statusCls}${isCurrentAnchor ? " current-anchor" : ""}`);
      if (isCurrentAnchor) row.id = "current-stop-anchor";

      const rail = el("div", "stop-rail");
      rail.appendChild(el("span", "stop-dot"));

      const body = el("div", "stop-body");
      const titleLine = el("div");
      titleLine.appendChild(el("span", "stop-name", stop.station_name));
      titleLine.appendChild(el("span", "stop-code", stop.station_code));
      body.appendChild(titleLine);

      const metaParts = [`${stop.distance_km} km`, `Day ${stop.day}`];
      if (stop.platform) metaParts.push(`PF ${stop.platform}`);
      if (stop.halt_minutes > 0) metaParts.push(`Halt ${stop.halt_minutes}m`);
      if (stop.status === "AT_STATION") metaParts.push("Current");
      body.appendChild(el("div", "stop-meta", metaParts.join(" · ")));

      const times = el("div", "stop-times");
      const exp = stop.expected_arrival || stop.expected_departure || "--";
      const sch = stop.scheduled_arrival || stop.scheduled_departure || "--";
      times.appendChild(el("div", "time-exp", `${exp} IST`));
      times.appendChild(el("div", "time-sched", `Sch ${sch}`));

      const delayVal = stop.delay_minutes || 0;
      const badgeCls = delayVal <= 5 ? "ok" : delayVal <= 25 ? "late" : "bad";
      times.appendChild(el("span", `delay-mini ${badgeCls}`, delayVal <= 5 ? "On time" : `+${delayVal}m`));

      row.appendChild(rail);
      row.appendChild(body);
      row.appendChild(times);
      wrap.appendChild(row);
    }
  }

  function renderForecast(pred) {
    if (!pred) return;
    $("model-version").textContent = pred.model_version;
    const risk = $("risk-badge");
    risk.textContent = `${pred.congestion_risk} Risk`;
    risk.className = `risk-badge ${pred.congestion_risk.toLowerCase()}`;

    $("pred-current").textContent = `${pred.current_delay_minutes}m`;
    $("pred-final").textContent = `${pred.predicted_final_delay_minutes}m`;
    const deltaSign = pred.delay_delta_minutes > 0 ? "+" : "";
    $("pred-delta").textContent = `${deltaSign}${pred.delay_delta_minutes}m`;
    $("pred-confidence").textContent = `${Math.round(pred.confidence * 100)}%`;
    $("pred-band").textContent = `${pred.uncertainty_band_minutes[0]} – ${pred.uncertainty_band_minutes[1]} min`;

    const factors = $("pred-factors");
    factors.replaceChildren();
    for (const f of pred.factors || []) {
      factors.appendChild(el("li", "", f));
    }

    renderForecastChart(pred.trajectory || []);
  }

  function renderForecastChart(points) {
    const host = $("forecast-chart");
    host.replaceChildren();
    if (!points.length) {
      host.appendChild(el("span", "muted-sm", "No upcoming stops left to project."));
      return;
    }

    const ns = "http://www.w3.org/2000/svg";
    const W = 380;
    const H = 155;
    const padL = 32;
    const padR = 14;
    const padT = 16;
    const padB = 28;
    const chartW = W - padL - padR;
    const chartH = H - padT - padB;

    const maxVal = Math.max(15, ...points.map((p) => p.upper_bound_minutes));
    const xAt = (i) => (points.length === 1 ? padL + chartW / 2 : padL + (i / (points.length - 1)) * chartW);
    const yAt = (v) => padT + chartH - (Math.min(maxVal, Math.max(0, v)) / maxVal) * chartH;

    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("width", "100%");
    svg.setAttribute("height", "155");

    // Horizontal grid lines
    for (const frac of [0, 0.5, 1]) {
      const val = Math.round(maxVal * frac);
      const y = yAt(val);
      const line = document.createElementNS(ns, "line");
      line.setAttribute("x1", padL);
      line.setAttribute("x2", W - padR);
      line.setAttribute("y1", y);
      line.setAttribute("y2", y);
      line.setAttribute("stroke", "rgba(148,163,184,0.22)");
      line.setAttribute("stroke-dasharray", frac === 0 ? "" : "3 3");
      svg.appendChild(line);

      const lbl = document.createElementNS(ns, "text");
      lbl.setAttribute("x", padL - 6);
      lbl.setAttribute("y", y + 3);
      lbl.setAttribute("text-anchor", "end");
      lbl.setAttribute("fill", "var(--muted)");
      lbl.setAttribute("font-size", "10");
      lbl.textContent = `${val}`;
      svg.appendChild(lbl);
    }

    // Confidence band polygon
    const upperCoords = points.map((p, i) => `${xAt(i)},${yAt(p.upper_bound_minutes)}`);
    const lowerCoords = [...points].reverse().map((p, idx) => {
      const i = points.length - 1 - idx;
      return `${xAt(i)},${yAt(p.lower_bound_minutes)}`;
    });
    const band = document.createElementNS(ns, "polygon");
    band.setAttribute("points", [...upperCoords, ...lowerCoords].join(" "));
    band.setAttribute("fill", "rgba(245, 158, 11, 0.16)");
    svg.appendChild(band);

    // Main forecast line
    const linePts = points.map((p, i) => `${xAt(i)},${yAt(p.predicted_delay_minutes)}`).join(" ");
    const polyline = document.createElementNS(ns, "polyline");
    polyline.setAttribute("points", linePts);
    polyline.setAttribute("fill", "none");
    polyline.setAttribute("stroke", "#f59e0b");
    polyline.setAttribute("stroke-width", "2.5");
    polyline.setAttribute("stroke-linejoin", "round");
    svg.appendChild(polyline);

    // Dots & station labels
    points.forEach((p, i) => {
      const cx = xAt(i);
      const cy = yAt(p.predicted_delay_minutes);
      const dot = document.createElementNS(ns, "circle");
      dot.setAttribute("cx", cx);
      dot.setAttribute("cy", cy);
      dot.setAttribute("r", "3.5");
      dot.setAttribute("fill", "#f59e0b");
      const title = document.createElementNS(ns, "title");
      title.textContent = `${p.station_name} (${p.station_code}): ${p.predicted_delay_minutes}m (${p.lower_bound_minutes}–${p.upper_bound_minutes}m)`;
      dot.appendChild(title);
      svg.appendChild(dot);

      const showLabel = points.length <= 6 || i === 0 || i === points.length - 1 || i % 2 === 0;
      if (showLabel) {
        const xlbl = document.createElementNS(ns, "text");
        xlbl.setAttribute("x", cx);
        xlbl.setAttribute("y", H - 8);
        xlbl.setAttribute("text-anchor", "middle");
        xlbl.setAttribute("fill", "var(--muted)");
        xlbl.setAttribute("font-size", "9.5");
        xlbl.textContent = p.station_code;
        svg.appendChild(xlbl);
      }
    });

    host.appendChild(svg);
  }

  let subscription = null;
  function scheduleAutoRefresh() {
    clearInterval(state.autoRefreshTimer);
    state.autoRefreshTimer = null;
    if (subscription) {
      const old = subscription;
      subscription = null;
      old.close();
    }
    const enabled = window.RailFlight?.following() ?? $("auto-refresh").checked;
    if (state.finished || !enabled || !state.currentTrain || document.hidden) return;
    const train = state.currentTrain, date = state.currentDate;
    // Older proxies may block socket upgrades. Retain the existing two-minute fallback.
    const poll = () => {
      state.autoRefreshTimer = setInterval(() => {
        if (!document.hidden && train === state.currentTrain && date === state.currentDate) {
          fetchTrainStatus(train, date, true);
        }
      }, 120000);
    };
    if (!date || !window.WebSocket) return poll();
    const url = new URL("/api/trains/" + encodeURIComponent(train) + "/follow", location.href);
    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
    url.searchParams.set("day", date);
    try {
      const socket = new WebSocket(url);
      subscription = socket;
      socket.onmessage = event => {
        if (socket !== subscription || state.statusBusy || state.asking || document.hidden) return;
        const data = JSON.parse(event.data);
        if (data.train_number !== train || data.journey_date !== date) {
          socket.close();
          return;
        }
        renderDashboard(data);
        if (state.finished) scheduleAutoRefresh();
      };
      socket.onclose = () => {
        if (socket !== subscription) return;
        subscription = null;
        if (!state.finished && !document.hidden) poll();
      };
    } catch {
      poll();
    }
  }
  document.addEventListener("visibilitychange", scheduleAutoRefresh);

  function setActiveSearchTab(mode) {
    document.querySelectorAll(".mode-switch [role=tab]").forEach(tab => {
      tab.tabIndex = tab.id === "tab-" + mode ? 0 : -1;
    });
    $("tab-track").classList.toggle("active", mode === "track");
    $("tab-between").classList.toggle("active", mode === "between");
    $("tab-ask").classList.toggle("active", mode === "ask");
    $("tab-track").setAttribute("aria-selected", String(mode === "track"));
    $("tab-between").setAttribute("aria-selected", String(mode === "between"));
    $("tab-ask").setAttribute("aria-selected", String(mode === "ask"));

    $("search-form").classList.toggle("hidden", mode !== "track");
    $("between-form").classList.toggle("hidden", mode !== "between");
    $("ask-form").classList.toggle("hidden", mode !== "ask");

    if (mode === "ask") $("ask-input").focus();
    if (mode === "between") $("from-input").focus();
  }

  function formatDuration(mins) {
    if (!mins || mins <= 0) return "--";
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return m > 0 ? `${h}h ${m}m` : `${h}h`;
  }

  async function handleStationAutocomplete(inputId, listId) {
    const query = $(inputId).value.trim();
    const list = $(listId);
    try {
      const res = await fetch(`/api/stations/search?q=${encodeURIComponent(query)}&limit=7`);
      if (!res.ok) return;
      const data = await res.json();
      list.replaceChildren();
      if (!data.results || !data.results.length) {
        list.classList.add("hidden");
        return;
      }
      for (const st of data.results) {
        const item = el("button", "ac-item");
        item.type = "button";
        const left = el("div");
        left.appendChild(el("div", "ac-title", `${st.name} (${st.code})`));
        if (st.state) left.appendChild(el("div", "ac-sub", st.state));
        item.appendChild(left);
        item.appendChild(el("span", "plate-number", st.code));
        item.addEventListener("click", () => {
          $(inputId).value = st.code;
          list.classList.add("hidden");
        });
        list.appendChild(item);
      }
      list.classList.remove("hidden");
    } catch {
      list.classList.add("hidden");
    }
  }

  async function handleBetweenSubmit(e) {
    e.preventDefault();
    const fromVal = $("from-input").value.trim();
    const toVal = $("to-input").value.trim();
    const dateVal = $("between-date-input").value || "";
    if (fromVal.length < 2 || toVal.length < 2) {
      showError("Please enter both boarding and destination stations (e.g. NDLS and MMCT).");
      return;
    }

    hideError();
    $("from-autocomplete").classList.add("hidden");
    $("to-autocomplete").classList.add("hidden");
    $("loading-state").classList.remove("hidden");

    const params = new URLSearchParams({ from: fromVal, to: toVal });
    if (dateVal) params.set("date", dateVal);

    try {
      const res = await fetch(`/api/trains/between?${params.toString()}`);
      const payload = await res.json();
      if (!res.ok) {
        showError(payload.detail || "Unable to find trains between those stations.");
        return;
      }
      renderBetweenResults(payload);
    } catch {
      showError("Network error while searching trains between stations.");
    } finally {
      $("loading-state").classList.add("hidden");
    }
  }

  function renderBetweenResults(data) {
    const card = $("between-results-card");
    const list = $("between-list");
    card.classList.remove("hidden");
    $("between-title").textContent = `${data.from_name} (${data.from_code}) → ${data.to_name} (${data.to_code})`;
    const dateNote = data.journey_date ? ` on ${data.journey_date}` : "";
    $("between-subtitle").textContent = `${data.count} train(s) found${dateNote}${data.cached ? " · cached" : ""} · click any train to view status`;

    const badge = $("between-source-badge");
    badge.textContent = data.is_demo ? "DEMO" : (data.cached ? "LIVE • CACHED" : "LIVE FEED");
    badge.classList.toggle("live", !data.is_demo);

    list.replaceChildren();
    if (!data.trains || !data.trains.length) {
      list.appendChild(
        el(
          "div",
          "muted-sm",
          `No trains returned between ${data.from_code} and ${data.to_code}${dateNote}. Try clearing the date filter or selecting a nearby major junction (e.g. BZA, SC, NDLS, MMCT).`
        )
      );
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
      return;
    }

    const dayOrder = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const dayLetters = ["M", "T", "W", "T", "F", "S", "S"];

    for (const tr of data.trains) {
      const row = el("div", "between-row between-row-clickable");
      row.setAttribute("role", "button");
      row.setAttribute("tabindex", "0");
      row.title = `Click to view status for ${tr.train_number} ${tr.train_name}`;

      const openTrain = () => {
        $("train-input").value = tr.train_number;
        fetchTrainStatus(tr.train_number, data.journey_date || null, false, "dashboard");
      };
      row.addEventListener("click", openTrain);
      row.addEventListener("keydown", (ev) => {
        if (ev.target !== row) return;
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          openTrain();
        }
      });

      // Left: badges, name, running days
      const info = el("div");
      const badges = el("div", "badge-strip");
      badges.appendChild(el("span", "plate-number", tr.train_number));
      badges.appendChild(el("span", "plate-type", tr.train_type));
      info.appendChild(badges);
      info.appendChild(el("div", "between-train-title", tr.train_name));

      const runsSet = new Set((tr.runs_on || []).map((d) => d.slice(0, 3).toLowerCase()));
      const daysWrap = el("div", "between-days");
      dayOrder.forEach((d, idx) => {
        const active = runsSet.size === 0 || runsSet.has(d.toLowerCase());
        const pill = el("span", `day-pill${active ? " on" : ""}`, dayLetters[idx]);
        pill.title = active ? `Runs on ${d}` : `Does not run on ${d}`;
        daysWrap.appendChild(pill);
      });
      info.appendChild(daysWrap);

      // Center: departure -> duration -> arrival
      const timing = el("div", "between-timing");
      const depBox = el("div", "bt-end");
      depBox.appendChild(el("div", "bt-time", tr.departure_time));
      depBox.appendChild(el("div", "bt-code", `${tr.from_code}${tr.from_day > 1 ? ` (D${tr.from_day})` : ""}`));

      const mid = el("div", "bt-mid");
      mid.appendChild(el("div", "", formatDuration(tr.duration_minutes)));
      mid.appendChild(el("div", "bt-line"));
      mid.appendChild(el("div", "", `${tr.distance_km} km · ${tr.halts_between} halts`));

      const arrBox = el("div", "bt-end");
      arrBox.appendChild(el("div", "bt-time", tr.arrival_time));
      arrBox.appendChild(el("div", "bt-code", `${tr.to_code}${tr.to_day > 1 ? ` (D${tr.to_day})` : ""}`));

      timing.appendChild(depBox);
      timing.appendChild(mid);
      timing.appendChild(arrBox);

      const actions = el("div", "between-actions");
      const mapBtn = el("button", "mini-btn-3d map-action", "3D satellite");
      mapBtn.type = "button";
      mapBtn.setAttribute("aria-label", "Track " + tr.train_number + " on 3D satellite map");
      mapBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        $("train-input").value = tr.train_number;
        fetchTrainStatus(tr.train_number, data.journey_date || null, false, "map");
      });
      const tkBtn = el("button", "mini-btn-3d ticket-cta-btn between-tk-btn", "Tickets");
      tkBtn.type = "button";
      tkBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (window.RailPulseTickets) {
          window.RailPulseTickets.open({
            train: tr.train_number,
            trainName: tr.train_name,
            from: tr.from_code,
            to: tr.to_code,
            date: data.journey_date || null,
          });
        }
      });

      row.appendChild(info);
      row.appendChild(timing);
      mapBtn.prepend(railIcon("satellite"));
      tkBtn.prepend(railIcon("ticket"));
      actions.append(mapBtn, tkBtn);
      row.appendChild(actions);
      list.appendChild(row);
    }
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function initEvents() {
    const modes = ["track", "between", "ask"];
    modes.forEach((mode, index) => {
      const tab = $("tab-" + mode);
      tab.addEventListener("click", () => setActiveSearchTab(mode));
      tab.addEventListener("keydown", event => {
        const keys = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: modes.length - 1 };
        if (!Object.hasOwn(keys, event.key)) return;
        event.preventDefault();
        const next = modes[(keys[event.key] + modes.length) % modes.length];
        setActiveSearchTab(next);
        $("tab-" + next).focus();
      });
    });

    $("between-form").addEventListener("submit", handleBetweenSubmit);
    $("swap-stations-btn").addEventListener("click", () => {
      const tmp = $("from-input").value;
      $("from-input").value = $("to-input").value;
      $("to-input").value = tmp;
    });

    let fromTimer = null;
    let toTimer = null;
    $("from-input").addEventListener("input", () => {
      clearTimeout(fromTimer);
      fromTimer = setTimeout(() => handleStationAutocomplete("from-input", "from-autocomplete"), 260);
    });
    $("from-input").addEventListener("focus", () => handleStationAutocomplete("from-input", "from-autocomplete"));
    $("to-input").addEventListener("input", () => {
      clearTimeout(toTimer);
      toTimer = setTimeout(() => handleStationAutocomplete("to-input", "to-autocomplete"), 260);
    });
    $("to-input").addEventListener("focus", () => handleStationAutocomplete("to-input", "to-autocomplete"));

    $("search-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const raw = $("train-input").value.trim();
      if (/^\d{5}$/.test(raw)) {
        fetchTrainStatus(raw, $("date-input").value || null, false);
        return;
      }
      // If user typed a name like "Vande Bharat", resolve top search match automatically
      try {
        const res = await fetch(`/api/trains/search?q=${encodeURIComponent(raw)}&limit=1`);
        const data = await res.json();
        if (data.results && data.results.length > 0) {
          const num = data.results[0].train_number;
          $("train-input").value = num;
          fetchTrainStatus(num, $("date-input").value || null, false);
        } else {
          showError(`No matching train found for "${raw}". Try a 5-digit train number.`);
        }
      } catch {
        showError("Unable to search trains right now.");
      }
    });

    $("ask-form").addEventListener("submit", handleAskSubmit);

    const followupForm = $("ai-followup-form");
    if (followupForm) {
      followupForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const input = $("ai-followup-input");
        const text = input.value.trim();
        if (text.length < 2) return;
        input.value = "";
        await submitAskQuestion(text);
      });
    }

    const clearBtn = $("ai-clear-btn");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        state.chatHistory = [];
        $("ai-thread").replaceChildren();
        $("ai-suggestions").replaceChildren();
        $("ai-suggestions").classList.add("hidden");
        $("ai-actions").replaceChildren();
        $("ai-actions").classList.add("hidden");
        $("ai-followups").replaceChildren();
        $("ai-answer-card").classList.add("hidden");
      });
    }

    $("train-input").addEventListener("input", (e) => {
      clearTimeout(state.searchDebounce);
      const val = e.target.value;
      state.searchDebounce = setTimeout(() => handleAutocomplete(val), 300);
    });

    document.addEventListener("click", (e) => {
      if (!e.target.closest(".input-well")) {
        $("autocomplete-list").classList.add("hidden");
        $("from-autocomplete").classList.add("hidden");
        $("to-autocomplete").classList.add("hidden");
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && !["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) {
        e.preventDefault();
        $("train-input").focus();
      }
    });

    window.RailFlight?.onChange(scheduleAutoRefresh);
    $("map-flight").addEventListener("click", showTrainMap);
    $("track-map-btn").addEventListener("click", showTrainMap);
    for (const id of ["map-refresh", "refresh-btn"]) {
      $(id).addEventListener("click", () => {
        if (state.currentTrain) fetchTrainStatus(state.currentTrain, state.currentDate, true);
      });
    }

    const ticketsBtn = $("tickets-btn");
    if (ticketsBtn) {
      ticketsBtn.addEventListener("click", () => {
        if (state.currentTrain && window.RailPulseTickets) {
          window.RailPulseTickets.open({
            train: state.currentTrain,
            trainName: state.currentTrainName,
            from: state.currentFrom,
            to: state.currentTo,
            date: state.currentDate,
          });
        }
      });
    }

    $("share-btn").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(window.location.href);
        const lbl = $("share-btn-label");
        if (lbl) {
          lbl.textContent = "Copied";
          setTimeout(() => { lbl.textContent = "Share"; }, 1800);
        }
      } catch {
        showNotice(`Share this URL: ${window.location.href}`);
      }
    });

    for (const id of ["map-follow", "auto-refresh"]) {
      $(id).addEventListener("change", (event) => {
        const checked = event.target.checked;
        $("auto-refresh").checked = $("map-follow").checked = checked;
        if (checked && id === "map-follow") window.RailPulseMap?.focusTrain();
        scheduleAutoRefresh();
      });
    }

    $("jump-current-btn").addEventListener("click", () => {
      const anchor = $("current-stop-anchor");
      if (anchor) anchor.scrollIntoView({ behavior: "smooth", block: "center" });
    });

    const mapFocusBtn = $("map-focus-btn");
    if (mapFocusBtn) {
      mapFocusBtn.addEventListener("click", () => {
        if (window.RailPulseMap) window.RailPulseMap.focusTrain();
      });
    }
    const mapFitBtn = $("map-fit-btn");
    if (mapFitBtn) {
      mapFitBtn.addEventListener("click", () => {
        if (window.RailPulseMap) window.RailPulseMap.fitRoute();
      });
    }

    const miniTop = $("mini-bar-top");
    if (miniTop) {
      miniTop.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
    }

    window.addEventListener("scroll", () => {
      const bar = $("mini-bar");
      const ticket = $("ticket-card");
      if (!bar || !ticket || $("dashboard").classList.contains("hidden")) {
        if (bar) bar.classList.add("hidden");
        return;
      }
      const mapRect = $("map-card").getBoundingClientRect();
      const viewingMap = mapRect.top < window.innerHeight && mapRect.bottom > 0;
      bar.classList.toggle("hidden", viewingMap || ticket.getBoundingClientRect().bottom >= 70);
    }, { passive: true });
  }

  function bootstrap() {
    initTheme();
    initEvents();
    initCardTilt();
    updateISTClock();
    setInterval(updateISTClock, 1000);
    loadHealth();
    loadPopularTrains();

    const params = new URLSearchParams(window.location.search);
    const urlTrain = params.get("train");
    const urlDate = params.get("date");
    if (urlDate) $("date-input").value = urlDate;

    // Default the Between-Stations date picker to today in IST
    try {
      const todayIST = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
      $("between-date-input").value = urlDate || todayIST;
    } catch {
      // Fallback leaves date optional
    }

    // Strictly on-demand: only auto-fetch on page load when a shareable ?train= param is in the URL.
    if (urlTrain && /^\d{5}$/.test(urlTrain)) {
      $("train-input").value = urlTrain;
      fetchTrainStatus(urlTrain, urlDate || null, false, params.get("view") === "3d" ? "map" : "");
    }
  }

  document.addEventListener("DOMContentLoaded", bootstrap);
})();
