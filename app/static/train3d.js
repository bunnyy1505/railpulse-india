/*
 * RailPulse India — Studio-Grade WebGL 3D High-Speed EMU (Three.js)
 * Built with:
 *   - Procedural studio softbox environment map (PMREMGenerator) for real metal/glass reflections
 *   - Single cohesive swept aerodynamic lead-car profile (no glued primitive cone/sphere!)
 *   - Procedural canvas PBR textures (brushed aluminum hull, crushed granite ballast, concrete sleepers)
 *   - Real shadow-mapped railbed, catenary portals, subtle depth haze, and damped orbit parallax
 */
(() => {
  const CONTAINER_ID = "hero-3d-canvas";
  const STAGE_ID = "hero-stage";

  let scene = null;
  let camera = null;
  let renderer = null;
  let envRT = null;
  let animId = null;
  let trainGroup = null;
  let sleeperGroup = null;
  let poleGroup = null;
  let backdropLights = null;
  let windowMat = null;
  let bodyMat = null;
  let beamMesh = null;
  let keyLight = null;
  let fillLight = null;
  let rimLight = null;
  let hemiLight = null;
  let isDark = false;
  let pointerX = 0;
  let pointerY = 0;
  let currentCamX = 0;
  let currentCamY = 0;
  let lastTime = 0;
  let active = false;

  const REDUCED_MOTION =
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function makeBrushedMetalTexture() {
    const c = document.createElement("canvas");
    c.width = 512;
    c.height = 128;
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#e8edf2";
    ctx.fillRect(0, 0, c.width, c.height);
    for (let y = 0; y < c.height; y++) {
      const shade = 224 + Math.floor(Math.sin(y * 1.9) * 8 + (Math.random() - 0.5) * 10);
      ctx.fillStyle = `rgb(${shade},${shade + 2},${shade + 5})`;
      ctx.fillRect(0, y, c.width, 1);
    }
    // Fine panel seam lines
    ctx.fillStyle = "rgba(100,116,139,0.22)";
    for (const x of [128, 256, 384]) {
      ctx.fillRect(x, 0, 1, c.height);
    }
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(2, 1);
    return tex;
  }

  function makeBallastTexture(dark) {
    const c = document.createElement("canvas");
    c.width = 512;
    c.height = 512;
    const ctx = c.getContext("2d");
    ctx.fillStyle = dark ? "#121824" : "#b8c0c9";
    ctx.fillRect(0, 0, c.width, c.height);
    for (let i = 0; i < 6500; i++) {
      const x = Math.random() * c.width;
      const y = Math.random() * c.height;
      const sz = 1 + Math.random() * 2.6;
      const base = dark ? 18 + Math.floor(Math.random() * 26) : 138 + Math.floor(Math.random() * 64);
      ctx.fillStyle = `rgb(${base},${base + 2},${base + 6})`;
      ctx.fillRect(x, y, sz, sz);
    }
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(16, 4);
    return tex;
  }

  function makeStudioEnv(dark) {
    // Procedural studio softbox sky dome for glossy metal & tinted glass reflections
    const c = document.createElement("canvas");
    c.width = 512;
    c.height = 256;
    const ctx = c.getContext("2d");
    const grad = ctx.createLinearGradient(0, 0, 0, c.height);
    if (dark) {
      grad.addColorStop(0.0, "#0b1325");
      grad.addColorStop(0.35, "#1f3252");
      grad.addColorStop(0.5, "#384b66");
      grad.addColorStop(0.54, "#0d1422");
      grad.addColorStop(1.0, "#040812");
    } else {
      grad.addColorStop(0.0, "#dbe7f5");
      grad.addColorStop(0.38, "#f8fafc");
      grad.addColorStop(0.5, "#ffffff");
      grad.addColorStop(0.55, "#8fa1b5");
      grad.addColorStop(1.0, "#5c6b7f");
    }
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, c.width, c.height);

    // Overhead crisp softbox light strips (creates authentic automotive/rail reflections)
    ctx.fillStyle = dark ? "rgba(219,234,254,0.85)" : "rgba(255,255,255,0.98)";
    ctx.fillRect(40, 28, 190, 24);
    ctx.fillRect(280, 34, 170, 18);
    ctx.fillStyle = dark ? "rgba(249,115,22,0.75)" : "rgba(255,244,230,0.65)";
    ctx.fillRect(10, 110, 492, 10);

    const tex = new THREE.CanvasTexture(c);
    tex.mapping = THREE.EquirectangularReflectionMapping;
    const pmrem = new THREE.PMREMGenerator(renderer);
    pmrem.compileEquirectangularShader();
    const rt = pmrem.fromEquirectangular(tex);
    tex.dispose();
    pmrem.dispose();
    return rt;
  }

  function themePalette(dark) {
    return dark
      ? {
          bg: 0x060b14,
          fog: 0x060b14,
          hemiSky: 0x6282b8,
          hemiGround: 0x080d18,
          hemiInt: 0.45,
          keyColor: 0xe2eeff,
          keyInt: 1.5,
          fillColor: 0x3b82f6,
          fillInt: 0.45,
          rimColor: 0xf97316,
          rimInt: 1.9,
          body: 0xd2dae4,
          winEmissive: 0xf4c475,
          winEmissiveInt: 0.32,
          beamOpacity: 0.16,
          sleeper: 0x1b2538,
        }
      : {
          bg: 0xdfe6ee,
          fog: 0xdfe6ee,
          hemiSky: 0xffffff,
          hemiGround: 0x7b899b,
          hemiInt: 0.8,
          keyColor: 0xfffaf2,
          keyInt: 2.0,
          fillColor: 0xcbdcf0,
          fillInt: 0.65,
          rimColor: 0x94a3b8,
          rimInt: 0.9,
          body: 0xeff2f6,
          winEmissive: 0x000000,
          winEmissiveInt: 0.0,
          beamOpacity: 0.04,
          sleeper: 0x8994a2,
        };
  }

  function applyTheme(dark) {
    isDark = !!dark;
    if (!scene || !renderer) return;
    if (envRT) envRT.dispose();
    envRT = makeStudioEnv(isDark);
    scene.environment = envRT.texture;

    const p = themePalette(isDark);
    scene.background = new THREE.Color(p.bg);
    scene.fog = new THREE.Fog(p.fog, 14, 42);
    if (hemiLight) {
      hemiLight.color.setHex(p.hemiSky);
      hemiLight.groundColor.setHex(p.hemiGround);
      hemiLight.intensity = p.hemiInt;
    }
    if (keyLight) {
      keyLight.color.setHex(p.keyColor);
      keyLight.intensity = p.keyInt;
    }
    if (fillLight) {
      fillLight.color.setHex(p.fillColor);
      fillLight.intensity = p.fillInt;
    }
    if (rimLight) {
      rimLight.color.setHex(p.rimColor);
      rimLight.intensity = p.rimInt;
    }
    if (bodyMat) bodyMat.color.setHex(p.body);
    if (windowMat) {
      windowMat.emissive.setHex(p.winEmissive);
      windowMat.emissiveIntensity = p.winEmissiveInt;
    }
    if (beamMesh && beamMesh.material) beamMesh.material.opacity = p.beamOpacity;
    if (scene.userData.ballastMat) {
      if (scene.userData.ballastMat.map) scene.userData.ballastMat.map.dispose();
      scene.userData.ballastMat.map = makeBallastTexture(isDark);
      scene.userData.ballastMat.needsUpdate = true;
    }
    if (scene.userData.sleeperMat) scene.userData.sleeperMat.color.setHex(p.sleeper);
    if (backdropLights) backdropLights.visible = isDark;
  }

  function buildBogie(xPos, mats) {
    const bogie = new THREE.Group();
    const beam = new THREE.Mesh(new THREE.BoxGeometry(1.75, 0.16, 1.38), mats.undercarriage);
    beam.position.set(0, 0.3, 0);
    bogie.add(beam);

    // Secondary coil springs (fine mechanical realism)
    const springGeo = new THREE.CylinderGeometry(0.11, 0.11, 0.18, 12);
    for (const sz of [-0.58, 0.58]) {
      const sp = new THREE.Mesh(springGeo, mats.steelDark);
      sp.position.set(0, 0.42, sz);
      bogie.add(sp);
    }

    const wheelGeo = new THREE.CylinderGeometry(0.245, 0.245, 0.11, 24);
    wheelGeo.rotateX(Math.PI / 2);
    const hubGeo = new THREE.CylinderGeometry(0.12, 0.12, 0.13, 16);
    hubGeo.rotateX(Math.PI / 2);

    for (const wx of [-0.62, 0.62]) {
      const axle = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.055, 1.48, 10), mats.undercarriage);
      axle.rotation.x = Math.PI / 2;
      axle.position.set(wx, 0.245, 0);
      bogie.add(axle);

      for (const wz of [-0.67, 0.67]) {
        const w = new THREE.Mesh(wheelGeo, mats.wheel);
        w.position.set(wx, 0.245, wz);
        bogie.add(w);
        const h = new THREE.Mesh(hubGeo, mats.steelMid);
        h.position.set(wx, 0.245, wz);
        bogie.add(h);
      }
    }
    bogie.position.x = xPos;
    return bogie;
  }

  function buildAeroLeadCar(mats) {
    // Cohesive swept side-profile extrusion (Vande Bharat / Velaro / Shinkansen silhouette)
    const g = new THREE.Group();
    const s = new THREE.Shape();
    s.moveTo(-4.4, 0.44); // rear lower edge
    s.lineTo(3.45, 0.44); // lower splitter approach
    s.quadraticCurveTo(4.02, 0.46, 4.18, 0.62); // front aerodynamic lip
    s.bezierCurveTo(4.26, 0.78, 3.85, 1.06, 3.15, 1.24); // nose rake
    s.bezierCurveTo(2.45, 1.46, 1.82, 1.86, 1.15, 2.01); // swept cockpit windshield slope
    s.quadraticCurveTo(0.85, 2.06, 0.45, 2.06); // smooth crown transition
    s.lineTo(-4.4, 2.06); // flush roof line
    s.closePath();

    const width = 1.62;
    const geo = new THREE.ExtrudeGeometry(s, {
      depth: width,
      bevelEnabled: true,
      bevelThickness: 0.14,
      bevelSize: 0.08,
      bevelSegments: 5,
      curveSegments: 24,
    });
    geo.translate(0, 0, -width / 2);

    const hull = new THREE.Mesh(geo, mats.body);
    hull.castShadow = true;
    hull.receiveShadow = true;
    g.add(hull);

    // Flush continuous dark smoked glass window strip
    const sideGlass = new THREE.Mesh(new THREE.BoxGeometry(5.35, 0.42, 1.915), mats.window);
    sideGlass.position.set(-1.68, 1.48, 0);
    g.add(sideGlass);

    // Precision black anodized window mullions
    const mullionGeo = new THREE.BoxGeometry(0.08, 0.425, 1.935);
    for (let x = -4.0; x <= 0.8; x += 0.95) {
      const m = new THREE.Mesh(mullionGeo, mats.blackTrim);
      m.position.set(x, 1.48, 0);
      g.add(m);
    }

    // Swept flush smoked cockpit canopy glazing
    const canopyShape = new THREE.Shape();
    canopyShape.moveTo(1.22, 1.46);
    canopyShape.lineTo(3.15, 1.27);
    canopyShape.bezierCurveTo(2.48, 1.48, 1.86, 1.84, 1.22, 1.96);
    canopyShape.closePath();
    const canopyGeo = new THREE.ExtrudeGeometry(canopyShape, {
      depth: 1.5,
      bevelEnabled: true,
      bevelThickness: 0.06,
      bevelSize: 0.02,
      bevelSegments: 3,
      curveSegments: 16,
    });
    canopyGeo.translate(0, 0, -0.75);
    const canopy = new THREE.Mesh(canopyGeo, mats.cockpit);
    canopy.position.set(0.05, 0.01, 0);
    g.add(canopy);

    // Razor-thin metallic burnt-orange livery accent & deep slate lower pin-stripe
    const stripe = new THREE.Mesh(new THREE.BoxGeometry(7.2, 0.075, 1.92), mats.accent);
    stripe.position.set(-0.78, 1.07, 0);
    g.add(stripe);

    const noseStripe = new THREE.Mesh(new THREE.BoxGeometry(1.42, 0.065, 1.68), mats.accent);
    noseStripe.rotation.z = -0.22;
    noseStripe.position.set(3.15, 0.92, 0);
    g.add(noseStripe);

    const skirt = new THREE.Mesh(new THREE.BoxGeometry(7.6, 0.24, 1.8), mats.undercarriage);
    skirt.position.set(-0.55, 0.44, 0);
    g.add(skirt);

    // Recessed nose coupler hatch + splitter grill
    const grill = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.16, 0.72), mats.blackTrim);
    grill.position.set(4.14, 0.61, 0);
    g.add(grill);

    // Crisp recessed dual LED headlamp blades
    const ledGeo = new THREE.BoxGeometry(0.32, 0.055, 0.22);
    for (const lz of [-0.52, 0.52]) {
      const lamp = new THREE.Mesh(ledGeo, mats.headlight);
      lamp.rotation.z = -0.26;
      lamp.position.set(3.86, 0.85, lz);
      g.add(lamp);
    }

    // Subtle volumetric headlamp beam (visible primarily at night)
    const beamGeo = new THREE.ConeGeometry(1.65, 7.2, 24, 1, true);
    beamGeo.rotateZ(Math.PI / 2);
    const beamMat = new THREE.MeshBasicMaterial({
      color: 0xeef6ff,
      transparent: true,
      opacity: isDark ? 0.16 : 0.04,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    beamMesh = new THREE.Mesh(beamGeo, beamMat);
    beamMesh.position.set(7.45, 0.76, 0);
    g.add(beamMesh);

    // Flush roof shroud fairing
    const hvac = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.12, 1.18), mats.steelMid);
    hvac.position.set(-2.3, 2.18, 0);
    g.add(hvac);

    // Mechanical bogies
    g.add(buildBogie(-2.95, mats));
    g.add(buildBogie(1.75, mats));

    return g;
  }

  function buildPassengerCar(length, mats, withPantograph) {
    const g = new THREE.Group();
    const s = new THREE.Shape();
    const hl = length / 2;
    s.moveTo(-hl, 0.44);
    s.lineTo(hl, 0.44);
    s.lineTo(hl, 2.06);
    s.lineTo(-hl, 2.06);
    s.closePath();

    const width = 1.62;
    const geo = new THREE.ExtrudeGeometry(s, {
      depth: width,
      bevelEnabled: true,
      bevelThickness: 0.14,
      bevelSize: 0.08,
      bevelSegments: 5,
    });
    geo.translate(0, 0, -width / 2);
    const hull = new THREE.Mesh(geo, mats.body);
    hull.castShadow = true;
    hull.receiveShadow = true;
    g.add(hull);

    // Continuous dark glass window ribbon
    const glass = new THREE.Mesh(new THREE.BoxGeometry(length - 0.18, 0.42, 1.915), mats.window);
    glass.position.set(0, 1.48, 0);
    g.add(glass);

    const mullionGeo = new THREE.BoxGeometry(0.08, 0.425, 1.935);
    for (let x = -hl + 0.55; x <= hl - 0.55; x += 0.98) {
      const m = new THREE.Mesh(mullionGeo, mats.blackTrim);
      m.position.set(x, 1.48, 0);
      g.add(m);
    }

    const stripe = new THREE.Mesh(new THREE.BoxGeometry(length + 0.1, 0.075, 1.92), mats.accent);
    stripe.position.set(0, 1.07, 0);
    g.add(stripe);

    const skirt = new THREE.Mesh(new THREE.BoxGeometry(length - 0.1, 0.24, 1.8), mats.undercarriage);
    skirt.position.set(0, 0.44, 0);
    g.add(skirt);

    // Sleek recessed roof equipment fairings
    for (const hx of [-length * 0.26, length * 0.26]) {
      const pod = new THREE.Mesh(new THREE.BoxGeometry(1.7, 0.11, 1.15), mats.steelMid);
      pod.position.set(hx, 2.18, 0);
      g.add(pod);
    }

    if (withPantograph) {
      const panto = new THREE.Group();
      panto.add(new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.08, 0.9), mats.blackTrim));
      const arm1 = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, 1.18, 8), mats.steelBright);
      arm1.rotation.z = -0.82;
      arm1.position.set(-0.22, 0.42, 0);
      panto.add(arm1);
      const arm2 = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, 1.18, 8), mats.steelBright);
      arm2.rotation.z = 0.78;
      arm2.position.set(-0.18, 1.05, 0);
      panto.add(arm2);
      const shoe = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.04, 1.24), mats.blackTrim);
      shoe.position.set(0.24, 1.42, 0);
      panto.add(shoe);
      panto.position.set(0, 2.24, 0);
      g.add(panto);
    }

    g.add(buildBogie(-hl + 1.2, mats));
    g.add(buildBogie(hl - 1.2, mats));
    return g;
  }

  function init() {
    const host = document.getElementById(CONTAINER_ID);
    if (!host || typeof window.THREE === "undefined") return;

    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    } catch {
      return;
    }

    const width = Math.max(320, host.clientWidth || 900);
    const height = Math.max(190, host.clientHeight || 280);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.04;
    host.replaceChildren(renderer.domElement);

    scene = new THREE.Scene();
    isDark = document.documentElement.getAttribute("data-theme") === "dark";

    // Heroic low 3/4 industrial-design camera framing
    camera = new THREE.PerspectiveCamera(29, width / height, 0.1, 100);
    camera.position.set(9.2, 2.15, 6.1);
    camera.lookAt(0.4, 1.08, 0);

    // 3-point studio lighting + hemisphere bounce
    hemiLight = new THREE.HemisphereLight(0xffffff, 0x7b899b, 0.8);
    scene.add(hemiLight);

    keyLight = new THREE.DirectionalLight(0xfffaf2, 2.0);
    keyLight.position.set(12, 13, 9);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(1024, 1024);
    keyLight.shadow.camera.near = 2;
    keyLight.shadow.camera.far = 42;
    keyLight.shadow.camera.left = -16;
    keyLight.shadow.camera.right = 12;
    keyLight.shadow.camera.top = 8;
    keyLight.shadow.camera.bottom = -4;
    keyLight.shadow.bias = -0.0005;
    scene.add(keyLight);

    fillLight = new THREE.DirectionalLight(0xcbdcf0, 0.65);
    fillLight.position.set(-8, 4, 10);
    scene.add(fillLight);

    rimLight = new THREE.DirectionalLight(0x94a3b8, 0.9);
    rimLight.position.set(-10, 6, -8);
    scene.add(rimLight);

    const metalTex = makeBrushedMetalTexture();
    bodyMat = new THREE.MeshStandardMaterial({
      color: 0xeff2f6,
      map: metalTex,
      metalness: 0.62,
      roughness: 0.24,
    });
    windowMat = new THREE.MeshStandardMaterial({
      color: 0x0a101d,
      metalness: 0.95,
      roughness: 0.08,
      emissive: 0x000000,
      emissiveIntensity: 0,
    });
    const mats = {
      body: bodyMat,
      window: windowMat,
      cockpit: new THREE.MeshStandardMaterial({ color: 0x050911, metalness: 0.98, roughness: 0.05 }),
      accent: new THREE.MeshStandardMaterial({ color: 0xd94f14, metalness: 0.45, roughness: 0.26 }),
      blackTrim: new THREE.MeshStandardMaterial({ color: 0x0f172a, metalness: 0.55, roughness: 0.35 }),
      undercarriage: new THREE.MeshStandardMaterial({ color: 0x1e2530, metalness: 0.5, roughness: 0.55 }),
      steelDark: new THREE.MeshStandardMaterial({ color: 0x2d3748, metalness: 0.72, roughness: 0.38 }),
      steelMid: new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.78, roughness: 0.32 }),
      steelBright: new THREE.MeshStandardMaterial({ color: 0xdce3ec, metalness: 0.96, roughness: 0.14 }),
      wheel: new THREE.MeshStandardMaterial({ color: 0x3b4453, metalness: 0.88, roughness: 0.24 }),
      headlight: new THREE.MeshBasicMaterial({ color: 0xf8fbff }),
    };

    // Procedural crushed granite ballast bed
    const ballastMat = new THREE.MeshStandardMaterial({
      map: makeBallastTexture(isDark),
      roughness: 0.95,
      metalness: 0.04,
    });
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(90, 24), ballastMat);
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.04;
    ground.receiveShadow = true;
    scene.add(ground);
    scene.userData.ballastMat = ballastMat;

    // Beveled concrete sleepers
    const sleeperMat = new THREE.MeshStandardMaterial({ color: 0x8994a2, roughness: 0.9, metalness: 0.06 });
    scene.userData.sleeperMat = sleeperMat;
    sleeperGroup = new THREE.Group();
    const sGeo = new THREE.BoxGeometry(0.24, 0.09, 2.25);
    for (let i = -30; i <= 30; i++) {
      const sl = new THREE.Mesh(sGeo, sleeperMat);
      sl.position.set(i * 0.74, -0.01, 0);
      sl.receiveShadow = true;
      sleeperGroup.add(sl);
    }
    scene.add(sleeperGroup);

    // Steel rails (head + web for glinting light catch)
    for (const rz of [-0.67, 0.67]) {
      const railHead = new THREE.Mesh(new THREE.BoxGeometry(90, 0.06, 0.075), mats.steelBright);
      railHead.position.set(0, 0.065, rz);
      scene.add(railHead);
      const railWeb = new THREE.Mesh(new THREE.BoxGeometry(90, 0.055, 0.04), mats.steelDark);
      railWeb.position.set(0, 0.02, rz);
      scene.add(railWeb);
    }

    // Electrified overhead catenary wire & galvanized portal gantries
    const catWire = new THREE.Mesh(new THREE.CylinderGeometry(0.01, 0.01, 90, 8), mats.blackTrim);
    catWire.rotation.z = Math.PI / 2;
    catWire.position.set(0, 3.66, 0);
    scene.add(catWire);

    poleGroup = new THREE.Group();
    for (let i = -3; i <= 3; i++) {
      const mast = new THREE.Group();
      const post = new THREE.Mesh(new THREE.BoxGeometry(0.14, 4.6, 0.14), mats.steelMid);
      post.position.set(0, 2.2, -2.35);
      mast.add(post);
      const boom = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.09, 2.7), mats.steelMid);
      boom.position.set(0, 3.78, -1.0);
      mast.add(boom);
      const hanger = new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.014, 0.2, 6), mats.blackTrim);
      hanger.position.set(0, 3.7, 0);
      mast.add(hanger);
      mast.position.x = i * 10;
      poleGroup.add(mast);
    }
    scene.add(poleGroup);

    // Subtle distant bokeh signal lights for Night Express depth
    backdropLights = new THREE.Group();
    const glowMatG = new THREE.MeshBasicMaterial({ color: 0x34d399 });
    const glowMatA = new THREE.MeshBasicMaterial({ color: 0xf59e0b });
    for (let i = -5; i <= 5; i++) {
      const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.09, 8, 8), i % 2 === 0 ? glowMatG : glowMatA);
      bulb.position.set(i * 5.2, 2.1 + (i % 3) * 0.25, -10.5);
      backdropLights.add(bulb);
    }
    scene.add(backdropLights);

    // Assemble sleek coupled trainset
    trainGroup = new THREE.Group();
    const lead = buildAeroLeadCar(mats);
    trainGroup.add(lead);

    const gangway1 = new THREE.Mesh(new THREE.BoxGeometry(0.55, 1.56, 1.66), mats.blackTrim);
    gangway1.position.set(-4.58, 1.24, 0);
    trainGroup.add(gangway1);

    const coach2 = buildPassengerCar(7.8, mats, true);
    coach2.position.x = -8.65;
    trainGroup.add(coach2);

    const gangway2 = new THREE.Mesh(new THREE.BoxGeometry(0.55, 1.56, 1.66), mats.blackTrim);
    gangway2.position.set(-12.73, 1.24, 0);
    trainGroup.add(gangway2);

    const coach3 = buildPassengerCar(7.8, mats, false);
    coach3.position.x = -16.82;
    trainGroup.add(coach3);

    scene.add(trainGroup);

    applyTheme(isDark);
    bindEvents(host);
    active = true;
    lastTime = performance.now();
    renderFrame(lastTime);
  }

  function bindEvents(host) {
    window.addEventListener("resize", () => {
      if (!renderer || !camera) return;
      const w = Math.max(320, host.clientWidth || 900);
      const h = Math.max(190, host.clientHeight || 280);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });

    host.addEventListener("pointermove", (e) => {
      const rect = host.getBoundingClientRect();
      pointerX = ((e.clientX - rect.left) / rect.width - 0.5) * 1.4;
      pointerY = ((e.clientY - rect.top) / rect.height - 0.5) * 0.45;
    });

    host.addEventListener("pointerleave", () => {
      pointerX = 0;
      pointerY = 0;
    });

    const observer = new MutationObserver(() => {
      const darkNow = document.documentElement.getAttribute("data-theme") === "dark";
      if (darkNow !== isDark) applyTheme(darkNow);
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible" && active && !animId) {
        lastTime = performance.now();
        animId = requestAnimationFrame(renderFrame);
      }
    });
  }

  function renderFrame(now) {
    if (!renderer || !scene || !camera) return;
    const stage = document.getElementById(STAGE_ID);
    const hiddenStage = stage && stage.classList.contains("compact");
    if (document.visibilityState !== "visible" || hiddenStage) {
      animId = null;
      return;
    }

    const dt = Math.min(0.05, (now - lastTime) / 1000);
    lastTime = now;

    if (!REDUCED_MOTION) {
      sleeperGroup.position.x -= dt * 9.5;
      if (sleeperGroup.position.x <= -0.74) sleeperGroup.position.x += 0.74;

      poleGroup.position.x -= dt * 9.5;
      if (poleGroup.position.x <= -10) poleGroup.position.x += 10;

      if (backdropLights && backdropLights.visible) {
        backdropLights.position.x -= dt * 1.6;
        if (backdropLights.position.x <= -5.2) backdropLights.position.x += 5.2;
      }

      // Micro rail-joint suspension vibration (realistic, not bouncy!)
      trainGroup.position.y = Math.sin(now * 0.008) * 0.006;
    }

    currentCamX += (pointerX - currentCamX) * 0.05;
    currentCamY += (pointerY - currentCamY) * 0.05;
    camera.position.set(9.2 + currentCamX * 1.35, 2.15 - currentCamY * 0.45, 6.1 - Math.abs(currentCamX) * 0.35);
    camera.lookAt(0.4, 1.08, 0);

    renderer.render(scene, camera);
    animId = requestAnimationFrame(renderFrame);
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (typeof window.THREE !== "undefined") {
      init();
    } else {
      window.addEventListener("load", init, { once: true });
    }
  });
})();
