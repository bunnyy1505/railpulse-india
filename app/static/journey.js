// Passenger tools. Only explicitly saved train numbers and service dates persist.
(() => {
  const by = id => document.getElementById("jt-" + id);
  const savedKey = "railpulse.saved.v1";
  const tripLink = (number, day) => "/?" + new URLSearchParams({ train: number, date: day });
  const stamp = value => value.slice(0, 16).replace("T", " ");
  const node = (name, text) => Object.assign(document.createElement(name), { textContent: text });
  const show = (element, text) => { element.textContent = text; element.hidden = false; };
  const notify = text => show(by("notice"), text);
  let trip, key, saved = [], alerts = false, playing, records = [], requestId = 0, replayId = 0;
  try {
    const list = JSON.parse(localStorage.getItem(savedKey) || "[]");
    if (Array.isArray(list)) saved = list.filter(k => typeof k === "string" && /^\d{5}\/\d{4}-\d{2}-\d{2}$/.test(k)).slice(0, 12);
  } catch { /* Private browsing may disable storage. */ }

  function renderSaved() {
    const nav = document.getElementById("saved-journeys");
    nav.hidden = !saved.length;
    nav.replaceChildren(node("strong", "Saved trips"));
    for (const entry of saved) {
      const [number, day] = entry.split("/");
      const link = node("a", number + " · " + day);
      link.href = tripLink(number, day);
      nav.append(link);
    }
    by("save").setAttribute("aria-pressed", String(saved.includes(key)));
    by("save").textContent = saved.includes(key) ? "★ Saved" : "☆ Save trip";
  }
  renderSaved();
  by("save").onclick = () => {
    const next = saved.includes(key) ? saved.filter(k => k !== key) : [key, ...saved].slice(0, 12);
    try {
      localStorage.setItem(savedKey, JSON.stringify(next));
      saved = next;
      renderSaved();
    } catch { notify("This browser is blocking saved trips."); }
  };

  function setAlerts(enabled) {
    alerts = enabled;
    by("alert").setAttribute("aria-pressed", String(alerts));
    by("alert").textContent = alerts ? "Alerts on" : "Trip alerts";
  }
  by("alert").onclick = () => {
    setAlerts(!alerts);
    if (alerts) {
      const follow = document.getElementById("auto-refresh");
      if (!follow.checked && !follow.disabled) follow.click();
      notify("In-page alerts are on for this trip. Keep this tab visible for automatic updates.");
    } else notify("Alerts off. Use the follow control to stop updates.");
  };

  for (const id of ["map-follow", "auto-refresh"]) {
    const control = document.getElementById(id);
    control.addEventListener("change", () => {
      if (!control.checked && alerts) {
        setAlerts(false);
        notify("Automatic updates and trip alerts are off.");
      }
    });
  }

  function updateAlerts(data) {
    if (!alerts) return;
    const changes = [];
    if (trip.run_state !== data.run_state) changes.push(data.run_state.replaceAll("_", " "));
    if (trip.next_station_code !== data.next_station_code && data.next_station_code)
      changes.push("Next stop " + (data.next_station_name || data.next_station_code));
    const next = data.stops.find(s => s.station_code === data.next_station_code);
    if (next && data.run_state === "IN_TRANSIT" && next.distance_km > data.distance_covered_km &&
        next.distance_km - data.distance_covered_km <= 10 && next.distance_km - trip.distance_covered_km > 10)
      changes.push("Approaching " + next.station_name + " · within 10 km");
    if (Math.abs(trip.current_delay_minutes - data.current_delay_minutes) >= 5)
      changes.push("Delay now " + data.current_delay_minutes + " min");
    if (changes.length) notify((data.is_demo ? "Demo · " : "") + changes.join(" · "));
  }

  const result = by("result");
  const station = by("station");
  const form = by("form");
  function invalidate() {
    requestId++;
    result.hidden = true;
    by("go").disabled = !station.value;
  }
  form.oninput = invalidate;
  station.onchange = () => {
    const stop = trip.stops.find(s => s.station_code === station.value);
    if (!stop) return;
    const day = new Date(trip.journey_date + "T00:00:00Z");
    day.setUTCDate(day.getUTCDate() + stop.day - 1);
    // Leave the actual departure blank until the passenger supplies it.
    by("depart").value = "";
    by("depart").min = day.toISOString().slice(0, 10) + "T00:00";
    invalidate();
  };
  form.onsubmit = async event => {
    event.preventDefault();
    const version = ++requestId;
    const params = new URLSearchParams({ day: trip.journey_date, station: station.value,
      departure: by("depart").value, walk: by("walk").value });
    const onward = by("to").value.trim().toUpperCase();
    if (onward) params.set("onward", onward);
    by("go").disabled = true;
    result.dataset.risk = "";
    show(result, "Checking the transfer…");
    try {
      const response = await fetch("/api/trains/" + trip.train_number + "/connection?" + params);
      const data = await response.json();
      if (version !== requestId) return;
      if (!response.ok) {
        result.dataset.risk = "error";
        show(result, typeof data.detail === "string" ? data.detail : "Check the journey details.");
        return;
      }
      const titles = { unlikely: "Unlikely to connect", tight: "Tight connection", buffer: "Time to transfer" };
      const margin = data.margin_minutes;
      result.dataset.risk = data.risk;
      result.replaceChildren(node("strong", titles[data.risk] + " · " + Math.abs(margin) +
        (margin < 0 ? " min short" : " min spare")));
      result.append(node("div", data.station + " · Estimated arrival " + stamp(data.arrival) +
        " IST · " + data.transfer_minutes + " min to change trains"));
      result.append(node("small", (data.simulated ? "Simulated trip · " : "") +
        "Arrival range " + stamp(data.earliest) + " – " + stamp(data.latest) +
        (data.model.includes("synthetic") ? " · Model trained on simulated data" :
          data.model.includes("heuristic") ? " · Rule-based estimate" : " · Historical model")));
      for (const option of data.alternatives) {
        const a = node("a", option.number + " · " + stamp(option.departure) + " ↗");
        a.href = tripLink(option.number, option.service_date);
        result.append(a);
      }
      if (onward) result.append(node("small", data.alternative_note || (data.alternatives.length
        ? "Later scheduled departures · Confirm running status and seats."
        : "No later matching service found in the next 24 hours.")));
    } catch {
      if (version === requestId) show(result, "Connection check unavailable. Please retry.");
    } finally {
      if (version === requestId) by("go").disabled = false;
    }
  };

  function pause() {
    clearInterval(playing);
    playing = null;
    by("play").textContent = "Play updates";
  }
  function frame() {
    const row = records[Number(by("slider").value)];
    if (!row) return;
    by("frame").textContent = [stamp(row.captured_at_ist) + " IST", row.current_station_code,
      Math.round(row.progress_pct) + "% complete", row.delay_minutes + " min delay", row.data_source].filter(Boolean).join(" · ");
  }
  by("slider").oninput = () => { pause(); frame(); };
  by("play").onclick = () => {
    if (playing) return pause();
    const slider = by("slider");
    if (slider.value === slider.max) slider.value = "0";
    frame();
    by("play").textContent = "Pause";
    playing = setInterval(() => {
      slider.stepUp();
      frame();
      if (slider.value === slider.max) pause();
    }, 1100);
  };
  async function replay(day, button) {
    pause();
    const id = ++replayId;
    by("replay").hidden = true;
    for (const bar of by("bars").children) bar.setAttribute("aria-pressed", String(bar === button));
    try {
      const response = await fetch("/api/trains/" + trip.train_number + "/history?day=" + day);
      if (!response.ok) throw Error();
      const data = await response.json();
      if (id !== replayId) return;
      records = data.observations;
      if (!records.length) throw Error();
      by("date").textContent = day + " · " + records.length + " recorded update" + (records.length === 1 ? "" : "s");
      by("slider").max = String(records.length - 1);
      by("slider").value = "0";
      by("play").hidden = by("slider").hidden = records.length === 1;
      by("replay").hidden = false;
      frame();
    } catch {
      if (id === replayId) by("summary").textContent = "No observations available for this date.";
    }
  }
  async function history() {
    const id = ++replayId;
    const summary = by("summary");
    by("bars").replaceChildren();
    by("replay").hidden = true;
    summary.textContent = "Loading recorded arrivals…";
    try {
      const response = await fetch("/api/trains/" + trip.train_number + "/history");
      if (!response.ok) throw Error();
      const data = await response.json();
      if (id !== replayId) return;
      if (!data.enabled) return summary.textContent = "Journey recording is disabled.";
      if (!data.trips.length)
        return summary.textContent = "No recorded arrivals for " + trip.train_number + " yet. Simulated journeys are excluded.";
      summary.textContent = data.trips.length + " recorded arrivals · " + data.on_time_pct +
        "% within 5 min · Average delay " + data.mean_delay + " min. Select a date to replay.";
      const peak = Math.max(1, ...data.trips.map(t => t.delay_minutes));
      for (const item of data.trips) {
        const bar = node("button", item.delay_minutes + "m");
        bar.type = "button";
        bar.title = item.journey_date;
        const mark = document.createElement("i");
        mark.style.height = Math.max(5, 72 * item.delay_minutes / peak) + "px";
        mark.style.background = item.delay_minutes <= 5 ? "var(--teal)" : "var(--accent)";
        bar.append(mark, node("small", item.journey_date.slice(5)));
        bar.onclick = () => replay(item.journey_date, bar);
        by("bars").append(bar);
      }
      replay(data.trips[0].journey_date, by("bars").firstChild);
    } catch {
      if (id === replayId) summary.textContent = "Arrival history unavailable. Select this tab to retry.";
    }
  }
  function select(showHistory) {
    pause();
    replayId++;
    by("tab-history").setAttribute("aria-pressed", String(showHistory));
    by("tab-check").setAttribute("aria-pressed", String(!showHistory));
    by("history").hidden = !showHistory;
    by("check").hidden = showHistory;
    if (showHistory) history();
  }
  by("tab-history").onclick = () => select(true);
  by("tab-check").onclick = () => select(false);
  window.RailTools = { update(data) {
    const next = data.train_number + "/" + data.journey_date;
    const switched = key !== next;
    if (switched) {
      key = next;
      select(false);
      form.reset();
      setAlerts(false);
      by("notice").hidden = true;
      renderSaved();
    } else updateAlerts(data);
    const finished = ["CANCELLED", "ARRIVED"].includes(data.run_state);
    if (finished) setAlerts(false);
    by("alert").disabled = finished;
    const previous = switched ? "" : station.value;
    const hadEstimate = !switched && !result.hidden;
    const changed = switched || trip.last_updated_ist !== data.last_updated_ist || trip.run_state !== data.run_state;
    trip = data;
    if (!changed) return;
    const options = finished ? [] : trip.stops.filter(s => s.scheduled_arrival && s.status !== "DEPARTED");
    station.replaceChildren(...options.map(s => new Option(s.station_code + " · " + s.station_name, s.station_code)));
    if (previous && options.some(s => s.station_code === previous)) station.value = previous;
    else station.onchange();
    form.hidden = !options.length;
    by("check").querySelector(".jt-help").textContent = options.length
      ? "Enter your next train’s scheduled departure at the transfer station. All times are in IST."
      : "No upcoming arrivals to check on this trip.";
    invalidate();
    if (hadEstimate && previous && previous === station.value && by("depart").value)
      form.requestSubmit();
  }};
})();
