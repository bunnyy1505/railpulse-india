/* Web Mercator world pixels at z14. Keep route distances separate from screen distances. */
(() => {
  const world = 256 * 2 ** 14;
  function project({ latitude, longitude, distance_km }) {
    const rad = latitude * Math.PI / 180;
    return {
      x: world * (longitude / 360 + .5),
      y: world * (.5 - Math.asinh(Math.tan(rad)) / (2 * Math.PI)),
      km: distance_km,
    };
  }

  const distance = (a, b) => Math.hypot(b.x - a.x, b.y - a.y);

  function makePath(data) {
    const pin = data.map_position;
    const origin = project(pin);
    const route = data.map_path?.length ? data.map_path : data.stops;
    const pts = route.filter(p => Number.isFinite(p.latitude) && Number.isFinite(p.longitude)).map(project);
    const km = pin.distance_km ?? data.distance_covered_km;
    // Anchor the camera to the actual fix, even when a passing point isn't a halt.
    let index = 0, best = Infinity;
    pts.forEach((p, i) => {
      const score = distance(origin, p) + (km > 0 && p.km != null ? Math.abs(p.km - km) : 0);
      if (score < best) { best = score; index = i; }
    });
    if (!pts.length || distance(origin, pts[index]) > .05) {
      if (pts.length && pts[index].km < km) index++;
      pts.splice(index, 0, origin);
    }
    const points = [];
    let total = 0, anchor = 0;
    pts.forEach((p, i) => {
      if (i) total += distance(p, pts[i - 1]);
      if (i === index) anchor = total;
      if (!points.length || total > points.at(-1).s) points.push({ ...p, s: total });
    });
    for (const p of points) p.s -= anchor;

    function at(s) {
      if (points.length < 2) return { x: origin.x + s, y: origin.y };
      let lo = 0, hi = points.length - 1;
      while (hi - lo > 1) {
        const mid = (lo + hi) >> 1;
        if (points[mid].s > s) hi = mid;
        else lo = mid;
      }
      const a = points[lo], b = points[hi];
      const t = (s - a.s) / (b.s - a.s);
      return { x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t };
    }
    function heading(s, span = 3) {
      const a = at(s - span), b = at(s + span);
      return Math.atan2(b.y - a.y, b.x - a.x);
    }
    const speed = data.reported_speed_kmph ?? (data.is_demo ? data.average_speed_kmph : null);
    const now = Date.now();
    const time = Date.parse(data.last_updated_ist.replace(" IST", "+05:30").replace(" ", "T"));
    const next = data.stops.find(p => p.station_code === data.next_station_code && p.distance_km > km);
    const stale = data.cached && !data.cache_expires_in_seconds;
    const moving = !stale && data.run_state === "IN_TRANSIT" && speed > 0 &&
      Number.isFinite(time) && time <= now + 30000 && now - time < 120000 &&
      !data.stops.some(s => s.status === "AT_STATION" && s.station_code === data.current_station_code);
    // Survey vertices describe bends, not new train fixes. Follow the curve up to the halt.
    const step = data.track_source ? points.at(-1) : points.find(p => p.s > 0);
    const metersPerPixel = 40075016.686 * Math.cos(pin.latitude * Math.PI / 180) / world;
    // No dead reckoning past the next mapped point, halt, or two-minute update window.
    const limit = Math.min(step?.s ?? 0, next ? (next.distance_km - km) * 1000 / metersPerPixel : Infinity);
    const offset = ms => moving ? Math.min(limit, Math.max(0, Math.min(120000, ms - time)) * speed / 3600 / metersPerPixel) : 0;
    return { points, at, heading, offset, speed, metersPerPixel, next, km, time, stale, moving, limit };
  }
  window.RailJourney = { makePath, project };
})();
