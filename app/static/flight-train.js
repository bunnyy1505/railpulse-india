/* Articulated miniature in world space. One projection for track, shadows and bodywork. */
(() => {
  function paint(ctx, camera, path, head, size, count) {
    const { screen, scale } = camera;
    const unit = size / scale;
    const cars = [];
    for (let i = 0; i < count; i++) {
      const s = head - (i * 73 + 36) * unit;
      const a = path.at(s - 32 * unit), b = path.at(s + 32 * unit);
      const angle = Math.atan2(b.y - a.y, b.x - a.x);
      const dx = Math.cos(angle) * unit, dy = Math.sin(angle) * unit;
      const pos = (x, y, z = 0) => screen({
        x: (a.x + b.x) / 2 + dx * x - dy * y,
        y: (a.y + b.y) / 2 + dy * x + dx * y,
      }, z * unit);
      cars.push({ pos, i, depth: pos(0, 0).y });
    }
    cars.sort((a, b) => a.depth - b.depth);

    function polygon(vertices, fill, outline = fill, weight = .42) {
      ctx.beginPath();
      for (const v of vertices) ctx.lineTo(v.x, v.y);
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
      if (weight) {
        ctx.strokeStyle = outline;
        ctx.lineWidth = weight * size;
        ctx.stroke();
      }
    }
    function line(a, b, color, width) {
      ctx.beginPath();
      ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y);
      ctx.strokeStyle = color; ctx.lineWidth = width * size; ctx.stroke();
    }
    function glow(p, r, color) {
      const g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, r * size);
      g.addColorStop(0, color); g.addColorStop(1, "transparent");
      ctx.fillStyle = g;
      ctx.fillRect(p.x - r * size, p.y - r * size, r * size * 2, r * size * 2);
    }
    ctx.save();
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    // Contact and cast shadows sit below every coach, including at bends.
    ctx.shadowColor = "#031022cf"; ctx.shadowBlur = 7 * size;
    for (const {pos: p} of cars) {
      polygon([p(-35,-7),p(34,-7),p(36,12),p(-33,12)], "#031229a0");
    }
    ctx.shadowBlur = 0;
    for (const {pos: p, i} of cars) {
      const cab = i === 0;
      const nose = cab ? 26 : 34;
      const side = p(0, 1).y > p(0, -1).y ? 1 : -1;
      const end = p(1, 0).y > p(-1, 0).y ? 1 : -1;
      const face = (a,b,c,d,color) => polygon([a,b,c,d],color);
      const roof = (x1,x2,y1,y2,z,color) => face(p(x1,y1,z),p(x2,y1,z),p(x2,y2,z),p(x1,y2,z),color);
      const wall = (x1,x2,z1,z2,color) => face(p(x1,8*side,z1),p(x2,8*side,z1),p(x2,8*side,z2),p(x1,8*side,z2),color);
      roof(-37,35,-5,5,2,"#08111a");
      for (const j of [-22,20]) wall(j-7,j+7,0,4,"#101823");
      const x = end === 1 ? nose : -34;
      face(p(x,-8,2),p(x,8,2),p(x,8,14),p(x,-8,14),"#324861");
      wall(-34,nose,2,14,"#abbbc9");
      wall(-34,nose,3,5,"#075c9a");
      wall(-34,nose,6,7,"#ff8939");
      wall(-33,nose,8,13,"#08263c");
      for (let j=-29; j<nose-3; j+=5.4) {
        wall(j,j+3.8,8.6,12.2,"#346286");
        wall(j,j+3.8,11.5,12.2,"#9ac9de");
      }
      for (const j of [-32, nose-6]) wall(j,j+4,3,14,"#0885c0");
      // Chamfered roof with reflective blue shoulders and recessed ventilation units.
      for (const sign of [-1,1]) {
        face(p(-34,sign*8,14),p(nose,sign*8,14),p(nose,sign*6,16),p(-34,sign*6,16),sign>0?"#057fc4":"#75deff");
      }
      roof(-34,nose,-6,6,16,"#e0e8eb");
      roof(-34,nose,-6,-5,16,"#fff");
      roof(-34,nose,4.7,6,16,"#94a9b6");
      for (const j of [-23, cab ? 10 : 22]) {
        roof(j-7,j+7,-4.5,4.5,16.3,"#738898");
        roof(j-6,j+6,-4,4,17.5,"#b6c6cf");
        for (let k=-4; k<=4; k+=2) line(p(j+k,-3,17.7),p(j+k,3,17.7),"#536b7b",.85);
      }
      if (i === 1 || i === 4) {
        roof(-8,8,-4,4,16.3,"#3e5162");
        line(p(-6,0,17),p(5,0,22),"#e4572d",1.8);
        line(p(5,0,22),p(-3,0,28),"#172434",1.5);
        line(p(-3,-6,28),p(-3,6,28),"#1e2b32",1.6);
      }
      if (i === count-1) {
        for (const sign of [-1,1]) glow(p(-35,sign*5,10),6,"#ff4c32");
      }
      if (!cab) continue;

      // Tapered nose, wraparound windshield and twin lamps.
      const ring = (x,w,z) => [p(x,-w,3),p(x,-w,z-2),p(x,-w*.74,z),p(x,w*.74,z),p(x,w,z-2),p(x,w,3)];
      const rings = [ring(26,8,16),ring(31,7,13),ring(35,5.6,9),ring(36,4,8)];
      for (let j=0;j<3;j++) {
        const a = rings[j], b = rings[j+1];
        const colors = j===0 ? ["#1260a4","#236683","#092e44","#20577a","#03478a"] :
          ["#1387c5","#b1e1f9","#ffffff","#c7d3db","#0073ae"];
        for (const k of [side>0?4:0,1,3,2]) face(a[k],a[k+1],b[k+1],b[k],colors[k]);
      }
      if (end>0) polygon(rings.at(-1),"#1575ad");
      line(p(26,0,16),p(31,0,13),"#cdeaff",.72);
      const source=p(36,0,7), target=p(118,0,0);
      const beam=ctx.createLinearGradient(source.x,source.y,target.x,target.y);
      beam.addColorStop(0,"#fff5a9db");beam.addColorStop(1,"#ffd25d00");
      ctx.globalCompositeOperation="lighter";
      polygon([p(36,-3,7),p(118,-25),p(118,25),p(36,3,7)],beam,null,0);
      for (const sign of [-1,1]) {
        glow(p(35,sign*3.7,8),10,"#ffe494");
        line(p(35,sign*2,8),p(35,sign*4.5,8),"white",2);
      }
      ctx.globalCompositeOperation="source-over";
    }
    ctx.restore();
    return cars.find(car => car.i === 0).pos(0,0,16);
  }
  window.RailMiniature = { paint };
})();
