/* A full-screen follow camera for the selected train. The dashboard owns all polling. */
(() => {
  const $ = name => document.getElementById("flight-" + name);
  const dialog = document.getElementById("flight");
  const viewport = $("viewport"), canvas = $("canvas"), ctx = canvas.getContext("2d");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const rad = Math.PI/180;
  const clamp = (x,min,max) => Math.max(min,Math.min(max,x));
  let status, path, zoom, pitch, rotation, angle, motion, follow, changed;
  let frame = 0, previous = 0, clock, loading, notice = "", tileStatus = "";
  let width, height, cy, cx, size, count, previewStart = 0, previewLength = 0;
  const tileLayer = window.RailCamera.tiles($("plane"), state => {
    clearTimeout(loading);
    tileStatus = state === "error" ? "Imagery unavailable · Try Street map" : "";
    message();
  });
  function message() {
    $("notice").textContent = notice || tileStatus;
  }

  function update(data) {
    const switched = status && (data.train_number !== status.train_number || data.journey_date !== status.journey_date);
    status = data;
    const valid = !!data.map_position && data.run_state !== "CANCELLED";
    // All entry points fall back to the station map without a fix.
    document.getElementById("map-flight").hidden = !valid;
    document.getElementById("track-map-btn").lastChild.textContent = valid ? " 3D satellite" : " Track on map";
    if (!dialog.open) return;
    if (!valid || switched) { dialog.close(); return; }

    path = window.RailJourney.makePath(data);
    previewStart = 0;
    notice = data.data_source !== "demo" && data.warning ? data.warning : "";
    message();
    const arrived = data.run_state === "ARRIVED", waiting = data.run_state === "NOT_STARTED";
    if (arrived) follow = false;
    $("title").textContent = data.train_number + " · " + data.train_name;
    $("from-label").textContent = waiting || arrived ? "Origin" : "Last report";
    $("from").textContent = (waiting || arrived ? data.source_name : data.current_station_name || data.current_station_code) || "En route";
    $("to-label").textContent = arrived ? "Arrived" : data.next_station_code ? "Next halt" : "Destination";
    $("to").textContent = (arrived ? data.destination_name : data.next_station_name || data.next_station_code || data.destination_name) || "—";
    for(const id of ["from","to"]) $(id).title = $(id).textContent;
    const gap = path.next ? path.next.distance_km - path.km : null;
    $("gap").textContent = gap > 0 ? Number(gap.toFixed(1)) + " km" : "";
    $("delay").textContent = data.current_delay_minutes > 0 ? "+" + data.current_delay_minutes + "m late" : "On time";
    $("delay").classList.toggle("late",data.current_delay_minutes > 5);
    $("eta").textContent = arrived ? "Arrived" : waiting ? "Not started" : data.next_station_eta ? "ETA " + data.next_station_eta + " IST" : "";
    $("percent").textContent = Math.round(data.progress_pct) + "%";
    dialog.querySelector(".flight-progress div").style.width = clamp(data.progress_pct,0,100) + "%";
    $("google").href = document.getElementById("map-google").href;
    $("auto").disabled = arrived;
    $("motion").disabled = path.points.length < 2;
    const speed = arrived || waiting ? 0 : path.speed;
    const unit = document.createElement("small");
    unit.textContent = speed == null ? " avg km/h" : " km/h";
    const value = speed ?? (data.average_speed_kmph || null);
    $("speed").replaceChildren(value == null ? data.train_number : String(Math.round(value)));
    if (value != null) $("speed").append(unit);
    angle = path.heading(0);
    refreshInfo();
    draw();
  }

  function refreshInfo() {
    if (!dialog.open || !path) return;
    const now = Date.now(), age = Math.round((now-path.time)/1000);
    const stale = path.stale || age > 180;
    const prefix = status.is_demo ? "Demo · " : "";
    const labels = { origin:"At origin", destination:"Arrived", provider:"Provider pin", estimate:"Estimated pin", station:"Station pin" };
    const projected = motion && path.offset(now)>0;
    const source = previewStart ? "Illustrative pass" : projected ? (canMove() ? "Estimated motion" : "Estimated pin") : labels[status.map_position.kind];
    $("source").textContent = prefix + (stale ? "Last saved · " : "") + source;
    $("updated").textContent = age>=0 && age<60 ? age+"s ago" : (status.last_updated_ist.split(" ")[1] || "").slice(0,5)+" IST";
    $("updated").title = status.last_updated_ist;
    $("auto").setAttribute("aria-pressed",String(follow));
    $("motion").textContent = previewStart ? "End preview" : motion && projected ? "Show pin" : canMove() ? "Animate" : "Preview";
    $("motion").setAttribute("aria-pressed",String(Boolean(previewStart || projected)));
    $("motion").title = canMove() ? "Estimate motion between reports" : "Illustrative train pass at this position";
  }
  const canMove = () => path.moving && Date.now() - path.time < 120000 && path.offset(Date.now()) < path.limit;

  function open() {
    if (!status?.map_position || status.run_state === "CANCELLED" || !ctx) return false;
    if (dialog.open) return true;
    rotation = 0; pitch = 47; zoom = 14.6;
    motion = !reduced.matches;
    follow = status.run_state !== "ARRIVED";
    dialog.showModal();
    tileStatus = "";
    loading = setTimeout(()=>{tileStatus="Loading imagery…";message();},1200);
    resize();
    update(status);
    clock = setInterval(refreshInfo,1000);
    changed();
    return true;
  }

  function resize() {
    if (!dialog.open) return;
    width = viewport.clientWidth; height = viewport.clientHeight;
    const ratio = Math.min(devicePixelRatio || 1, 2);
    canvas.width = width * ratio; canvas.height = height * ratio;
    canvas.style.width = width+"px"; canvas.style.height = height+"px";
    ctx.setTransform(ratio,0,0,ratio,0,0);
    const floor = dialog.querySelector(".flight-bottom").getBoundingClientRect().top;
    cy = (floor + 66)/2; cx = width*.48;
    count = width<560 ? 5 : 6;
    size = Math.min(width<560 ? 1.15 : 1.6, width/(count*73*.96), Math.max(.45,(floor-70)/(count*73*.85)));
    if (path) draw();
  }

  function draw() {
    if (!dialog.open || !path || document.hidden) return;
    cancelAnimationFrame(frame);
    const now = Date.now();
    const progress = previewStart ? (performance.now()-previewStart)/8400 : 0;
    if (progress>=1) { previewStart=0; refreshInfo(); }
    const s = motion && !previewStart ? path.offset(now) : 0;
    const scale = 2**(zoom-14), unit = size/scale;
    const centerS = s - (count*73*.46)*unit;
    const head = previewStart ? (progress-1)*previewLength : s;
    const yaw = (width<560 ? 56 : 36)*rad - angle + rotation;
    const cam = window.RailCamera.camera(width,height,path.at(centerS),zoom,pitch*rad,yaw,cx,cy);
    tileLayer.draw(cam);
    ctx.clearRect(0,0,width,height);
    window.RailCamera.rails(ctx,cam,path,head,size);
    const driver = window.RailMiniature.paint(ctx,cam,path,head,size,count);
    const badge = $("speed");
    const x = clamp(driver.x - 35, 10, width - 118);
    const y = clamp(driver.y - 80, 78, Math.max(85,2*cy-132));
    badge.style.transform = 'translate('+x+'px,'+y+'px)';
    badge.hidden = !!previewStart;
    const label = $("tag"), anchor = cam.screen(path.at(0));
    const visible = status.map_position.kind === "station" && status.current_station_name && !previewStart && anchor.x>15 && anchor.x<width-15 && anchor.y<2*cy-110 && anchor.y>90;
    label.hidden = !visible;
    if (visible) {
      if (label.textContent !== status.current_station_name) label.textContent = status.current_station_name;
      label.style.transform = 'translate('+clamp(anchor.x+12,10,width-160)+'px,'+(anchor.y+16)+'px)';
    }
    $("compass").firstElementChild.style.transform = "rotate("+yaw+"rad)";
    $("compass").lastElementChild.style.transform = "translate("+(Math.sin(yaw)*19)+"px,"+(-Math.cos(yaw)*19)+"px)";
    if ($("level").textContent !== zoom.toFixed(1)) $("level").textContent = zoom.toFixed(1);
    const toggle = pitch ? "2D" : "3D";
    if ($("pitch").textContent !== toggle) $("pitch").textContent = toggle;
    $("in").disabled = zoom>=16;
    $("out").disabled = zoom<=11;
    if (previewStart || (motion && canMove())) frame = requestAnimationFrame(tick);
  }
  function tick(now) {
    if (now-previous >= 1000/(previewStart ? 30 : 15)) { previous=now;draw(); }
    else frame = requestAnimationFrame(tick);
  }

  function setZoom(z) {
    zoom = clamp(z,11,16);
    draw();
  }
  $("in").onclick = () => setZoom(zoom+.5);
  $("out").onclick = () => setZoom(zoom-.5);
  $("pitch").onclick = () => { pitch = pitch ? 0 : 47; draw(); };
  $("rotate").onclick = () => { rotation += 45*rad; draw(); };
  $("compass").onclick = () => { rotation = 0; pitch = 47; zoom = 14.6; draw(); };
  $("motion").onclick = () => {
    if (previewStart) previewStart = 0;
    else if (canMove() || (motion && path.offset(Date.now())>0)) motion = !motion;
    else {
      previewStart = performance.now();
      previewLength = Math.min(380*size, width*.62)/(2**(zoom-14));
    }
    refreshInfo(); draw();
  };
  $("auto").onclick = () => { follow=!follow;refreshInfo();changed(); };
  $("refresh").onclick = () => document.getElementById("map-refresh").click();
  $("close").onclick = () => dialog.close();
  $("street").onclick = () => {
    dialog.close();
    document.getElementById("map-card").scrollIntoView({ block:"start" });
    window.RailPulseMap?.focusTrain();
  };
  dialog.addEventListener("close", () => {
    clearTimeout(loading);clearInterval(clock);cancelAnimationFrame(frame);
    tileLayer.reset();path=null;previewStart=0;changed();
  });
  // A drag orbits the train. Keep the heading locked to the route on refresh.
  let drag;
  viewport.onpointerdown = event => {
    if (!event.isPrimary) return;
    drag = { x:event.clientX,y:event.clientY,rotation,pitch };
    viewport.setPointerCapture(event.pointerId);
  };
  viewport.onpointermove = event => {
    if (!event.isPrimary || !drag) return;
    rotation = drag.rotation + (event.clientX-drag.x)*.007;
    pitch = clamp(drag.pitch-(event.clientY-drag.y)*.17,0,55);
    draw();
  };
  viewport.onlostpointercapture = () => { drag=null; };
  viewport.onwheel = event => {
    event.preventDefault();
    setZoom(zoom-clamp(event.deltaY*.003,-.5,.5));
  };
  dialog.onkeydown = event => {
    const handlers = { "+":"in","=":"in","-":"out",Home:"compass",ArrowRight:"rotate" };
    if (handlers[event.key]) { event.preventDefault(); $(handlers[event.key]).click(); }
  };
  new ResizeObserver(resize).observe(viewport);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) cancelAnimationFrame(frame);
    else if (dialog.open) { refreshInfo(); draw(); }
  });
  new MutationObserver(() => {
    if (!dialog.open) return;
    notice = status.data_source === "demo" && document.getElementById("map-warning").textContent === status.warning
      ? "" : document.getElementById("map-warning").textContent;
    message();
  }).observe(document.getElementById("map-warning"),{childList:true});
  window.RailFlight = {
    update, open, onChange(fn) { changed = fn; },
    following: () => dialog.open ? follow : null,
  };
})();
