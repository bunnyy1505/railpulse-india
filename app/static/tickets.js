/*
 * RailPulse India — Decoupled Ticket Availability & IRCTC Booking Modal
 * Exposes window.RailPulseTickets.open({ train, trainName, from, to, date }).
 * Live-syncs booking links and copy summary whenever any field changes.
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

  function formatDDMMYYYY(isoDate) {
    const parts = String(isoDate || "").split("-");
    return parts.length === 3 ? `${parts[2]}-${parts[1]}-${parts[0]}` : isoDate;
  }

  function syncLinksFromInputs() {
    const src = ($("tk-from")?.value || modalState.from || "").trim().toUpperCase();
    const dst = ($("tk-to")?.value || modalState.to || "").trim().toUpperCase();
    const dateVal = $("tk-date")?.value || modalState.date || todayIST();
    const cls = ($("tk-class")?.value || "3A").toUpperCase();
    const quota = ($("tk-quota")?.value || "GN").toUpperCase();
    const ddmmyyyy = formatDDMMYYYY(dateVal);

    modalState.from = src;
    modalState.to = dst;
    modalState.date = dateVal;
    modalState.copySummary = `Train ${modalState.train} | ${src || "SRC"} → ${dst || "DST"} | ${ddmmyyyy} | Class ${cls} | Quota ${quota}`;

    const irctcLink = $("tk-irctc-link");
    if (irctcLink) irctcLink.href = "https://www.irctc.co.in/nget/train-search";

    const confirmLink = $("tk-confirmtkt-link");
    if (confirmLink && src.length >= 2 && dst.length >= 2) {
      const qs = new URLSearchParams({ src, dst, doj: ddmmyyyy, quota, class: cls });
      confirmLink.href = `https://www.confirmtkt.com/rbooking-d/trains/from/${encodeURIComponent(src)}/to/${encodeURIComponent(dst)}/${encodeURIComponent(ddmmyyyy)}?${qs.toString()}`;
    }

    const summaryEl = $("tk-live-summary");
    if (summaryEl) summaryEl.textContent = modalState.copySummary;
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
    if (!resultHost) return;

    resultHost.replaceChildren();
    resultHost.classList.remove("hidden");

    const booking = data.booking || {};
    if (booking.copy_summary) modalState.copySummary = booking.copy_summary;
    if (irctcLink && booking.irctc_url) irctcLink.href = booking.irctc_url;
    if (confirmLink && booking.confirmtkt_url) confirmLink.href = booking.confirmtkt_url;

    const tone = data.live_available ? "live" : "info";
    const msg = data.live_available
      ? data.message
      : "Direct seat counts aren't included on the free RailRadar tier — use the buttons below to view live seats and book immediately.";
    resultHost.appendChild(el("div", `tk-message ${tone}`, msg));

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
    summaryPill.id = "tk-live-summary";
    resultHost.appendChild(summaryPill);
  }

  async function fetchAvailability() {
    syncLinksFromInputs();
    const { train, from: fromCode, to: toCode, date: dateVal } = modalState;
    const cls = $("tk-class").value || "3A";
    const quota = $("tk-quota").value || "GN";

    if (!train || fromCode.length < 2 || toCode.length < 2) {
      const box = $("tk-result-box");
      box.replaceChildren(el("div", "tk-message warn", "Enter valid From and To station codes (e.g. NDLS and MMCT)."));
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
      box.replaceChildren(el("div", "tk-message warn", "Network error while checking seat availability. Open IRCTC below directly."));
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
    $("tk-copy-btn").classList.remove("hidden");

    syncLinksFromInputs();
    backdrop.classList.remove("hidden");
    document.body.style.overflow = "hidden";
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

    for (const id of ["tk-from", "tk-to", "tk-date", "tk-class", "tk-quota"]) {
      const node = $(id);
      if (node) {
        node.addEventListener("input", syncLinksFromInputs);
        node.addEventListener("change", syncLinksFromInputs);
      }
    }

    $("tk-check-form").addEventListener("submit", (e) => {
      e.preventDefault();
      fetchAvailability();
    });

    $("tk-copy-btn").addEventListener("click", async () => {
      syncLinksFromInputs();
      try {
        await navigator.clipboard.writeText(modalState.copySummary);
        const btn = $("tk-copy-btn");
        btn.textContent = "Copied!";
        setTimeout(() => { btn.textContent = "Copy Trip Details"; }, 1600);
      } catch {
        // Fallback silently
      }
    });
  }

  window.RailPulseTickets = { open, close: closeModal };
  document.addEventListener("DOMContentLoaded", init);
})();
