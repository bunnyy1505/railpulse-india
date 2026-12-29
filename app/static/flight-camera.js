/* The ground plane and the rolling stock share a perspective camera.
   Only request tiles intersecting the current view. No background prefetch. */
(() => {
  function camera(width, height, center, zoom, pitch, yaw, cx, cy) {
    const scale = 2 ** (zoom - 14);
    const c = Math.cos(yaw), s = Math.sin(yaw);
    const cp = Math.cos(pitch), sp = Math.sin(pitch);
    const d = Math.max(900, height * 1.9);
    function screen(point, height = 0) {
      const x = (point.x - center.x) * scale, y = (point.y - center.y) * scale;
      const depth = x*s + y*c, z = height * scale;
      // Keep geometry behind the camera out of the visible half-space.
      const f = d / Math.max(d * .04, d - depth*sp - z*cp);
      return { x: cx + (x*c - y*s)*f, y: cy + (depth*cp - z*sp)*f };
    }
    function ground(px, py) {
      const v = py-cy;
      const y = v / (cp + v*sp/d);
      const x = (px-cx)*(1-y*sp/d);
      return {x:center.x+(x*c+y*s)/scale, y:center.y+(y*c-x*s)/scale};
    }
    return { width, height, cx, cy, center, zoom, scale, pitch, yaw, d, screen, ground };
  }

  function tiles(plane, onState) {
    const cache = new Map();
    let last = null;
    function reset() {
      plane.replaceChildren();
      cache.clear();
      last = null;

    }
    function draw(cam) {
      const {width:w,height:h,center,zoom,cx,cy,d,pitch,yaw,scale,ground,screen} = cam;
      const z = Math.min(14, Math.floor(zoom), Math.floor(zoom + Math.log2(1200 / Math.max(w,h))));
      const step = 256 * 2 ** (14-z);
      const ax = Math.floor(center.x / step), ay = Math.floor(center.y / step);
      const dx = ax*step-center.x, dy = ay*step-center.y;
      plane.style.transform = 'translate('+cx+'px,'+cy+'px) perspective('+d+'px) rotateX('+pitch+'rad) rotateZ('+yaw+'rad) scale('+scale+') translate('+dx+'px,'+dy+'px)';
      const signature = [z,ax,ay,w,h,cx,cy,zoom,pitch,yaw].join("/");
      if (last?.signature === signature && Math.hypot(last.x-center.x,last.y-center.y)*scale < 22) return;
      last = { signature, ...center };
      const bounds = [ground(0,0),ground(w,0),ground(0,h),ground(w,h)];
      const range = field => {
        const vals = bounds.map(p=>p[field]/step);
        return [Math.floor(Math.min(...vals)),Math.floor(Math.max(...vals))];
      };
      const [x0,x1] = range("x"), [y0,y1] = range("y");
      const used = new Set(), wanted = [];
      for (let x=x0; x<=x1; x++) for (let y=y0; y<=y1; y++) {
        const corners = [[0,0],[0,1],[1,1],[1,0]].map(([i,j])=>screen({x:(x+i)*step,y:(y+j)*step}));
        if (corners.every(p=>p.x<0) || corners.every(p=>p.x>w) ||
            corners.every(p=>p.y<0) || corners.every(p=>p.y>h)) continue;
        const key = z+"/"+y+"/"+x;
        used.add(key);
        wanted.push({key,x,y});
      }
      for (const [key,img] of cache) {
        if (!used.has(key)) { img.remove(); cache.delete(key); }
      }
      wanted.sort((a,b)=>Math.hypot(a.x-ax,a.y-ay)-Math.hypot(b.x-ax,b.y-ay));
      for (const {key,x,y} of wanted) {
        let img = cache.get(key);
        if (!img) {
          img = document.createElement("img");
          img.alt = "";
          img.draggable = false;
          img.decoding = "async";
          const tile = img;
          img.onload = () => {
            if (cache.get(key) !== tile) return;
            tile.classList.add("ready");
            onState("ready");
          };
          img.onerror = () => {
            if (cache.get(key) !== tile) return;
            tile.classList.add("failed");
            if (![...cache.values()].some(t=>t.classList.contains("ready"))) onState("error");
          };
          img.src = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/GoogleMapsCompatible/" + key + ".jpg";
          plane.appendChild(img);
          cache.set(key,img);
        }
        img.style.cssText = 'left:'+((x-ax)*step)+'px;top:'+((y-ay)*step)+'px;width:'+(step+.6)+'px;height:'+(step+.6)+'px';
      }
    }
    return { draw, reset };
  }

  function rails(ctx, cam, path, head, size) {
    const { points, at, metersPerPixel } = path;
    if (points.length < 2) return;
    // Clip in route space before projection. A remote endpoint can otherwise
    // fold through the perspective horizon and draw a line across the train.
    const extent = (Math.max(cam.width,cam.height) * 2.6) / cam.scale;
    const start = Math.max(points[0].s, head - extent);
    const finish = Math.min(points.at(-1).s, head + extent);
    const split = Math.max(start, Math.min(finish, head));
    const track = new Path2D(), passed = new Path2D();
    for (const s of [start, ...points.filter(p=>p.s>start && p.s<finish).map(p=>p.s), finish]) {
      const {x,y} = cam.screen(at(s));
      track.lineTo(x,y);
      if (s <= split) passed.lineTo(x,y);
    }
    const p = cam.screen(at(split));
    passed.lineTo(p.x,p.y);
    ctx.save();
    ctx.lineCap = "round";ctx.lineJoin = "round";
    const stroke = (line,color,width) => {
      ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke(line);
    };
    ctx.shadowColor="#00c9ff";ctx.shadowBlur=15;
    stroke(track,"#021625b8",size*10);
    ctx.shadowBlur=0;
    stroke(track,"#8ceaff",size*5);
    stroke(track,"#0292ec",size*2.8);
    stroke(passed,"#12293b",size*7);
    stroke(passed,"#3be8d2",size*3.2);
    // Direction marks in world space make motion readable even over uniform terrain.
    const gap = 125 / cam.scale;
    for(let s=Math.ceil(start/gap)*gap;s<finish;s+=gap){
      if(s<points[0].s || s>points.at(-1).s) continue;
      const a=cam.screen(at(s)), b=cam.screen(at(s+1/metersPerPixel));
      ctx.save();ctx.translate(a.x,a.y);ctx.rotate(Math.atan2(b.y-a.y,b.x-a.x));
      ctx.beginPath();ctx.moveTo(-5,-4);ctx.lineTo(1,0);ctx.lineTo(-5,4);
      ctx.strokeStyle="#ffffffdc";ctx.lineWidth=2;ctx.stroke();ctx.restore();
    }
    ctx.restore();
  }
  window.RailCamera = { camera, tiles, rails };
})();
