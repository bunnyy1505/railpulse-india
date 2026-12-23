/*
 * RailPulse India — Decoupled Ticket Availability & IRCTC Booking Modal
 * Exposes window.RailPulseTickets.open({ train, trainName, from, to, date }).
 * Completely independent from live tracking, caching, and voice modules.
 */
(() => {
  const modalState = {
    train: "",
    trainName: "",
    from: "",
    to: "",
    date: "",
    copySummary: "",
  };

  function $(id) {
    return document.getElementById(id);
  }

  function todayIST() {
    try {
      return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
    } catch {
      return new Date().toISOString().slice(0, 10);
    }
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function statusTone(statusText) {
    const s = String(statusText || "").toUpperCase();
    if (s.includes("AVAIL") || s.includes("CURR")) return "ok";
    if (s.includes("RAC")) return "late";
    if (s.includes("WL") || s.includes("WAIT") || s.includes("REGRET")) return "bad";
    return "late";
  }

  function closeModal() {
    const backdrop = $("ticket-modal-backdrop");
    if (backdrop) backdrop.classList.add("hidden");
    document.body.style.overflow = "";
  }

  function renderResult(data) {
    const resultHost = $("tk-result-box");
    const irctcLink = $("tk-irctc-link");
    const confirmLink = $("tk-confirmtkt-link");
    const copyBtn = $("tk-copy-btn");
    if (!resultHost) return;

    resultHost.replaceChildren();
    resultHost.classList.remove("hidden");

    const booking = data.booking || {};
    modalState.copySummary = booking.copy_summary || `${modalState.train} | ${modalState.from} → ${modalState.to} | ${modalState.date}`;

    if (irctcLink && booking.irctc_url) irctcLink.href = booking.irctc_url;
    if (confirmLink && booking.confirmtkt_url) confirmLink.href = booking.confirmtkt_url;
    if (copyBtn) copyBtn.classList.remove("hidden");

    const msgBox = el("div", `tk-message ${data.live_available ? "live" : "info"}`, data.message);
    resultHost.appendChild(msgBox);

    if (data.live_available && Array.isArray(data.days) && data.days.length > 0) {
      const grid = el("div", "tk-days-grid");
      for (const d of data.days) {
        const tile = el("div", "tk-day-tile");
        tile.appendChild(el("div", "tk-day-date", d.date || "--"));
        tile.appendChild(el("span", `delay-mini ${statusTone(d.status)}`, d.status));
        if (d.fare_inr) tile.appendChild(el("div", "tk-day-fare", `₹${d.fare_inr}`));
        if (d.confirm_probability) tile.appendChild(el("div", "muted-sm", `${d.confirm_probability} chance`));
        grid.appendChild(tile);
      }
      resultHost.appendChild(grid);
    }

    const summaryPill = el("div", "tk-summary-pill", modalState.copySummary);
    resultHost.appendChild(summaryPill);
  }

  async function fetchAvailability() {
    const train = modalState.train;
    const fromCode = ($("tk-from").value || modalState.from).trim().toUpperCase();
    const toCode = ($("tk-to").value || modalState.to).trim().toUpperCase();
    const dateVal = $("tk-date").value || todayIST();
    const cls = $("tk-class").value || "3A";
    const quota = $("tk-quota").value || "GN";

    if (!train || fromCode.length < 2 || toCode.length < 2) {
      const box = $("tk-result-box");
      box.replaceChildren(el("div", "tk-message warn", "Enter valid boarding and destination station codes (e.g. NDLS and MMCT)."));
      box.classList.remove("hidden");
      return;
    }

    const btn = $("tk-check-btn");
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Checking…";

    try {
      const params = new URLSearchParams({
        train,
        from: fromCode,
        to: toCode,
        date: dateVal,
        class: cls,
        quota,
      });
      const res = await fetch(`/api/tickets/availability?${params.toString()}`);
      const payload = await res.json();
      if (!res.ok) {
        const box = $("tk-result-box");
        box.replaceChildren(el("div", "tk-message warn", payload.detail || "Unable to check availability."));
        box.classList.remove("hidden");
        return;
      }
      renderResult(payload);
    } catch {
      const box = $("tk-result-box");
      box.replaceChildren(el("div", "tk-message warn", "Network error while checking ticket availability."));
      box.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      btn.textContent = origText;
    }
  }

  function open(ctx) {
    const backdrop = $("ticket-modal-backdrop");
    if (!backdrop) return;

    modalState.train = String(ctx.train || "").trim();
    modalState.trainName = String(ctx.trainName || `Train ${modalState.train}`).trim();
    modalState.from = String(ctx.from || "").trim().toUpperCase();
    modalState.to = String(ctx.to || "").trim().toUpperCase();
    modalState.date = ctx.date || todayIST();

    $("tk-title").textContent = `${modalState.train} · Tickets & Availability`;
    $("tk-subtitle").textContent = modalState.trainName;
    $("tk-from").value = modalState.from;
    $("tk-to").value = modalState.to;
    $("tk-date").value = modalState.date;
    $("tk-result-box").classList.add("hidden");
    $("tk-result-box").replaceChildren();

    // Update instant redirect URLs even before checking availability
    $("tk-irctc-link").href = "https://www.irctc.co.in/nget/train-search";
    const dParts = modalState.date.split("-");
    const ddmmyyyy = dParts.length === 3 ? `${dParts[2]}-${dParts[1]}-${dParts[0]}` : modalState.date;
    const qs = new URLSearchParams({ src: modalState.from, dst: modalState.to, doj: ddmmyyyy, quota: $("tk-quota").value, class: $("tk-class").value });
    $("tk-confirmtkt-link").href = `https://www.confirmtkt.com/rbooking-d/trains/from/${modalState.from}/to/${modalState.to}/${ddmmyyyy}?${qs.toString()}`;

    backdrop.classList.remove("hidden");
    document.body.style.overflow = "hidden";
    // Trigger availability check automatically on open
    fetchAvailability();
  }

  function init() {
    const backdrop = $("ticket-modal-backdrop");
    if (!backdrop) return;

    $("tk-close-btn").addEventListener("click", closeModal);
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) closeModal();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !backdrop.classList.contains("hidden")) closeModal();
    });

    $("tk-check-form").addEventListener("submit", (e) => {
      e.preventDefault();
      fetchAvailability();
    });

    $("tk-copy-btn").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(modalState.copySummary);
        const btn = $("tk-copy-btn");
        btn.textContent = "Copied!";
        setTimeout(() => { btn.textContent = "Copy Trip Details"; }, 1600);
      } catch {
        // Ignore clipboard errors
      }
    });
  }

  window.RailPulseTickets = { open, close: closeModal };
  document.addEventListener("DOMContentLoaded", init);
})();
