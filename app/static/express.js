/* Mountain Express. +Y is up, metres are world units and the cab faces -X.
   The follow camera runs alongside the first carriage. Trackside fixes the
   camera in world space. Both use the same wheel phase and rail spacing. */
(() => {
  "use strict";
  const stage = document.getElementById("hero-stage");
  const canvas = stage?.querySelector("canvas");
  if (!canvas) return;
  const gl = canvas.getContext("webgl", { antialias:true, alpha:false, powerPreference:"low-power" });
  if (!gl || !stage.showModal || !window.ResizeObserver || !window.IntersectionObserver) return;

  // Material IDs shared by the mesh and shaders: 0 body, 1 windshield,
  // 2 glazing, 3 trim, 4 lamps, 5 decals, 6 track, 7 rail, 8 bridge,
  // 9 wheels, 10 foliage, 11 wires, 12 headlight glow, 20 sky.
  const vertex = `
    attribute vec3 point, paint, normal;
    attribute vec2 texcoord;
    attribute float material;
    uniform vec2 bearing, tilt, offset;
    uniform float distanceToCab, aspect, focal, shift, wheel, time, lift;
    uniform float grove;
    varying vec3 vColor, vNormal, pos, eye;
    varying vec2 uv;
    varying float kind, depth;
    void main() {
      vColor=paint; kind=material; vNormal=normal; uv=texcoord;
      // The far field is projected ray by ray. No scrolling sky layer.
      if (material == 20.) {
        gl_Position=vec4(point.xy, .99999, 1.);
        uv=(point.xy-offset)*vec2(aspect,-1.)/(2.*focal);
        return;
      }
      pos=point;
      if(material==9.) {
        vec2 d=pos.xy-texcoord;
        pos.xy=texcoord+mat2(cos(wheel),sin(wheel),-sin(wheel),cos(wheel))*d;
      }
      pos.x+=shift;
      // Wrap individual trees behind the camera, keeping the whole crown intact.
      if (grove > .5 && paint.b + shift > 149.) pos.x-=192.;
      if (lift>0. && material!=9.) {
        pos.y+=.008*sin(time*5.+point.x*.2);
        pos.z+=.012*sin(time*2.7+point.x*.13);
      }
      // Transition into the bend beyond the close foreground.
      float bend=max(pos.x-74.,0.);
      if(material!=10.) pos.z+=.012*bend*bend;
      float forward=dot(pos.xz,vec2(bearing.y,-bearing.x));
      float height=pos.y-2.12;
      depth=distanceToCab+forward*tilt.x-height*tilt.y;
      vec2 view=vec2(dot(pos.xz,bearing)/aspect,height*tilt.x+forward*tilt.y);
      eye=vec3(-distanceToCab*tilt.x*bearing.y, 2.12+distanceToCab*tilt.y, distanceToCab*tilt.x*bearing.x);
      gl_Position=vec4(view*(2.*focal)+offset*depth,1.0006*depth-.3,depth);
      if(material==12.) gl_Position.xy+=texcoord*vec2(1./aspect,1.)*focal*1.9;
    }`;
  const fragment = `
    precision highp float;
    uniform sampler2D landscape, details;
    uniform float time, night, yaw, pitch, cab, run;
    varying vec3 vColor, vNormal, pos, eye;
    varying vec2 uv;
    varying float kind, depth;
    float hash(vec2 p) {
      vec3 v=fract(vec3(p.xyx)*.1031);
      v+=dot(v,v.yzx+33.33);
      return fract((v.x+v.y)*v.z);
    }
    vec3 sky(vec2 coord) {
      vec2 p=coord;
      p.x=1.-abs(mod(p.x,2.)-1.);
      vec3 day=texture2D(landscape,clamp(p,.001,.999)).rgb;
      float lum=dot(day,vec3(.25,.61,.14));
      vec3 dusk=vec3(.018,.05,.11)+pow(lum,2.)*vec3(.2,.35,.59);
      float sun=length((p-vec2(.2973,.322))*vec2(2.5,1.));
      dusk+=vec3(.78,.89,.99)*(1.-smoothstep(.015,.018,sun))+.17*exp(-sun*21.);
      dusk+=.43*step(.9987,hash(floor(p*vec2(1650.,660.))))*(1.-smoothstep(.06,.21,p.y));
      vec3 col=mix(day,dusk,night);
      col=mix(col,mix(vec3(.20,.47,.70),vec3(.012,.026,.079),night),smoothstep(.0,.22,-p.y));
      return mix(col,mix(vec3(.043,.116,.119),vec3(.009,.019,.05),night),smoothstep(.955,1.05,p.y));
    }
    void main() {
      if(kind>19.5) {
        float pan=atan(uv.x)+.625-yaw;
        vec2 coord=vec2(.385+pan*.414,.590+(uv.y+pitch-.137)*.973);
        gl_FragColor=vec4(sky(coord),1.);
        return;
      }
      if(kind>11.5 && kind<12.5) {
        float r=length(uv);
        float glow=.82*exp(-r*9.)+.18*exp(-r*3.6)+.34*exp(-abs(uv.y)*80.-abs(uv.x)*4.);
        gl_FragColor=vec4(vec3(.86,.923,1.)*glow*(.71+night)*(1.-smoothstep(.81,1.,r)),1.);
        return;
      }
      vec3 V=normalize(eye-pos);
      vec3 N=normalize(vNormal);
      if(dot(N,V)<0.) N=-N;
      vec3 light=normalize(vec3(-.84,.40,-.33));
      vec3 R=reflect(-V,N);
      float ndv=clamp(dot(N,V),0.,1.);
      float rim=pow(1.-ndv,3.);
      float facing=max(dot(N,light),0.);
      float sun=clamp(dot(R, light),0.,1.);
      float railX=pos.x-run;
      float pole=mod(railX+pos.z*1.12+8.,32.)-16.;
      float shadow=1.-.35*(1.-smoothstep(.09,.39,abs(pole)));
      float ao=.65+.35*smoothstep(.58,1.7,pos.y);
      vec3 warmth=mix(vec3(1.,.76,.53),vec3(.36,.57,1.),night);
      vec3 ambient=mix(vec3(.66,.735,.837),vec3(.195,.295,.507),night);
      vec3 diffuse=ambient*(.93+.25*N.y)+warmth*(.47*facing+.04)*shadow;
      vec3 color=vColor*diffuse;

      if(kind<3.5) {
        // Clear coat, laminated cab glass, and coach windows sample the same
        // mountains as the sky. Near-field moving streaks come from track space.
        vec2 envUV=vec2(.51+.32*R.x-.27*R.z,.44-.48*R.y);
        vec3 env=texture2D(landscape,clamp(envUV,.001,.999),1.).rgb;
        float line=mod(railX+R.x*7.,32.);
        float tree=texture2D(details,vec2(fract(railX*.041+R.x*.4),.69-R.y*.27)).a;
        env*=1.-.57*(1.-smoothstep(.014,.22,abs(line-15.)))-.20*tree;
        env*=mix(vec3(1.),vec3(.18,.30,.63),night);
        if(kind>.5 && kind<2.5) {
          float coach=step(1.5,kind);
          float horizon=1.-smoothstep(.0,.64,R.y);
          vec3 valley=texture2D(landscape,vec2(envUV.x,clamp(.47-.24*R.y+.12*abs(N.x),.03,.95))).rgb;
          vec3 glass=mix(env,valley*mix(1.,.22,night),.39);
          color=vec3(.008,.03,.059)+glass*vec3(.46,.57,.64)*(.62+rim*.55);
          color+=vec3(.018,.042,.055)*horizon;
          float slope=mod(pos.x+.97*pos.y,2.8);
          color+=vec3(.023,.031,.042)*smoothstep(.07,.64,slope)*(1.-smoothstep(.64,1.62,slope));
          color*=.90+.1*smoothstep(.04,.20,abs(pole));
          float curtain=smoothstep(-.31,.18,sin(pos.x*7.+.8));
          color+=coach*vec3(.98,.66,.27)*vColor.r*(.085+night*.85)*(.38+.62*curtain)
            *smoothstep(2.47,2.79,pos.y)*(1.-.54*smoothstep(3.19,3.42,pos.y));
        } else {
          color*=ao*mix(1.,shadow,.47);
          color+=env*(.085+rim*.26)+warmth*(.49*pow(sun,52.)+.65*pow(sun,250.));
          color+=vec3(.98,.6,.27)*pow(max(0.,-N.x),3.)*.063*(1.-night);
          if(kind>2.5) color*=.64+.35*smoothstep(.18,.83,pos.y);
        }
      } else if(kind<4.5) {
        color=vColor;
      } else if(kind<5.5) {
        // Enamel signs, carriage markings, and destination board.
        vec4 decal=texture2D(details,uv);
        color=decal.rgb*mix(vec3(1.),diffuse,step(.18,uv.y));
      } else if(kind<8.5) {
        // Weathered track bed, sleepers, rails and precast concrete.
        vec2 axis=abs(N.x)>.8 ? vec2(pos.z,pos.y) : vec2(railX,pos.y+pos.z);
        float grain=texture2D(details,fract(axis*vec2(.017,.081))*vec2(1.,.19)+vec2(0.,.794)).r;
        grain+=.12*(hash(floor(vec2(railX,pos.z+pos.y)*52.))-.5);
        float contact=1.-smoothstep(1.35,2.9,abs(pos.z-.52))*smoothstep(-1.,2.,pos.x-cab);
        color*=.67+.46*grain;
        color*=mix(.34,1.,contact)*shadow;
        if(kind>6.5 && kind<7.5) color+=vec3(1.,.91,.76)*(.49+.23*grain)*max(N.y,0.)*(1.-.7*night)*contact;
        if(kind>7.5) color*=.75+.22*smoothstep(.0,.48,abs(pos.z)-2.1);
      } else if(kind>9.5 && kind<10.5) {
        vec4 pine=texture2D(details,uv);
        if(pine.a<.35) discard;
        color=pine.rgb*vColor.rrr*mix(vec3(1.),vec3(.21,.34,.52),night);
        color*=.79+.21*smoothstep(.0,.67,1.-uv.y);
      } else if(kind>10.5 && kind<11.5) {
        color*=.64;
      }
      float haze=1.-exp(-max(0.,depth-14.)*.005);
      color=mix(color,mix(vec3(.66,.65,.60),vec3(.13,.195,.31),night),haze);
      gl_FragColor=vec4(color,1.);
    }`;

  const { sin, cos, PI } = Math;
  const clamp=(v,lo,hi)=>Math.min(hi,Math.max(lo,v));
  function randomSource() {
    let seed=1287;
    return ()=> (seed=seed*16807%2147483647)/2147483647;
  }

  // One local atlas for LED lettering, side panels, mirrored firs and ballast.
  // The texture is built once, never inside the animation loop.
  function makeAtlas() {
    const image=document.createElement("canvas");
    image.width=image.height=1024;
    const pen=image.getContext("2d",{willReadFrequently:true}), rand=randomSource();
    function panel(y,h,bg,ink,caption,size) {
      pen.fillStyle=bg;
      pen.fillRect(0,y,1024,h);
      pen.font="bold "+size+"px sans-serif";
      pen.textAlign="center";
      pen.textBaseline="middle";
      pen.fillStyle=ink;
      pen.fillText(caption,512,y+h/2+3,941);
    }
    panel(0,174,"#080f19","#ffaf35","R A I L P U L S E",133);
    pen.fillStyle="#0006";
    for(let n=0;n<1024;n+=6) pen.fillRect(n,0,1,174);
    for(let n=0;n<174;n+=6) pen.fillRect(0,n,1024,1);
    panel(180,104,"#f7fbff","#16315b","I N D I A N   R A I L W A Y S",88);
    panel(288,68,"#071933","#fce4ab","12952     •     NEW DELHI    —    MUMBAI",52);
    pen.drawImage(fir,0,358,505,445);
    pen.save();
    pen.translate(1024,0);
    pen.scale(-1,1);
    pen.drawImage(fir,0,358,505,445);
    pen.restore();
    const grain=pen.createImageData(1024,214);
    for(let j=0;j<grain.data.length;j+=4){
      const gray=45+Math.floor(rand()*172);
      grain.data.set([gray,gray,gray,255],j);
    }
    pen.putImageData(grain,0,810);
    return image;
  }

  function buildScene() {
    const rand=randomSource(), vertices=[], batches=[];
    const rgb=(hex,light=1,material=0)=>[
      ((hex>>16)&255)*light/255,((hex>>8)&255)*light/255,(hex&255)*light/255,material
    ];
    const minus=(a,b)=>a.map((v,k)=>v-b[k]);
    function face(a,b,c) {
      const [x,y,z]=minus(b,a), [u,v,w]=minus(c,a);
      const n=[y*w-z*v,z*u-x*w,x*v-y*u];
      const length=Math.hypot(...n)||1;
      return n.map(t=>t/length);
    }
    function batch(type,period=0) {
      batches.push({ type,period,first:vertices.length/12 });
    }
    function tri(a,b,c,tone,normal=face(a,b,c)) {
      for(const v of [a,b,c]) vertices.push(...v,...tone,...(v.normal||normal),...(v.uv||[0,0]));
    }
    function quad(a,b,c,d,tone) {
      const n=face(a,b,c);
      tri(a,b,c,tone,n);
      tri(a,c,d,tone,n);
    }
    function label(a,b,c,d,top,bottom,material=5,shade=1,left=.002,right=.998) {
      a.uv=[left,top]; b.uv=[right,top]; c.uv=[right,bottom]; d.uv=[left,bottom];
      const tint=rgb(0xffffff,shade,material);
      if(material===10) tint[2]=(a[0]+b[0])*.5;
      quad(a,b,c,d,tint);
    }
    batch("sky");
    quad([-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0],rgb(0xffffff,1,20));

    batch("train");
    function box(x,y,z,w,h,d,col,material=0, intensity=1) {
      const l=x-w/2, r=x+w/2, u=y+h/2, v=y-h/2, f=z+d/2, b=z-d/2;
      const a=[l,u,f], e=[r,u,f], i=[r,u,b], o=[l,u,b];
      const A=[l,v,f], E=[r,v,f], I=[r,v,b], O=[l,v,b];
      quad(a,e,i,o,rgb(col,intensity,material));
      quad(a,e,E,A,rgb(col,intensity,material));
      quad(a,o,O,A,rgb(col,intensity,material));
      quad(e,i,I,E,rgb(col,intensity,material));
      quad(o,i,I,O,rgb(col,intensity,material));
      quad(A,E,I,O,rgb(col,intensity,material));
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

    // Body loft in horizontal sections. The analytic surface normals follow
    // both the windscreen rake and the changing curvature of the nose.
    const white=0xf5f7fd, blue=0x134083, glass=0x091523, steel=0x536473;
    const profile = [
      [.34,.54,1.20,1.4,0x101822], [.48,.27,1.37,1.53,0x18273c],
      [.73,.06,1.46,1.68,0x113262], [.89,-.038,1.51,1.76,0x11408a,.05],
      [1.23,-.159,1.555,1.9,0xff6817,.24], [1.32,-.17,1.57,1.94,white,.245],
      [1.64,-.183,1.594,2.02,white,.21], [1.89,-.142,1.607,2.07,white,.16],
      [2.07,-.054,1.613,2.105,blue,.10], [2.19,.052,1.62,2.16,glass,.114],
      [2.33,.21,1.62,2.2,glass,.12], [2.55,.48,1.62,2.20,glass,.129],
      [2.91,.939,1.618,2.20,glass,.136], [3.27,1.395,1.61,2.19,glass,.126],
      [3.59,1.86,1.593,2.13,glass,.09], [3.74,2.115,1.57,2.07,blue,.057],
      [3.87,2.4,1.51,1.95,white,.028], [4.005,2.78,1.41,1.86,white],
      [4.118,3.21,1.29,1.68,0xdde6ed], [4.172,3.74,1.065,1.45,0xd2dce6]
    ];
    function shape(j,a) {
      const [y,x,w,curve,,dip=0]=profile[clamp(j,0,profile.length-1)];
      return [x+curve*(1-cos(a)),y-dip*cos(a)**2,w*sin(a)];
    }
    function nose(j,a) {
      const p=shape(j,a);
      const vertical=minus(shape(j+1,a),shape(j-1,a));
      p.normal=face(p,shape(j,a+.001),p.map((x,k)=>x+vertical[k]));
      return p;
    }
    for(let j=0;j<profile.length-1;j++) {
      const col=profile[j][4];
      for(let k=-36;k<36;k++){
        const a=k*PI/72, b=(k+1)*PI/72;
        const windscreen=j>=10 && j<14 && Math.abs(k+.5)<21;
        const sideGlass=j>=10 && j<14 && Math.abs(k+.5)>=24;
        const mullion=windscreenBar(k,j);
        const mat=!mullion && (windscreen || sideGlass) ? 1 : 0;
        quad(nose(j,a),nose(j,b),nose(j+1,b),nose(j+1,a),rgb(mullion ? 0x060d12 : col,1,mat));
      }
      for(const s of [-1,1]) {
        const a=nose(j,s*PI/2), b=nose(j+1,s*PI/2);
        const end=j>=9 && j<=14 ? 4.51 : 21;
        const c=[end,b[1],b[2]], d=[end,a[1],a[2]];
        c.normal=b.normal; d.normal=a.normal;
        quad(a,b,c,d,rgb(col,1,j>=10 && j<14 ? 1 : 0));
        if(end<21) quad(c,d,[21,a[1],a[2]],[21,b[1],b[2]],rgb(white));
      }
    }
    function windscreenBar(k,j) {
      return j>=10 && j<14 && (Math.abs(k+.5)<1 || (Math.abs(k+.5)>20 && Math.abs(k+.5)<24));
    }
    const roof=profile.length-1;
    for(let k=-36;k<36;k++) tri([5.19,4.172,0],nose(roof,k*PI/72),nose(roof,(k+1)*PI/72),rgb(0xd2dce6));
    box(13.095,4.16,0,15.81,.022,2.13,0xd2dce6);

    // Place cab details directly on the loft.
    function surface(y,z,offset=.018) {
      const sample=j=>shape(j,Math.asin(clamp(z/profile[j][2],-.999,.999)));
      for(let j=1;j<profile.length;j++){
        const a=sample(j-1), b=sample(j);
        if(b[1]>=y) return [a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1])-offset,y,z];
      }
      return [2,y,z];
    }
    function patch(y,z,w,h,col,lean=0,offset=.019,mat=0,bevel=0) {
      const pt=(u,v)=>surface(y+h*v*(1-bevel*Math.pow(2*u,6))+lean*u,z+w*u,offset);
      for(let i=-8;i<8;i++) {
        const u=i/16,v=(i+1)/16;
        quad(pt(u,-.5),pt(v,-.5),pt(v,.5),pt(u,.5),rgb(col,1,mat));
      }
    }
    const lamps=[];
    for(const s of [-1,1]) {
      patch(1.485,s*.996,.82,.405,0x778293,s*.24,.022,3,.65);
      patch(1.485,s*.996,.8,.38,0x070e1a,s*.24,.034,3,.62);
      patch(1.509,s*.996,.715,.24,0x172433,s*.21,.046,3,.58);
      patch(1.585,s*1.017,.646,.031,0xf9fbff,s*.19,.06,4,.18);
      for(let k=0;k<3;k++) {
        const u=.795+k*.133,v=1.405+k*.045;
        patch(v,s*u,.116,.108,0x9cadb8,s*.016,.059,3,.51);
        patch(v,s*u,.087,.081,0xfffbe9,s*.016,.07,4,.51);
      }
      lamps.push(surface(1.5,s*.98,.11));
      patch(1.57,s*1.254,.095,.064,0xff9b23,s*.022,.075,4,.35);
      for(let j=0;j<10;j++) {
        const w=t=>surface(2.29+.22*t+.045*sin(t*PI),s*(.12+1.05*t),.042);
        rod(w(j/10),w((j+1)/10),.014,0x070e19);
        if(j<5) rod(w(.36+j*.085),w(.36+(j+1)*.085),.024,0x05080c);
      }
      rod(surface(2.147,s*.38,.048),surface(2.462,s*.7,.076),.023,0x121824);
      for(let j=0;j<4;j++) patch(.59+j*.083,s*.925,.465,.042,0x071930,s*.043,.026);
      patch(1.873,s*1.325,.199,.035,0xf79825,s*.036,.025,4);
      // Quarterlights, trim and mirrors.
      rod([3.15,2.25,s*1.61],[3.28,2.52,s*1.865],.046,0x15253a);
      box(3.31,2.63,s*1.86,.25,.33,.124,0x182634);
      box(3.31,2.545,s*1.932,.25,.026,.016,0xff8824);
    }
    patch(3.36,0,1.38,.224,0x040a10,0,.061,3,.2);
    for(let j=0;j<20;j++) {
      const pt=(u,h)=>surface(3.36+h,(u-.5)*1.22,.08);
      const a=j/20,b=(j+1)/20;
      label(pt(a,.091),pt(b,.091),pt(b,-.091),pt(a,-.091),.004,.16,5,1,a,b);
    }
    patch(1.63,0,.462,.235,0xfffbf5);
    patch(1.714,0,.462,.071,0xff7418,0,.027);
    patch(1.546,0,.462,.071,0x008650,0,.027);
    patch(1.63,0,.065,.063,0x193b82,0,.032,0,.6);
    patch(.684,0,.966,.536,0x0b141e,0,.045,3,.39);
    box(-.105,.697,0,.34,.29,.57,0x29313c);
    box(-.291,.697,0,.097,.208,.378,0x090d18);
    const wheelRadius=.435;
    for(let car=0;car<3;car++) {
      const x=car*21.4;
      if(car) {
        box(x+10.5,2.46,0,21,3.1,3.18,white);
        box(x+10.5,4.063,0,21,.21,2.94,0xd5e4ec);
        box(x+10.5,1.05,0,21,.72,3.21,blue);
        box(x+10.5,1.275,0,21,.09,3.22,0xff6817);
        box(x-.2,2.35,0,.42,3.15,2.96,0x243952);
      }
      box(x+11.4,.703,0,19,.58,2.84,0x132139);
      box(x+11,.407,0,11,.376,2.41,0x212931);
      for (const s of [-1,1]) {
        const start=car?2.2:6.11, count=car?12:9;
        box(x+(start+18.82)/2,2.96,1.623*s,18.82-start,1.2,.045,0x081321);
        for(let j=0;j<count;j++) {
          const w=(18.82-start)/count, cx=x+start+(j+.5)*w;
          const glow=rand()>.17 ? .78+rand()*.21 : .23;
          box(cx,2.97,1.656*s,w-.126,.997,.033,0x415165);
          box(cx,2.97,1.68*s,w-.151,.967,.023,0xffffff,2,glow);
          box(cx,2.45,1.684*s,w-.128,.019,.041,0xa3b9ce);
        }
        for(const dx of [car?1.15:5.324,19.86]) {
          box(x+dx,2.574,s*1.63,1.28,2.733,.055,0x112440);
          box(x+dx,2.58,s*1.666,1.182,2.635,.037,blue);
          box(x+dx,2.97,s*1.688,.786,1.13,.032,0x08142a);
          box(x+dx,2.97,s*1.718,.702,1.013,.04,0xffffff,1);
          box(x+dx,1.18,s*1.701,1.32,.084,.182,0x242f3b);
          box(x+dx,.946,s*1.63,1.12,.048,.13,0x98a2aa);
          for (const side of [-1,1]) {
            rod([x+dx+side*.53,1.42,s*1.718],[x+dx+side*.53,2.35,s*1.718],.021,0xb6bcca);
          }
          box(x+dx,3.674,s*1.7,.299,.059,.039,0x101620);
          box(x+dx-.426,2.22,s*1.701,.056,.175,.04,steel);
        }
        box(x+11.96,1.608,s*1.62,13,.049,.033,blue);
        box(x+11.96,1.50,s*1.62,13,.022,.033,blue);
        const pt=(dx,y)=>[x+dx,y,s*1.644];
        if(s===1) {
          label(pt(9.92,2.118),pt(13.61,2.118),pt(13.61,1.843),pt(9.92,1.843),.178,.274);
          label(pt(6.345,2.153),pt(8.77,2.153),pt(8.77,1.886),pt(6.345,1.886),.284,.344);
        }
        for(let j=0;j<12;j++) box(x+14.02+.086*j,.967,s*1.574,.041,.27,.068,0x071729);
        for(const dx of [3.66,17.6]) {
          // Wheels turn around the axle, independent of the suspension.
          box(x+dx,.558,s*.759,3.32,.616,.32,0x17202a);
          for(const a of [-.94,.94]) {
            const hub=[x+dx+a,wheelRadius,s*1.021];
            hub.uv=hub.slice(0,2);
            function circle(n,r,z) {
              const angle=n*PI/16;
              const p=[hub[0]+r*cos(angle),hub[1]+r*sin(angle),hub[2]+z*s];
              p.uv=hub.uv;
              return p;
            }
            for(let k=0;k<32;k++) {
              tri(hub,circle(k,.39,0),circle(k+1,.39,0),rgb(0x222836,1,9));
              quad(circle(k,.39,0),circle(k+1,.39,0),circle(k+1,wheelRadius,0),circle(k,wheelRadius,0),rgb(0x707784,1,9));
              quad(circle(k,wheelRadius,0),circle(k+1,wheelRadius,0),circle(k+1,wheelRadius,-.211),circle(k,wheelRadius,-.211),rgb(0x343842,1,9));
              if(k%4===0) tri(circle(k,.219,.014),circle(k+1,.219,.014),circle(k,.305,.014),rgb(0x7a808d,1,9));
            }
            box(hub[0],wheelRadius,s*1.18,.379,.265,.31,0x313946);
            box(hub[0],wheelRadius,s*1.36,.228,.208,.05,0x676b71);
          }
          box(x+dx,.426,s*1.22,1.86,.118,.12,0x323943);
          for(let i=0;i<5;i++) box(x+dx,.51+i*.059,s*1.224,.381,.03,.265,0x67635c);
        }
      }
      for(const dx of [7.65,16]){
        box(x+dx,4.24,0,3.55,.15,2.14,0x9ba6b0);
        for(let k=0;k<12;k++) box(x+dx+k*.209-1.13,4.325,0,.124,.025,1.6,steel);
      }
      if(car===0) {
        for(const s of [-1,1]){
          const a=[x+11,4.26,s*.5], b=[x+9.6,4.99,s*.5], c=[x+11.83,5.66,s*.46];
          rod(a,b,.063,0x2b3941); rod(b,c,.044,0x1e2d38);
          rod([10.67,4.33,s*.5],[9.47,4.908,s*.5],.025,0x263640);
        }
        box(x+11.83,5.696,0,.19,.077,2.12,0x1e2832);
      }
      if(car===0) batch("coach");
    }

    // Mirror the leading coach at the end of the four-car set.
    const first=batches[1].first, end=batches[2].first;
    batch("tail");
    box(64,2.35,0,.42,3.15,2.96,0x243952);
    for(let j=first*12;j<end*12;j+=12) {
      const v=vertices.slice(j,j+12);
      v[0]=85.2-v[0]; v[7]*=-1;
      if(v[6]===9) v[10]=85.2-v[10];
      if(v[6]===4) { v[3]=1; v[4]=.083; v[5]=.045; }
      if(v[6]===5) v[10]=1-v[10];
      vertices.push(...v);
    }

    // Periods are integer multiples of the spacing of each object. All the
    // infrastructure is locked to the same odometer, including the power line.
    batch("fixed");
    // Subdivide long spans so the deck and the rails share the curve.
    function span(y,z,h,d,col,mat) {
      box(7.5,y,z,133,h,d,col,mat);
      for(let x=75.5;x<193;x+=3) box(x,y,z,3,h,d,col,mat);
    }
    span(-.86,0,.766,5.58,0x858e96,8);
    span(-1.48,0,.88,4.81,0x475a6d,8);
    span(-.38,0,.25,5.55,0x756e67,6);
    for(const s of [-1,1]) {
      span(-.265,s*2.67,.443,.235,0xb0b1ab,8);
      span(-.57,s*2.8,.135,.045,0x283846,8);
      span(-.763,s*2.81,.07,.046,0xf3b262,8);
      span(-.105,s*.874,.147,.058,0x574a46,6);
      span(-.03,s*.874,.054,.115,0xcbd3d7,7);
      span(-.184,s*.874,.031,.184,0x4a372f,6);
      for(const h of [.18,.48]) span(h,s*2.651,.034,.046,0x37434e,8);
    }
    rod([-55,5.755,0],[74,5.755,0],.018,0x302c2a);
    for(let x=74;x<194;x+=3) rod([x,5.755,0],[x+3,5.755,0],.018,0x302c2a);
    batch("track",2.44);
    for(let i=-42;i<120;i++) {
      const x=i*.61;
      box(x,-.232,0,.294,.084,2.884,i%4?0xb6aba0:0xa6998c,6);
      if(i>25) continue;
      for(const s of [-1,1]) {
        box(x,-.164,s*.874,.185,.066,.376,0x4c4441,6);
        box(x,-.134,s*1.005,.095,.11,.095,0x934b28,6);
      }
    }
    batch("track",2.4);
    for(let x=-28;x<150;x+=2.4) {
      for(const s of [-1,1]) {
        box(x,.22,s*2.652,.05,.617,.048,0x34404e,8);
        box(x,-.753,s*2.848,.062,1.064,.105,0x54575a,8);
      }
    }
    batch("track",16);
    for(let x=-45;x<155;x+=16) {
      box(x,-2,0,2.66,.48,5.28,0x87919c,8);
      box(x,-31,0,1.72,58,3.84,0x8e949c,8);
      box(x,-2.47,0,1.98,.57,3.97,0x485068,8);
    }
    batch("track",32);
    for(let x=-56;x<172;x+=32) {
      box(x,2.98,-2.33,.17,7.66,.19,0x4b5156,11);
      box(x,2.98,-2.213,.064,7.66,.047,0x989ba1,11);
      box(x,6.65,-1.1,.097,.11,3.16,0x33485a,11);
      rod([x,4.53,-2.33],[x,6.61,-.12],.047,steel);
      rod([x,5.73,0],[x,6.63,-1.82],.045,steel);
      for(let i=0;i<6;i++) box(x,5.63+i*.111,-2.31,.31,.066,.31,0x203445,11);
      const wire=t=>[x+32*t,6.66-2.52*t*(1-t),0];
      for(let j=0;j<12;j++){
        rod(wire(j/12),wire((j+1)/12),.013,0x42545d);
        if(j%3===0) rod(wire(j/12),[x+32*j/12,5.76,0],.012,0x657584);
      }
    }

    // Irregular stands of conifers below the viaduct. Each crown has its
    // own depth in the valley, so near and far trees pass at different rates.
    batch("forest",192);
    function tree(x,z,top,w) {
      const u=rand()<.5 ? 0 : .5;
      // The canopy planes face diagonally across the valley.
      const dx=w*.49, dz=w*.872, foot=top-3.6*w;
      label([x-dx,top,z-dz],[x+dx,top,z+dz],[x+dx,foot,z+dz],[x-dx,foot,z-dz],
        .350,.772,10,rand()*.56+.71,u+.003,u+.492);
    }
    for (let i=0;i<173;i++) {
      const x=rand()*192-43, z=-(rand()*39+8);
      tree(x,z,-4.56+rand()*3.7+1.67*sin(x*.41)+.067*Math.abs(z),rand()*3.2+2.6);
    }
    for(let i=0;i<95;i++) {
      const x=rand()*192-43;
      tree(x,9+rand()*10,-7.5+rand()*3.1+sin(x*.37),rand()*3.4+2.6);
    }
    // The distant slope behind the curve stays in world perspective.
    batch("hills");
    for(let i=0;i<140;i++){
      const x=110+rand()*57;
      tree(x,rand()*24+1,rand()*9-1,3+rand()*5);
    }
    batch("glare");
    for(const lamp of lamps) {
      const v=(x,y)=>Object.assign(lamp.slice(),{uv:[x,y]});
      quad(v(-1,-1),v(1,-1),v(1,1),v(-1,1),rgb(0xffffff,1,12));
    }
    for(const [i,b] of batches.entries()) b.count=(batches[i+1]?.first??vertices.length/12)-b.first;
    return { vertices:new Float32Array(vertices), batches };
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
    gl.bufferData(gl.ARRAY_BUFFER,mesh.vertices,gl.STATIC_DRAW);
    for(const [name,size,start] of [["point",3,0],["paint",3,3],["material",1,6],["normal",3,7],["texcoord",2,10]]) {
      const loc=gl.getAttribLocation(program,name);
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc,size,gl.FLOAT,false,48,start*4);
    }
    function texture(unit,name,image,mips) {
      gl.activeTexture(gl.TEXTURE0+unit);
      gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
      gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,image);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,mips?gl.LINEAR_MIPMAP_LINEAR:gl.LINEAR);
      if(mips) gl.generateMipmap(gl.TEXTURE_2D);
      gl.uniform1i(gl.getUniformLocation(program,name),unit);
    }
    texture(0,"landscape",valley,false);
    texture(1,"details",makeAtlas(),true);
    const uniforms=Object.fromEntries(["offset","bearing","tilt","aspect","distanceToCab","focal",
      "night","shift","wheel","time","yaw","pitch","lift","cab","run","grove"]
      .map(name=>[name,gl.getUniformLocation(program,name)]));
    const scalar=(name,value)=>gl.uniform1f(uniforms[name],value);
    gl.enable(gl.DEPTH_TEST);
    gl.blendFunc(gl.ONE,gl.ONE);
    return function draw() {
      const w=canvas.clientWidth, h=canvas.clientHeight;
      if(!w || !h || gl.isContextLost()) return;
      const scale=Math.min(devicePixelRatio,1.85,Math.sqrt(pixelBudget/(w*h)));
      const width=Math.round(w*scale), height=Math.round(h*scale);
      if(canvas.width!==width || canvas.height!==height) {
        canvas.width=width; canvas.height=height;
        gl.viewport(0,0,width,height);
      }
      gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
      const expanded=stage.classList.contains("expanded");
      const small=window.innerWidth<=760;
      const follow=!trackside;
      const anchor=expanded ? .34 : small ? .295 : .565;
      const angle=clamp(yaw+(follow ? .115*sin(time*.42) : 0),.08,1.49);
      const elevation=pitch+(follow ? .017*sin(time*.73) : 0);
      const dist=distance*(follow ? 1+.057*sin(time*.58) : 1);
      // The same metres per second drives the camera, wheels and reflected poles.
      const travel=time*14;
      // Ease the tracking camera in and out very slightly, without changing
      // the speed of the wheels relative to the track.
      const lead=1.08*sin(time*.69)*Math.min(distance/11,1);
      const run=follow ? travel+lead : 0;
      const cab=follow ? lead : 31-((time-passStart)*14)%136;
      gl.uniform2f(uniforms.offset,anchor*2-1,expanded ? -.016 : -.046);
      gl.uniform2f(uniforms.bearing,sin(angle),cos(angle));
      gl.uniform2f(uniforms.tilt,cos(elevation),sin(elevation));
      scalar("aspect",w/h); scalar("distanceToCab",dist);
      scalar("focal",Math.min(1.54,1.19*w/h));
      scalar("yaw",angle); scalar("pitch",elevation);
      scalar("night",document.documentElement.dataset.theme==="dark"?1:0);
      scalar("time",time); scalar("run",run%32); scalar("cab",cab);
      scalar("wheel",(travel/.435)%(2*PI));
      for (const b of mesh.batches) {
        const onTrain=["train","coach","tail","glare"].includes(b.type);

        scalar("lift",onTrain?1:0);
        scalar("grove",b.type==="forest"?1:0);
        scalar("shift",onTrain?cab:b.period?run%b.period:0);
        if(b.type==="glare") {
          if(cab < -5) continue;
          gl.enable(gl.BLEND);
          gl.depthMask(false);
        }
        gl.drawArrays(gl.TRIANGLES,b.first,b.count);
        if(b.type==="glare") {
          gl.disable(gl.BLEND);
          gl.depthMask(true);
        }
      }

    };
  }

  const home=[.625,.122,10.95];
  let [yaw,pitch,distance]=home;
  const reduced=matchMedia("(prefers-reduced-motion: reduce)");
  const play=stage.querySelector("[data-play]");
  const camera=stage.querySelector("[data-camera]");
  const valley=new Image(), fir=new Image();
  let draw,frame,drag,previous=0,time=0,passStart=0;
  let visible=false,paused=reduced.matches,trackside=false,dirty=true;
  let pixelBudget=1550000,slowFrames=0;

  function start() {
    if(draw || !valley.naturalWidth || !fir.naturalWidth || !fir.complete || !valley.complete || gl.isContextLost()) return;
    try {
      draw=renderer();
      // Direct train links can collapse the stage before the textures load.
      // Make the 3D launcher available even while the canvas is offscreen.
      stage.classList.add("ready");
      redraw();
    }
    catch(err) { stage.classList.remove("ready"); console.warn("RailPulse 3D unavailable",err); }
  }
  function schedule() {
    if(draw && visible && !document.hidden && !frame && !gl.isContextLost()) frame=requestAnimationFrame(tick);
  }
  function redraw() {
    dirty=true;
    schedule();
  }
  // Skip offscreen work and lower resolution on consistently slow devices.
  function tick(now) {
    frame=0;
    if(!visible || document.hidden || !draw) return;
    const dt=previous?(now-previous)/1000:0;
    if(!dirty && dt<.015) { schedule(); return; }
    previous=now;
    if(!paused) time+=Math.min(.085,dt);
    if(!dirty) slowFrames=dt>.039 ? slowFrames+1 : Math.max(0,slowFrames-1);
    if(pixelBudget>520000 && slowFrames>14) {
      pixelBudget=Math.round(pixelBudget*.75);
      slowFrames=0;
    }
    draw();
    dirty=false;
    if(!paused) schedule();
  }
  function setPlayback(stop) {
    paused=stop;
    previous=0;
    if(play) {
      play.title=paused?"Play train motion":"Pause train motion";
      play.setAttribute("aria-label",play.title);
      play.classList.toggle("paused",paused);
    }
    redraw();
  }
  function switchCamera() {
    trackside=!trackside;
    passStart=time-(paused ? 2 : 0);
    camera.title=trackside?"Follow train":"Watch from trackside";
    camera.setAttribute("aria-label",camera.title);
    camera.setAttribute("aria-pressed",String(trackside));
    if(trackside) [yaw,pitch,distance]=[.76,.079,13.6];
    else [yaw,pitch,distance]=home;
    redraw();
  }
  play?.addEventListener("click",()=>setPlayback(!paused));
  camera?.addEventListener("click",switchCamera);
  reduced.addEventListener("change",e=>setPlayback(e.matches));
  setPlayback(paused);
  document.addEventListener("visibilitychange",()=>{previous=0;redraw();});
  new IntersectionObserver(records=>{
    const record=records.at(-1);
    visible=record.isIntersecting && record.intersectionRatio>0;
    previous=0;
    redraw();
  }, {threshold:[0,.01]}).observe(canvas);
  function orbit(a,b) {
    yaw=clamp(a,.09,1.47);
    pitch=clamp(b,.018,.62);
    redraw();
  }
  function reset() {
    if(trackside) switchCamera();
    [yaw,pitch,distance]=home;
    time=0;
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
      case " ": setPlayback(!paused); break;
      case "Home": reset(); break;
      default: return;
    }
    e.preventDefault();
  });
  canvas.addEventListener("webglcontextlost",e=>{
    e.preventDefault();
    draw=null; previous=0;
    if(stage.classList.contains("expanded")) toggle();
    stage.classList.remove("ready");
  });
  canvas.addEventListener("webglcontextrestored",start);
  new ResizeObserver(redraw).observe(canvas);
  new MutationObserver(redraw).observe(document.documentElement,{attributeFilter:["data-theme"]});
  fir.onload=start;
  fir.src="/static/deodar.webp";
  valley.onload=start;
  valley.src="/static/valley.webp";
})();
