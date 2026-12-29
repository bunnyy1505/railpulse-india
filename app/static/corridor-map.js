/* Interactive route and latest position for the selected train and service date. */
(() => {
  const LIGHT_TILES = "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png";
  const DARK_TILES = "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png";
  const TILE_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>';

  let map = null;
  let tileLayer = null;
  let routeGroup = null;
  let lastTrainLatLng = null;
  let lastBounds = null;
  let currentTheme = "";
  let themeObserver = null;
  let journey = "";
  const byId = id => document.getElementById(id);
  const coords = point => [point.latitude, point.longitude];
  const googleMaps = query => "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(query);
  const animate = () => !window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function escapeHtml(text) {
    return String(text ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function computeBearing(lat1, lng1, lat2, lng2) {
    const toRad = (d) => (d * Math.PI) / 180;
    const toDeg = (r) => (r * 180) / Math.PI;
    const dLng = toRad(lng2 - lng1);
    const y = Math.sin(dLng) * Math.cos(toRad(lat2));
    const x = Math.cos(toRad(lat1)) * Math.sin(toRad(lat2)) - Math.sin(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.cos(dLng);
    return (toDeg(Math.atan2(y, x)) + 360) % 360;
  }

  function ensureMap(host) {
    if (typeof window.L === "undefined") return false;
    const theme = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";

    if (!map) {
      host.replaceChildren();
      map = window.L.map(host, {
        zoomControl: true,
        scrollWheelZoom: false, // Prevents accidental page-scroll hijack; users click +/- or Ctrl+scroll
        attributionControl: true,
      }).setView([22.5, 79.0], 5);

      tileLayer = window.L.tileLayer(theme === "dark" ? DARK_TILES : LIGHT_TILES, {
        attribution: TILE_ATTR,
        subdomains: "abcd",
        maxZoom: 18,
      }).addTo(map);
      tileLayer.on("tileerror", () => {
        if (!host.classList.contains("hidden")) {
          byId("map-message").textContent = "Some base map tiles are unavailable. The route overlay still works.";
        }
      });
      tileLayer.on("tileload", () => { byId("map-message").textContent = ""; });
      currentTheme = theme;

      routeGroup = window.L.layerGroup().addTo(map);
      map.on("resize", () => {
        if (lastTrainLatLng && !map.getBounds().contains(lastTrainLatLng)) fitRoute(false);
      });

      if (!themeObserver) {
        themeObserver = new MutationObserver(() => {
          const next = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
          if (next !== currentTheme && tileLayer) {
            currentTheme = next;
            tileLayer.setUrl(next === "dark" ? DARK_TILES : LIGHT_TILES);
          }
        });
        themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
      }
    } else if (theme !== currentTheme && tileLayer) {
      currentTheme = theme;
      tileLayer.setUrl(theme === "dark" ? DARK_TILES : LIGHT_TILES);
    }

    return true;
  }

  function describe(data, pts, pin) {
    const station = data.current_station_name || data.current_station_code;
    const cancelled = data.run_state === "CANCELLED";
    const labels = {
      provider: "Provider location",
      station: "Last station",
      estimate: pin?.distance_km == null ? "Provider estimate" : "Estimated from route progress",
      origin: "Not started · Origin",
      destination: "Arrived · Destination",
    };
    let label = labels[pin?.kind] || (cancelled ? "Cancelled" : "Position unavailable");
    if (data.is_demo) label = "Simulated · " + label;
    const next = data.next_station_code && data.run_state === "IN_TRANSIT"
      ? " · Next " + data.next_station_code + (data.next_station_eta ? " at " + data.next_station_eta : "")
      : "";
    byId("map-heading").textContent = "Train map · " + data.train_number;
    byId("map-subtitle").textContent = data.train_name + " · " + data.journey_date;
    const context = station && !cancelled ? " · " + (pin?.kind === "estimate" ? "Last stop " : "") + station : "";
    byId("map-source").textContent = label + context + next;
    byId("map-route-pill").textContent = pts.length + " / " + data.stops.length + " stops";
    const cache = data.cached ? (data.cache_expires_in_seconds > 0 ? "Cached" : "Last saved status") : "Updated";
    byId("map-time").textContent = cache + " · " + data.last_updated_ist;
    byId("map-warning").textContent = data.data_source === "demo" ? "" : data.warning || "";
    const link = byId("map-google");
    const place = (!cancelled && station) || data.source_name || data.source_code;
    link.classList.toggle("hidden", !pin && !place);
    if (pin) {
      link.href = googleMaps(coords(pin).join(","));
      link.textContent = "Google Maps ↗";
      link.title = "Open a snapshot of this pin in Google Maps";
    } else if (place) {
      link.href = googleMaps(place + " railway station, India");
      link.textContent = (!cancelled && station ? "Station" : "Origin") + " on Google Maps ↗";
      link.title = "Search for " + place + " railway station";
    } else {
      link.removeAttribute("href");
    }
    return label;
  }

  function render(data) {
    const host = byId("corridor-map");
    const pts = data.stops.filter(s => Number.isFinite(s.latitude) && Number.isFinite(s.longitude));
    const path = data.map_path?.length ? data.map_path : pts;
    const pin = data.run_state === "CANCELLED" ? null : data.map_position;
    const trainPos = pin ? coords(pin) : null;
    const label = describe(data, pts, pin);
    const key = data.train_number + "/" + data.journey_date;
    const reset = journey !== key || !lastBounds;
    journey = key;
    byId("map-card").classList.remove("hidden");
    const available = Boolean(path.length || pin);
    host.classList.toggle("hidden", !available);
    byId("map-focus-btn").disabled = !pin || !window.L;
    byId("map-fit-btn").disabled = !available || !window.L;
    routeGroup?.clearLayers();
    lastTrainLatLng = trainPos;
    lastBounds = null;
    if (!available) {
      byId("map-message").textContent = "No coordinates for this service yet. Check the station details below.";
      return true;
    }
    if (!ensureMap(host)) {
      byId("map-message").textContent = "Interactive map unavailable. Showing a route sketch.";
      return false;
    }
    if (reset) byId("map-message").textContent = "";

    const allCoords = path.map(coords);
    const distance = pin?.distance_km ?? data.distance_covered_km;
    let split = 0;
    if (data.run_state === "ARRIVED") split = path.length;
    else if (data.run_state === "IN_TRANSIT" && distance > 0) {
      path.forEach((point, i) => {
        if (point.distance_km != null && point.distance_km <= distance) split = i + 1;
      });
    }
    const completed = allCoords.slice(0, split);
    const upcoming = allCoords.slice(Math.max(0, split - 1));
    if (pin?.kind === "estimate" && pin.distance_km != null && split > 0 && split < path.length) {
      completed.push(trainPos);
      upcoming[0] = trainPos;
    }
    const next = allCoords[split] || allCoords.at(-1);
    const bearing = next && trainPos ? computeBearing(...trainPos, ...next) : 0;

    // Ambient soft outer track halo
    if (allCoords.length > 1) window.L.polyline(allCoords, {
      color: "#0d9488",
      weight: 11,
      opacity: 0.16,
      lineCap: "round",
      lineJoin: "round",
    }).addTo(routeGroup);

    // Animated dashed upcoming corridor
    if (upcoming.length >= 2) {
      window.L.polyline(upcoming, {
        color: currentTheme === "dark" ? "#94a3b8" : "#475569",
        weight: 4,
        opacity: 0.72,
        dashArray: "8 10",
        className: "map-route-animated",
        lineCap: "round",
        lineJoin: "round",
      }).addTo(routeGroup);
    }

    // Completed vibrant route line
    if (completed.length >= 2) {
      window.L.polyline(completed, {
        color: "#0d9488",
        weight: 5,
        opacity: 0.95,
        lineCap: "round",
        lineJoin: "round",
      }).addTo(routeGroup);
    }

    // Station markers with rich Google-Maps-style popups
    pts.forEach((st, idx) => {
      const isEnd = idx === 0 || idx === pts.length - 1;
      const isDep = st.status === "DEPARTED";
      const isAt = st.status === "AT_STATION";
      const fill = isAt ? "#ea580c" : isDep ? "#0d9488" : "#ffffff";
      const stroke = isAt ? "#fff" : isDep ? "#0f172a" : "#475569";

      const icon = window.L.divIcon({
        className: "rp-station-pin-wrap",
        html: `<div class="rp-station-pin${isEnd ? " end" : ""}" style="background:${fill};border-color:${stroke};"></div>`,
        iconSize: isEnd ? [16, 16] : [12, 12],
        iconAnchor: isEnd ? [8, 8] : [6, 6],
      });

      const expTime = st.expected_arrival || st.expected_departure || "--";
      const schTime = st.scheduled_arrival || st.scheduled_departure || "--";
      const delayMin = st.delay_minutes || 0;
      const delayLabel = delayMin <= 5 ? "On time" : `+${delayMin}m late`;
      const delayColor = delayMin <= 5 ? "#059669" : delayMin <= 25 ? "#d97706" : "#dc2626";

      const popupHtml = `
        <div class="rp-popup">
          <div class="rp-popup-head">${escapeHtml(st.station_name)} <span>${escapeHtml(st.station_code)}</span></div>
          <div class="rp-popup-meta">${escapeHtml(st.distance_km)} km · Day ${escapeHtml(st.day)}${st.platform ? ` · PF ${escapeHtml(st.platform)}` : ""}</div>
          <div class="rp-popup-time">Expected <strong>${escapeHtml(expTime)} IST</strong> (Sch ${escapeHtml(schTime)})</div>
          <span class="rp-popup-delay" style="color:${delayColor};">${delayLabel}</span>
          <div><a href="${googleMaps(coords(st).join(","))}" target="_blank" rel="noopener noreferrer">Station on Google Maps ↗</a></div>
        </div>
      `;

      const marker = window.L.marker([st.latitude, st.longitude], { icon })
        .bindPopup(popupHtml)
        .addTo(routeGroup);

      if (isEnd || pts.length <= 10) {
        marker.bindTooltip(escapeHtml(st.station_code), {
          permanent: true,
          direction: idx === 0 ? "top" : "bottom",
          offset: idx === 0 ? [0, -8] : [0, 8],
          className: `rp-map-label${isEnd ? " end" : ""}`,
        });
      }
    });

    if (pin) addTrain(data, trainPos, bearing, label);
    lastBounds = window.L.latLngBounds([...allCoords, ...pts.map(coords)]);
    if (pin) lastBounds.extend(trainPos);
    map.invalidateSize({ pan: false });
    if (reset) fitRoute(false);
    else if (pin && byId("map-follow").checked) map.panTo(trainPos, { animate: animate() });
    return true;
  }

  function addTrain(data, trainPos, bearing, label) {
    const trainIcon = window.L.divIcon({
      className: "rp-live-train-wrap",
      html: `
        <div class="rp-live-train">
          <span class="rp-live-pulse"></span>
          <span class="rp-live-pulse delay"></span>
          <div class="rp-live-badge" style="transform: rotate(${bearing.toFixed(0)}deg);">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
              <path d="M12 2L19 20L12 16L5 20L12 2Z" fill="#ffffff"/>
            </svg>
          </div>
        </div>
      `,
      iconSize: [44, 44],
      iconAnchor: [22, 22],
    });

    const speedTxt = data.average_speed_kmph > 0 ? `${data.average_speed_kmph} km/h` : "--";
    const delayTxt = data.current_delay_minutes <= 5 ? "On time" : `+${data.current_delay_minutes}m late`;
    const trainPopup = `
      <div class="rp-popup">
        <div class="rp-popup-head">${escapeHtml(data.train_number)} · ${escapeHtml(label)}</div>
        <div class="rp-popup-meta">${escapeHtml(data.train_name)}</div>
        <div class="rp-popup-time">Average speed <strong>${escapeHtml(speedTxt)}</strong> · ${escapeHtml(data.progress_pct)}% complete</div>
        <div class="rp-popup-meta">${escapeHtml(data.status_message)}</div>
        <span class="rp-popup-delay" style="color:${data.current_delay_minutes <= 5 ? "#059669" : "#ea580c"};">${delayTxt}</span>
      </div>
    `;

    window.L.marker(trainPos, { icon: trainIcon, zIndexOffset: 1000 })
      .bindPopup(trainPopup)
      .addTo(routeGroup);
  }

  function focusTrain() {
    if (map && lastTrainLatLng) {
      map.setView(lastTrainLatLng, Math.max(9, map.getZoom()), { animate: animate() });
    }
  }

  function fitRoute(animated = true) {
    if (map && lastBounds) {
      map.fitBounds(lastBounds, { padding: [36, 36], maxZoom: 11, animate: animated && animate() });
    }
  }

  window.RailPulseMap = { render, focusTrain, fitRoute };
})();
