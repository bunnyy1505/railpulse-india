/* RailPulse mountain express. Procedural mesh in metres, nose facing -X, Y up.
   All scenery shares one buffer. Repaint on camera/theme changes, never on a timer. */
(() => {
  "use strict";
  const stage = document.getElementById("hero-stage");
  const canvas = stage?.querySelector("canvas");
  if (!canvas) return;
  const gl = canvas.getContext("webgl", { antialias: true, alpha: true, powerPreference: "low-power" });
  if (!gl || !stage.showModal || !window.ResizeObserver) return; // The static render underneath is also the no-script fallback.

  const vertex = `
    attribute vec3 point, paint;
    attribute float glow;
    uniform vec2 bearing, tilt, offset;
    uniform float distanceToCab, aspect, focal, night;
    varying vec3 color;
    void main(){
      vec2 plan = vec2(dot(point.xz, bearing), dot(point.xz, vec2(bearing.y,-bearing.x)));
      float height = point.y - 2.14;
      float depth = distanceToCab + plan.y * tilt.x - height * tilt.y;
      vec2 view = vec2(plan.x / aspect, height * tilt.x + plan.y * tilt.y);
      gl_Position = vec4(view * (2.0 * focal) + offset * depth, 1.002 * depth - 0.6, depth);
      vec3 moonlight = paint * vec3(.36,.47,.68) + vec3(.006,.023,.066);
      vec3 lit = mix(moonlight, vec3(1.,.815,.47), max(0.,glow));
      if(glow < 0.) lit = vec3(.83,.975,1.);
      vec3 haze = mix(vec3(.91,.96,.98),vec3(.20,.26,.45),night);
      float fog = 1.0 - exp(-max(0.,depth - 17.) * .009);
      color = mix(mix(paint,lit,night),haze,fog);
    }`;
  const fragment = `
    precision mediump float;
    varying vec3 color;
    void main(){gl_FragColor = vec4(color,1.);}`;

  const { sin, cos, PI } = Math;
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

  function buildScene() {
    const vertices = [];
    let seed = 147;
    const rand = () => (seed = seed * 16807 % 2147483647) / 2147483647;
    const rgb = (hex, light = 1, glow = 0) => [
      ((hex >> 16) & 255) * light / 255, ((hex >> 8) & 255) * light / 255, (hex & 255) * light / 255, glow
    ];
    function tri(a,b,c,tone) {
      vertices.push(...a,...tone, ...b,...tone, ...c,...tone);
    }
    function quad(a,b,c,d,tone) {
      tri(a,b,c,tone);
      tri(a,c,d,tone);
    }
    // Box shading is baked for a high left-hand sun.
    function box(x,y,z,w,h,d,col,glow = 0) {
      const l=x-w/2, r=x+w/2, u=y+h/2, v=y-h/2, f=z+d/2, b=z-d/2;
      const a=[l,u,f], e=[r,u,f], i=[r,u,b], o=[l,u,b];
      const A=[l,v,f], E=[r,v,f], I=[r,v,b], O=[l,v,b];
      quad(a,e,i,o,rgb(col,1.12,glow));
      quad(a,e,E,A,rgb(col,.91,glow));
      quad(a,o,O,A,rgb(col,1,glow));
      quad(e,i,I,E,rgb(col,.73,glow));
      quad(o,i,I,O,rgb(col,.78,glow));
      quad(A,E,I,O,rgb(col,.55,glow));
    }
    function rod(a,b,r,col) {
      const [x,y,z] = a, [X,Y,Z] = b;
      const norm = v => { const s = r / Math.hypot(...v); return v.map(n => n*s); };
      const [dx,dy,dz] = [X-x,Y-y,Z-z];
      const [p,q,t] = norm(dx || dy ? [dy,-dx,0] : [1,0,0]);
      const [m,n,k] = norm([dy*t-dz*q,dz*p-dx*t,dx*q-dy*p]);
      function ring([xx,yy,zz],j) {
        const u=cos(j*PI/3), v=sin(j*PI/3);
        return [xx+p*u+m*v, yy+q*u+n*v, zz+t*u+k*v];
      }
      for(let j=0;j<6;j++) quad(ring(a,j),ring(a,j+1),ring(b,j+1),ring(b,j),rgb(col,.86+.14*cos(j)));
    }

    // Horizontal sections of the cab. Each row gives height, nose setback,
    // half-width, wrap depth, paint above this section, and centre dip.
    const white=0xf7fbff, blue=0x1554ab, glass=0x122742, steel=0x52627b;
    const profile = [
      [.45,.32,1.23,1.28,0x162842], [.57,.16,1.36,1.37,0x163874],
      [.82,.04,1.44,1.51,0x194c9d], [1.03,-.04,1.5,1.64,blue,.12],
      [1.32,-.09,1.55,1.8,0xff7625,.27], [1.42,-.1,1.56,1.82,white,.28],
      [1.77,-.12,1.59,1.94,white,.20], [2.05,-.09,1.6,2.02,0xe5f4ff,.15],
      [2.25,-.02,1.61,2.06,blue,.16], [2.41,.06,1.61,2.08,0x0e2340,.18],
      [2.56,.15,1.61,2.09,0x142f50,.19], [2.94,.39,1.61,2.08,0x1f4060,.21],
      [3.49,.85,1.6,1.95,0x315777,.12], [3.7,1.08,1.59,1.84,0x0e203c,.06],
      [3.85,1.28,1.57,1.78,blue], [3.95,1.48,1.53,1.69,white],
      [4.05,1.7,1.45,1.61,white], [4.14,2.0,1.29,1.43,0xd5e2ec],
      [4.18,2.37,1.02,1.32,0xdce6ee]
    ];
    const nose = ([y,x,w,curve,,dip=0],a) =>
      [x+curve*(1-cos(a)), y-dip*cos(a)**2, w*sin(a)];
    for (let j=0;j<profile.length-1;j++) {
      const row=profile[j], next=profile[j+1], col=row[4];
      for(let k=-24;k<24;k++){
        const a=k*PI/48, b=(k+1)*PI/48;
        const shine = .97-.13*sin(a)+.055*cos(3*a);
        const tone = rgb(col,shine);
        if(j>=10 && j<13 && (k===-1 || k===0)) tone.splice(0,4,...rgb(glass));
        quad(nose(row,a),nose(row,b),nose(next,b),nose(next,a),tone);
      }
      for (const s of [-1,1]) {
        const a=nose(row,s*PI/2), b=nose(next,s*PI/2);
        const end = j>=9 && j<=13 ? 4.15 : 21;
        quad(a,b,[end,b[1],b[2]],[end,a[1],a[2]],rgb(col,.89));
        if(end<21) quad([end,a[1],a[2]],[end,b[1],b[2]],[21,b[1],b[2]],[21,a[1],a[2]],rgb(white,.91));
      }
    }
    const roof=profile.at(-1);
    for(let k=-24;k<24;k++) tri([4.1,4.18,0],nose(roof,k*PI/48),nose(roof,(k+1)*PI/48),rgb(white));
    box(12.35,4.155,0,17.3,.05,2.04,0xcedeeb);

    // Fitted panels follow the rounded shell instead of floating in front of it.
    function surface(y,z,offset=.015) {
      function sample(row) {
        const a=Math.asin(clamp(z/row[2],-.999,.999));
        return nose(row,a);
      }
      for(let j=1;j<profile.length;j++){
        const a=sample(profile[j-1]), b=sample(profile[j]);
        if(b[1]>=y) return [a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1])-offset,y,z];
      }
      return [2,y,z];
    }
    function patch(y,z,w,h,col,lean=0,offset=.015,glow=0) {
      const pt=(u,v)=>surface(y+h*v+lean*u,z+w*u,offset);
      for(let i=-4;i<4;i++) {
        const u=i/8, v=(i+1)/8;
        quad(pt(u,-.5),pt(v,-.5),pt(v,.5),pt(u,.5),rgb(col,1,glow));
      }
    }
    for(const s of [-1,1]){
      patch(1.55,s*1.02,.68,.36,0x123267,s*.19);
      patch(1.555,s*1.02,.58,.245,0x07182b,s*.16,.027);
      patch(1.59,s*1.02,.51,.065,0xeafaff,s*.14,.04,-1);
      patch(1.495,s*.9,.14,.075,0xffc666,s*.03,.045,.95);
      patch(1.53,s*1.06,.105,.07,white,s*.026,.045,-1);
      patch(2.02,s*1.26,.31,.042,0xff8e21,s*.08);
      // Windshield wipers and trim.
      for(let j=0;j<6;j++){
        const p = t=>surface(2.46+.24*t,s*(.17+.95*t),.044);
        rod(p(j/6),p((j+1)/6),.016,0x08192d);
      }
      for(let j=0;j<4;j++) patch(.72+j*.075,s*.85,.48,.043,0x0b2443,s*.065);
    }
    // Reflected sky on the wrap-around glazing, sampled along its curve.
    for (let j=0;j<16;j++){
      const pt=(i,h)=>surface(3.24+h-.12*sin(i*.15),-1.18+.159*i,.019);
      quad(pt(j,0),pt(j,.085),pt(j+1,.085),pt(j+1,0),rgb(0x355977));
    }
    patch(3.6,0,1.28,.19,0x0b1526,0,.04);
    for(let i=-9;i<=9;i++) patch(3.59,i*.055,.038,.05+rand()*.052,0xffad35,0,.055,.95);
    patch(1.78,0,.46,.24,0xf1f2f4);
    patch(1.86,0,.46,.08,0xff7827,0,.024);
    patch(1.70,0,.46,.08,0x159459,0,.024);
    patch(1.78,0,.066,.066,0x15376d,0,.031);
    patch(.76,0,.81,.44,0x102037);
    box(-.1,.74,0,.18,.29,.58,0x27384f);
    box(-.21,.74,0,.1,.19,.34,0x111e2e);

    for(let car=0;car<3;car++){
      const x=car*21.4;
      if(car){
        box(x+10.5,2.45,0,21,3.13,3.18,white);
        box(x+10.5,4.063,0,21,.21,2.92,0xd5e4ec);
        box(x+10.5,1.05,0,21,.72,3.21,blue);
        box(x+10.5,1.43,0,21,.09,3.22,0xff842a);
        box(x-.2,2.35,0,.42,3.15,2.96,0x243952);
      }
      box(x+11.4,.69,0,19,.67,2.72,0x162740);
      box(x+11,.3,0,12,.42,2.35,0x36495d);
      for (const s of [-1,1]) {
        const start=car ? 2.2 : 5.72, count=car ? 12 : 10;
        box(x+(start+18.82)/2,2.96,1.606*s,18.82-start,1.23,.04,0x142940);
        for(let j=0;j<count;j++){
          const w=(18.82-start)/count, cx=x+start+(j+.5)*w;
          const glow = rand()>.14 ? .83 : .12;
          box(cx,2.966,1.632*s,w-.12,.97,.035,0x315776,glow);
          box(cx,3.25,1.654*s,w-.14,.28,.01,0x507a95,glow);
          if (j%3!==0) {
            const pane = (u,v)=>[cx+w*u,2.97+v,1.667*s];
            quad(pane(-.36,.46),pane(-.13,.46),pane(.2,-.4),pane(.08,-.4),rgb(0x43688a,1,glow));
          }
          box(cx,2.69,1.654*s,w-.14,.24,.01,0x18344f,glow*.75);
        }
        for(const dx of [car?1.15:4.94,19.86]){
          box(x+dx,2.57,1.621*s,1.31,2.71,.045,blue);
          box(x+dx,2.57,1.655*s,1.13,2.57,.036,0xe5eff6);
          box(x+dx,2.95,1.68*s,.71,1.05,.04,glass,.1);
          box(x+dx,1.19,1.68*s,1.29,.085,.16,0x172e49);
          box(x+dx-.44,2.2,1.706*s,.06,.26,.04,steel);
        }
        box(x+11.8,1.79,s*1.62,13.46,.043,.025,blue);
        box(x+7,2.035,s*1.62,1.14,.22,.016,glass,.48);
        for(let j=0;j<8;j++) box(x+14.02+.088*j,.996,s*1.58,.04,.28,.03,0x0b2a55);
        for(const dx of [3.6,17.6]){
          box(x+dx,.5,1.18*s,3.36,.56,.36,0x192434);
          for(const a of [-.93,.93]){
            const hub = [x+dx+a,.43,s*1.39];
            for(let k=0;k<16;k++){
              const point = n=>[hub[0]+.43*cos(n*PI/8),.43+.43*sin(n*PI/8),hub[2]];
              tri(hub,point(k),point(k+1),rgb(0x0a1c30));
            }
            box(hub[0],.43,s*1.4,.31,.24,.12,steel);
          }
        }
      }
      for(const dx of [7,16]){
        box(x+dx,4.27,0,3.6,.19,2.02,0xadbdcc);
        for(let k=0;k<10;k++) box(x+dx+k*.24-1.08,4.378,0,.13,.03,1.61,steel);
      }
      if(car%2===0) {
        for(const s of [-1,1]){
          const a=[x+11,4.26,s*.5], b=[x+9.6,4.99,s*.5], c=[x+11.83,5.66,s*.46];
          rod(a,b,.068,0x283d50); rod(b,c,.049,0x334355);
        }
        box(x+11.83,5.69,0,.19,.077,2.12,0x223246);
      }
    }

    // Deck, abutments, sleepers, running rails and overhead power.
    box(41,-.82,0,155,.67,5.45,0x80909c);
    box(41,-1.48,0,155,.88,4.81,0x546777);
    box(41,-.38,0,155,.25,4.94,0x61707c);
    box(41,-.366,2.64,155,.31,.23,0xd7dee0);
    box(41,-.754,2.737,155,.16,.045,0x405572);
    box(41,-.862,2.737,155,.046,.046,0xffb15d);
    for(let x=-24;x<98;x+=9){
      box(x,-2,0,2.3,.48,5.2,0x85969f);
      box(x,-9,0,1.37,13.78,3.75,0x9caab2);
      box(x,-2.47,0,1.48,.57,3.89,0x556477);
    }
    for(let x=-20;x<46;x+=.59) {
      box(x,-.218,0,.29,.133,2.92,0xc0c5c7);
      for (const s of [-1,1]) {
        box(x,-.136,s*.875,.22,.06,.38,0x455263);
        if(x<1) box(x,-.091,s*1.014,.096,.088,.09,0x927262);
      }
    }
    for(const s of [-1,1]) {
      box(41,-.089,.874*s,155,.16,.134,0x374254);
      box(41,-.018,.874*s,155,.045,.147,0xcad3da);
    }
    // Shadows sit between the rails and the wheels.
    box(50,-.175,0,100,.094,3.2,0x202e41);
    box(51,-.123,1.78,100,.033,.44,0x374454);
    for(let x=6;x<99;x+=24){
      box(x,3,-2.46,.18,7.27,.21,0x475d70);
      box(x,6.64,-1.05,.11,.11,3.16,0x33485a);
      rod([x,4.53,-2.46],[x,6.61,-.12],.047,steel);
      rod([x,5.73,0],[x,6.63,-1.82],.045,steel);
      for (let i=0;i<5;i++) box(x,5.63+i*.111,-2.41,.31,.066,.31,0x203445);
    }
    rod([-28,5.76,0],[106,5.76,0],.018,0x455569);
    for(let x=-18;x<93;x+=24) {
      const wire=t=>[x+24*t,6.66-2.52*t*(1-t),0];
      for(let j=0;j<12;j++){
        rod(wire(j/12),wire((j+1)/12),.014,0x60707e);
        if(j%3===0) rod(wire(j/12),[x+2*j,5.76,0],.01,0x657584);
      }
    }

    // Broken ridgelines built in concentric arcs. Closer ridges move faster
    // than the snowy skyline when the camera rotates.
    function ridge(radius,base,amplitude,colors,snow) {
      let last;
      for(let i=-94;i<=124;i++){
        const a=i*.024;
        const h=base+amplitude*(.55*sin(a*8+radius)+.27*cos(a*21)+.17*sin(a*34)+rand()*.16);
        const pt=(y,r,da=0)=>{
          const x=r*cos(a+da), z=r*sin(a+da);
          // Leave an opening for the viaduct up to the tunnel mouth.
          if (x>0 && x<46 && Math.abs(z)<7) y=Math.min(y,-2.8);
          return [x,y,z];
        };
        const line=[pt(h,radius),pt(h-.023*radius-rand()*.044*radius,radius*.977,.009),
                    pt(h-.089*radius,radius*.87,-.009),pt(-24,radius*.8)];
        if(last) {
          for(let j=0;j<3;j++){
            const sunny=last[j][1]<line[j][1];
            const palette=snow && j===0 && h>base+amplitude*.05 ? [0xfdfbff,0xbdd7e6] : colors;
            const col=palette[sunny?0:1];
            tri(last[j],line[j],last[j+1],rgb(col,.94+rand()*.09));
            tri(last[j+1],line[j],line[j+1],rgb(col,.87+rand()*.13));
          }
        }
        last=line;
      }
    }
    ridge(101,9,10,[0x93b5ce,0x5077a8],true);
    ridge(73,4,6,[0x73a8b5,0x3a7598],false);
    ridge(46,.1,4.7,[0x549999,0x256280],false);
    ridge(32,-3,4,[0x51957e,0x1b5f62],false);
    box(0,-10.2,0,180,.2,180,0x43babd);
    for(let j=0;j<230;j++) box(rand()*60-19,-10.08,rand()*60-27,rand()*2+.25,.02,.095,0x7ed5cb);

    function pine(x,y,z,h) {
      const tone=[0x115859,0x1e7060,0x286853,0x448856,0x20535b][Math.floor(rand()*5)];
      box(x,y+h*.29,z,h*.065,h*.57,h*.065,0x433e35);
      for(let j=0;j<3;j++) {
        const w=h*(.237-.039*j);
        const corner=t=>[x+w*sin(t),y+h*(.18+.176*j),z+w*cos(t)];
        for(let k=0;k<7;k++) {
          const a=k*2*PI/7;
          tri(corner(a),corner(a+2*PI/7),[x,y+h*(.60+.2*j),z],rgb(tone,.84+.13*j-.33*sin(a)));
        }
      }
    }
    function bank(x,z,y,r) {
      const base = t=>[x+r*cos(t),-12,z+r*sin(t)];
      const rim = t=>[x+.46*r*cos(t),y-.9,z+.46*r*sin(t)];
      for(let i=0;i<9;i++) {
        const u=i*2*PI/9,v=(i+1)*2*PI/9;
        quad(base(u),base(v),rim(v),rim(u),rgb(0x24535b,.92-.23*cos(u)));
        tri(rim(u),rim(v),[x,y,z],rgb(0x467e63,.86-.18*cos(u)));
      }
    }
    for(let j=0;j<100;j++){
      const a=rand()*4.1-1.72;
      const x=cos(a)*24, z=sin(a)*24;
      if (Math.abs(z)<7) continue;
      const y=-5+1.3*sin(9*a);
      bank(x,z,y,4.6);
      for(let i=0;i<4;i++) pine(x+rand()*2-1,y-.78,z+rand()*2-1,rand()*4+2.2);
    }
    for(let i=0;i<18;i++){
      const x=i*2.1-5;
      bank(x,7.8,-6,4.7);
      for(let j=0;j<6;j++) pine(x+rand()*2,-6.9,6.2+rand()*2,3+rand()*3.1);
    }
    // Masonry tunnel with a recessed, curved entrance.
    for(const s of [-1,1]) {
      for(let j=0;j<16;j++) {
        const x=46+rand()*3, z=s*(7+rand()*12), height=4+rand()*3;
        bank(x,z,height,6.5);
        pine(x-1,z<0 ? height-.7 : height-1,z,2+rand()*3.6);
      }
      for(let j=0;j<18;j++) {
        const x=37+rand()*7, z=s*(6+rand()*8), height=rand()*3-1;
        bank(x,z,height,4.5);
        pine(x-.7,height-1,z,2+rand()*3.2);
      }
      box(45,1.1,s*4,2,5.9,1.6,0x63788c);
      box(44.1,1.1,s*3.58,.75,5.9,.82,0xa4acb1);
    }
    bank(56,0,9.48,12);
    box(46,7.95,0,3,.45,10.4,0x7a8e90);
    for(const s of [-1,1]) box(45.63,5.8,s*4.11,2.4,3.98,2.18,0x708489);
    for(let j=0;j<15;j++) pine(45+rand()*2,7.4,rand()*10-5,1.1+rand()*2.6);
    box(46,1.36,0,1,6.8,6.66,0x081627);
    const arch=(i,r,x)=>[x,4.05+r*sin(i*PI/20),r*cos(i*PI/20)];
    for(let i=0;i<20;i++){
      quad(arch(i,3.2,43.72),arch(i,4.12,43.72),arch(i+1,4.12,43.72),arch(i+1,3.2,43.72),
           rgb(0xc8c9c5,.78+rand()*.16));
      quad(arch(i,3.2,43.72),arch(i,3.2,45.5),arch(i+1,3.2,45.5),arch(i+1,3.2,43.72),rgb(0x24374b));
      tri(arch(i,3.2,45.5),arch(i+1,3.2,45.5),[45.5,4,0],rgb(0x081627));
    }
    return new Float32Array(vertices);
  }

  function renderer() {
    const program = gl.createProgram();
    for(const [type,source] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]]) {
      const shader=gl.createShader(type);
      gl.shaderSource(shader,source);
      gl.compileShader(shader);
      if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
      gl.attachShader(program,shader);
      gl.deleteShader(shader);
    }
    gl.linkProgram(program);
    if(!gl.getProgramParameter(program,gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    const mesh=buildScene();
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER,mesh,gl.STATIC_DRAW);
    for(const [name,size,start] of [["point",3,0],["paint",3,3],["glow",1,6]]) {
      const loc=gl.getAttribLocation(program,name);
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc,size,gl.FLOAT,false,28,start*4);
    }
    const uniforms = Object.fromEntries(["offset","bearing","tilt","aspect","distanceToCab","focal","night"]
      .map(name=>[name,gl.getUniformLocation(program,name)]));
    const count=mesh.length/7;
    gl.enable(gl.DEPTH_TEST);
    return function draw() {
      const w=canvas.clientWidth, h=canvas.clientHeight;
      if(!w || !h || gl.isContextLost()) return;
      const scale=Math.min(devicePixelRatio,2,Math.sqrt(2600000/(w*h)));
      if(canvas.width!==Math.round(w*scale) || canvas.height!==Math.round(h*scale)){
        canvas.width=Math.round(w*scale); canvas.height=Math.round(h*scale);
      }
      gl.viewport(0,0,canvas.width,canvas.height);
      gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
      const expanded=stage.classList.contains("expanded");
      const small=window.innerWidth<=760;
      const anchor=expanded ? .35 : small ? .328 : .565;
      gl.uniform2f(uniforms.offset,anchor*2-1,expanded ? -.08 : -.105);
      gl.uniform2f(uniforms.bearing,sin(yaw),cos(yaw));
      gl.uniform2f(uniforms.tilt,cos(pitch),sin(pitch));
      gl.uniform1f(uniforms.aspect,w/h);
      gl.uniform1f(uniforms.distanceToCab,distance);
      gl.uniform1f(uniforms.focal,Math.min(1.55,1.09*w/h));
      gl.uniform1f(uniforms.night,document.documentElement.dataset.theme==="dark" ? 1 : 0);
      gl.drawArrays(gl.TRIANGLES,0,count);
      stage.classList.add("ready");
    };
  }

  const home=[.625,.137,11.65];
  let [yaw,pitch,distance]=home;
  let draw,frame,drag;
  function start() {
    try { draw=renderer(); draw(); }
    catch(err) { stage.classList.remove("ready"); console.warn("RailPulse 3D unavailable",err); }
  }
  function redraw() {
    cancelAnimationFrame(frame);
    frame=requestAnimationFrame(()=>draw?.());
  }
  function orbit(a,b) {
    yaw=clamp(a,.09,1.47);
    pitch=clamp(b,.018,.62);
    redraw();
  }
  function reset() {
    [yaw,pitch,distance]=home;
    redraw();
  }
  function zoom(step) {
    distance=clamp(distance+step,9.2,21);
    redraw();
  }
  const launcher=document.querySelector("[data-model]");
  const expand=stage.querySelector("[data-expand]");
  function toggle() {
    const full=stage.classList.toggle("expanded");
    document.documentElement.classList.toggle("viewing-express",full);
    expand.setAttribute("aria-expanded",String(full));
    expand.title=full ? "Close 3D view" : "Expand 3D view";
    expand.setAttribute("aria-label",expand.title);
    if(full) {
      stage.close();
      stage.showModal();
      canvas.focus({preventScroll:true});
    } else {
      stage.close();
      stage.setAttribute("open","");
      (stage.classList.contains("compact") ? launcher : expand).focus({preventScroll:true});
    }
    redraw();
  }
  launcher.addEventListener("click",toggle);
  expand.addEventListener("click",toggle);
  stage.addEventListener("cancel",e=>{e.preventDefault();toggle();});
  stage.querySelector("[data-reset]").addEventListener("click",reset);
  stage.querySelector("[data-closer]").addEventListener("click",()=>zoom(-1.65));
  stage.querySelector("[data-farther]").addEventListener("click",()=>zoom(1.65));
  canvas.addEventListener("pointerdown",e=>{
    if(!e.isPrimary || e.button!==0) return;
    canvas.setPointerCapture(e.pointerId);
    drag={x:e.clientX,y:e.clientY,yaw,pitch,id:e.pointerId};
  });
  canvas.addEventListener("pointermove",e=>{
    if(drag?.id!==e.pointerId) return;
    orbit(drag.yaw+(e.clientX-drag.x)*.004,drag.pitch+(e.clientY-drag.y)*.003);
  });
  canvas.addEventListener("lostpointercapture",()=>{drag=null;});
  canvas.addEventListener("keydown",e=>{
    switch(e.key) {
      case "ArrowLeft": orbit(yaw-.09,pitch); break;
      case "ArrowRight": orbit(yaw+.09,pitch); break;
      case "ArrowUp": orbit(yaw,pitch+.06); break;
      case "ArrowDown": orbit(yaw,pitch-.06); break;
      case "+": case "=": zoom(-1.65); break;
      case "-": zoom(1.65); break;
      case "Home": reset(); break;
      default: return;
    }
    e.preventDefault();
  });
  canvas.addEventListener("webglcontextlost",e=>{
    e.preventDefault();
    if(stage.classList.contains("expanded")) toggle();
    stage.classList.remove("ready");
  });
  canvas.addEventListener("webglcontextrestored",start);
  new ResizeObserver(redraw).observe(canvas);
  new MutationObserver(redraw).observe(document.documentElement,{attributeFilter:["data-theme"]});
  start();
})();
