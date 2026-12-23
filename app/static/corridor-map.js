/*
 * RailPulse India — Interactive Live Corridor Map (Leaflet + Google-Maps-style tiles)
 * Features:
 *   - Real zoomable/pannable map tiles (CartoDB Voyager for Day / Dark Matter for Night)
 *   - Auto-switches tile theme live via MutationObserver on data-theme
 *   - Animated glowing route polyline (completed teal + flowing dashed upcoming corridor)
 *   - Directional rotating live train marker with radar pulse oriented toward next halt
 *   - Clickable station popups with IST ETA, platform, halt, and delay badge
 *   - Smooth "Center Train" and "Fit Route" controls
 */
(() => {
  const LIGHT_TILES = "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png";
  const DARK_TILES = "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png";
  const TILE_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>';

  let map = null;
  let tileLayer = null;
  let routeGroup = null;
  let trainMarker = null;
  let lastTrainLatLng = null;
  let lastBounds = null;
  let currentTheme = "";
  let themeObserver = null;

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
      currentTheme = theme;

      routeGroup = window.L.layerGroup().addTo(map);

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

  function interpolateTrainPosition(pts, data) {
    const totalDist = Math.max(1, data.total_distance_km || pts[pts.length - 1].distance_km || 1);
    const coveredDist = Math.min(
      totalDist,
      Math.max(0, data.distance_covered_km || (totalDist * (data.progress_pct || 0)) / 100)
    );

    const completed = [[pts[0].latitude, pts[0].longitude]];
    const upcoming = [];
    let trainPos = [pts[0].latitude, pts[0].longitude];
    let bearing = computeBearing(pts[0].latitude, pts[0].longitude, pts[1].latitude, pts[1].longitude);
    let splitDone = false;

    for (let i = 1; i < pts.length; i++) {
      const prev = pts[i - 1];
      const cur = pts[i];
      const prevD = prev.distance_km || 0;
      const curD = cur.distance_km || prevD;

      if (!splitDone) {
        if (coveredDist >= curD) {
          completed.push([cur.latitude, cur.longitude]);
          trainPos = [cur.latitude, cur.longitude];
          bearing = computeBearing(prev.latitude, prev.longitude, cur.latitude, cur.longitude);
        } else if (coveredDist > prevD && curD > prevD) {
          const frac = (coveredDist - prevD) / (curD - prevD);
          const lat = prev.latitude + (cur.latitude - prev.latitude) * frac;
          const lng = prev.longitude + (cur.longitude - prev.longitude) * frac;
          trainPos = [lat, lng];
          bearing = computeBearing(prev.latitude, prev.longitude, cur.latitude, cur.longitude);
          completed.push(trainPos);
          upcoming.push(trainPos, [cur.latitude, cur.longitude]);
          splitDone = true;
        } else {
          upcoming.push(trainPos, [cur.latitude, cur.longitude]);
          splitDone = true;
        }
      } else {
        upcoming.push([cur.latitude, cur.longitude]);
      }
    }

    if (upcoming.length === 0) {
      upcoming.push(trainPos);
    }

    return { completed, upcoming, trainPos, bearing };
  }

  function render(data) {
    const card = document.getElementById("map-card");
    const host = document.getElementById("corridor-map");
    if (!card || !host) return false;

    const pts = (data.stops || []).filter(
      (s) => typeof s.latitude === "number" && typeof s.longitude === "number"
    );
    if (pts.length < 2) {
      card.classList.add("hidden");
      return true;
    }

    if (!ensureMap(host)) return false;

    card.classList.remove("hidden");
    const pill = document.getElementById("map-route-pill");
    if (pill) pill.textContent = `${pts.length} halts mapped`;

    routeGroup.clearLayers();

    const { completed, upcoming, trainPos, bearing } = interpolateTrainPosition(pts, data);
    const allCoords = pts.map((p) => [p.latitude, p.longitude]);

    // Ambient soft outer track halo
    window.L.polyline(allCoords, {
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

    // Live animated directional train marker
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
        <div class="rp-popup-head">${escapeHtml(data.train_number)} · Live Train</div>
        <div class="rp-popup-meta">${escapeHtml(data.train_name)}</div>
        <div class="rp-popup-time">Speed <strong>${escapeHtml(speedTxt)}</strong> · ${escapeHtml(data.progress_pct)}% complete</div>
        <div class="rp-popup-meta">${escapeHtml(data.status_message)}</div>
        <span class="rp-popup-delay" style="color:${data.current_delay_minutes <= 5 ? "#059669" : "#ea580c"};">${delayTxt}</span>
      </div>
    `;

    trainMarker = window.L.marker(trainPos, { icon: trainIcon, zIndexOffset: 1000 })
      .bindPopup(trainPopup)
      .addTo(routeGroup);

    lastTrainLatLng = trainPos;
    lastBounds = window.L.latLngBounds(allCoords);

    setTimeout(() => {
      if (map) {
        map.invalidateSize();
        map.fitBounds(lastBounds, { padding: [36, 36], maxZoom: 10 });
      }
    }, 80);

    return true;
  }

  function focusTrain() {
    if (map && lastTrainLatLng) {
      map.flyTo(lastTrainLatLng, 8, { duration: 0.9 });
      if (trainMarker) trainMarker.openPopup();
    }
  }

  function fitRoute() {
    if (map && lastBounds) {
      map.fitBounds(lastBounds, { padding: [36, 36], maxZoom: 10, animate: true });
    }
  }

  window.RailPulseMap = { render, focusTrain, fitRoute };
})();
