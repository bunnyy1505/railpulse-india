/*
 * RailPulse India — Procedural WebGL 3D High-Speed Express Scene (Three.js)
 * Renders an aerodynamic Vande Bharat-inspired EMU trainset on an electrified
 * ballast-and-sleeper double-rail track with studio key/rim lighting.
 * Gracefully degrades if WebGL or the CDN bundle is unavailable.
 */
(() => {
  const CONTAINER_ID = "hero-3d-canvas";
  const STAGE_ID = "hero-stage";

  let scene = null;
  let camera = null;
  let renderer = null;
  let animId = null;
  let trainGroup = null;
  let sleeperGroup = null;
  let poleGroup = null;
  let headlightL = null;
  let headlightR = null;
  let beamMesh = null;
  let windowMat = null;
  let bodyMat = null;
  let hemiLight = null;
  let keyLight = null;
  let rimLight = null;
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

  function themePalette(dark) {
    return dark
      ? {
          bg: 0x070d19,
          fog: 0x070d19,
          hemiSky: 0x4f6d9e,
          hemiGround: 0x090f1d,
          hemiInt: 0.75,
          keyColor: 0xdbeafe,
          keyInt: 1.55,
          rimColor: 0xf97316,
          rimInt: 1.65,
          body: 0xdce4ee,
          winEmissive: 0xf5c878,
          winEmissiveInt: 0.42,
          beamOpacity: 0.22,
          ballast: 0x111a2c,
          sleeper: 0x1f2b42,
        }
      : {
          bg: 0xe6edf5,
          fog: 0xe6edf5,
          hemiSky: 0xffffff,
          hemiGround: 0x8ea0b8,
          hemiInt: 1.15,
          keyColor: 0xfff8ef,
          keyInt: 2.1,
          rimColor: 0x0d9488,
          rimInt: 0.75,
          body: 0xf2f5f9,
          winEmissive: 0x000000,
          winEmissiveInt: 0.0,
          beamOpacity: 0.06,
          ballast: 0xc8d2de,
          sleeper: 0x9aa6b8,
        };
  }

  function applyTheme(dark) {
    isDark = !!dark;
    if (!scene) return;
    const p = themePalette(isDark);
    scene.background = new THREE.Color(p.bg);
    scene.fog = new THREE.Fog(p.fog, 14, 38);
    if (hemiLight) {
      hemiLight.color.setHex(p.hemiSky);
      hemiLight.groundColor.setHex(p.hemiGround);
      hemiLight.intensity = p.hemiInt;
    }
    if (keyLight) {
      keyLight.color.setHex(p.keyColor);
      keyLight.intensity = p.keyInt;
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
    if (beamMesh && beamMesh.material) {
      beamMesh.material.opacity = p.beamOpacity;
    }
    if (scene.userData.ballastMat) scene.userData.ballastMat.color.setHex(p.ballast);
    if (scene.userData.sleeperMat) scene.userData.sleeperMat.color.setHex(p.sleeper);
  }

  function buildBogie(xPos, steelDark, wheelMat) {
    const bogie = new THREE.Group();
    const frame = new THREE.Mesh(new THREE.BoxGeometry(1.7, 0.2, 1.42), steelDark);
    frame.position.set(0, 0.34, 0);
    bogie.add(frame);

    const wheelGeo = new THREE.CylinderGeometry(0.26, 0.26, 0.14, 20);
    wheelGeo.rotateX(Math.PI / 2);
    for (const wx of [-0.56, 0.56]) {
      for (const wz of [-0.66, 0.66]) {
        const w = new THREE.Mesh(wheelGeo, wheelMat);
        w.position.set(wx, 0.26, wz);
        bogie.add(w);
      }
    }
    bogie.position.x = xPos;
    return bogie;
  }

  function buildCoach(length, mats) {
    const g = new THREE.Group();

    // Main brushed aerodynamic shell (extruded chamfered profile along X)
    const shape = new THREE.Shape();
    const hw = 0.86;
    const h0 = 0.48;
    const h1 = 1.98;
    shape.moveTo(-hw + 0.14, h0);
    shape.lineTo(hw - 0.14, h0);
    shape.quadraticCurveTo(hw, h0 + 0.08, hw, h0 + 0.24);
    shape.lineTo(hw, h1 - 0.26);
    shape.quadraticCurveTo(hw, h1, hw - 0.28, h1 + 0.06);
    shape.quadraticCurveTo(0, h1 + 0.16, -hw + 0.28, h1 + 0.06);
    shape.quadraticCurveTo(-hw, h1, -hw, h1 - 0.26);
    shape.lineTo(-hw, h0 + 0.24);
    shape.quadraticCurveTo(-hw, h0 + 0.08, -hw + 0.14, h0);

    const bodyGeo = new THREE.ExtrudeGeometry(shape, {
      depth: length,
      bevelEnabled: true,
      bevelThickness: 0.03,
      bevelSize: 0.02,
      bevelSegments: 2,
      curveSegments: 10,
    });
    bodyGeo.rotateY(Math.PI / 2);
    bodyGeo.translate(-length / 2, 0, 0);
    const body = new THREE.Mesh(bodyGeo, mats.body);
    body.castShadow = true;
    g.add(body);

    // Continuous dark tinted glass ribbon on both sides
    const glassGeo = new THREE.BoxGeometry(length - 0.3, 0.44, 1.76);
    const glass = new THREE.Mesh(glassGeo, mats.window);
    glass.position.set(0, 1.44, 0);
    g.add(glass);

    // Crisp metallic window pillars for realistic EMU rhythm
    const pillarGeo = new THREE.BoxGeometry(0.11, 0.45, 1.79);
    const pillarCount = Math.floor(length / 1.15);
    for (let i = 0; i <= pillarCount; i++) {
      const px = -length / 2 + 0.45 + i * ((length - 0.9) / Math.max(1, pillarCount));
      const p = new THREE.Mesh(pillarGeo, mats.darkTrim);
      p.position.set(px, 1.44, 0);
      g.add(p);
    }

    // Crisp saffron racing stripe & lower gunmetal skirt stripe
    const stripeGeo = new THREE.BoxGeometry(length - 0.02, 0.12, 1.78);
    const stripe = new THREE.Mesh(stripeGeo, mats.saffron);
    stripe.position.set(0, 1.07, 0);
    g.add(stripe);

    const tealGeo = new THREE.BoxGeometry(length - 0.02, 0.055, 1.77);
    const teal = new THREE.Mesh(tealGeo, mats.teal);
    teal.position.set(0, 0.95, 0);
    g.add(teal);

    // Underbody aerodynamic fairing
    const skirtGeo = new THREE.BoxGeometry(length - 0.2, 0.28, 1.56);
    const skirt = new THREE.Mesh(skirtGeo, mats.darkTrim);
    skirt.position.set(0, 0.42, 0);
    g.add(skirt);

    // Recessed roof HVAC pods
    const hvacGeo = new THREE.BoxGeometry(1.4, 0.14, 1.02);
    for (const hx of [-length * 0.26, length * 0.26]) {
      const pod = new THREE.Mesh(hvacGeo, mats.steelMid);
      pod.position.set(hx, 2.16, 0);
      g.add(pod);
    }

    // Inter-coach bogies
    g.add(buildBogie(-length * 0.34, mats.darkTrim, mats.wheel));
    g.add(buildBogie(length * 0.34, mats.darkTrim, mats.wheel));

    return g;
  }

  function buildAeroNose(mats) {
    const nose = new THREE.Group();

    // Sculpted tapered nose cone via stacked smoothly scaled cross-sections (lathe-like)
    const points = [
      new THREE.Vector2(0.02, 0.0),
      new THREE.Vector2(0.28, 0.12),
      new THREE.Vector2(0.52, 0.38),
      new THREE.Vector2(0.72, 0.78),
      new THREE.Vector2(0.84, 1.32),
      new THREE.Vector2(0.89, 2.05),
      new THREE.Vector2(0.89, 2.65),
    ];
    const noseGeo = new THREE.LatheGeometry(points, 28);
    // Flatten bottom & orient forward along +X
    noseGeo.scale(1.0, 1.0, 0.9);
    noseGeo.rotateZ(Math.PI / 2);
    const cone = new THREE.Mesh(noseGeo, mats.body);
    cone.scale.set(1.05, 0.96, 1.0);
    cone.position.set(2.5, 1.24, 0);
    nose.add(cone);

    // Saffron aerodynamic nose blade
    const bladeGeo = new THREE.BoxGeometry(1.85, 0.14, 1.48);
    const blade = new THREE.Mesh(bladeGeo, mats.saffron);
    blade.rotation.z = -0.14;
    blade.position.set(1.25, 0.98, 0);
    nose.add(blade);

    // Smoked wraparound cockpit windshield
    const shieldGeo = new THREE.SphereGeometry(0.76, 24, 16, 0, Math.PI, 0.25, 0.85);
    const shield = new THREE.Mesh(shieldGeo, mats.cockpit);
    shield.scale.set(1.45, 0.82, 0.94);
    shield.rotation.z = -0.35;
    shield.position.set(1.05, 1.56, 0);
    nose.add(shield);

    // Twin precision LED headlight pods
    const ledGeo = new THREE.BoxGeometry(0.18, 0.12, 0.26);
    headlightL = new THREE.Mesh(ledGeo, mats.headlight);
    headlightL.position.set(2.18, 0.88, 0.44);
    nose.add(headlightL);

    headlightR = new THREE.Mesh(ledGeo, mats.headlight);
    headlightR.position.set(2.18, 0.88, -0.44);
    nose.add(headlightR);

    // Soft volumetric headlight cone
    const beamGeo = new THREE.ConeGeometry(1.5, 6.5, 24, 1, true);
    beamGeo.rotateZ(Math.PI / 2);
    const beamMat = new THREE.MeshBasicMaterial({
      color: 0xfef3c7,
      transparent: true,
      opacity: isDark ? 0.22 : 0.06,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    beamMesh = new THREE.Mesh(beamGeo, beamMat);
    beamMesh.position.set(5.4, 0.82, 0);
    nose.add(beamMesh);

    return nose;
  }

  function buildPantograph(mats) {
    const p = new THREE.Group();
    const base = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.1, 0.85), mats.darkTrim);
    p.add(base);

    const armGeo = new THREE.CylinderGeometry(0.025, 0.025, 1.15, 8);
    const lowerArm = new THREE.Mesh(armGeo, mats.steelBright);
    lowerArm.rotation.z = -0.78;
    lowerArm.position.set(-0.25, 0.42, 0);
    p.add(lowerArm);

    const upperArm = new THREE.Mesh(armGeo, mats.steelBright);
    upperArm.rotation.z = 0.72;
    upperArm.position.set(-0.22, 1.02, 0);
    p.add(upperArm);

    const panHead = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.05, 1.18), mats.darkTrim);
    panHead.position.set(0.16, 1.38, 0);
    p.add(panHead);

    return p;
  }

  function init() {
    const host = document.getElementById(CONTAINER_ID);
    if (!host || typeof window.THREE === "undefined") return;

    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: "high-performance" });
    } catch {
      return;
    }

    const width = Math.max(320, host.clientWidth || 780);
    const height = Math.max(150, host.clientHeight || 210);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
    host.replaceChildren(renderer.domElement);

    scene = new THREE.Scene();
    isDark = document.documentElement.getAttribute("data-theme") === "dark";

    camera = new THREE.PerspectiveCamera(34, width / height, 0.1, 80);
    camera.position.set(7.6, 2.55, 6.2);
    camera.lookAt(0.4, 1.15, 0);

    // Studio Lighting Rig
    hemiLight = new THREE.HemisphereLight(0xffffff, 0x8ea0b8, 1.1);
    scene.add(hemiLight);

    keyLight = new THREE.DirectionalLight(0xfff8ef, 2.1);
    keyLight.position.set(10, 12, 8);
    scene.add(keyLight);

    rimLight = new THREE.DirectionalLight(0x0d9488, 0.75);
    rimLight.position.set(-10, 5, -7);
    scene.add(rimLight);

    // Shared PBR materials
    bodyMat = new THREE.MeshStandardMaterial({ color: 0xf2f5f9, metalness: 0.38, roughness: 0.24 });
    windowMat = new THREE.MeshStandardMaterial({
      color: 0x0b1220,
      metalness: 0.82,
      roughness: 0.12,
      emissive: 0x000000,
      emissiveIntensity: 0,
    });
    const mats = {
      body: bodyMat,
      window: windowMat,
      cockpit: new THREE.MeshStandardMaterial({ color: 0x060b14, metalness: 0.92, roughness: 0.08 }),
      saffron: new THREE.MeshStandardMaterial({ color: 0xea580c, metalness: 0.3, roughness: 0.32 }),
      teal: new THREE.MeshStandardMaterial({ color: 0x0d9488, metalness: 0.3, roughness: 0.34 }),
      darkTrim: new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.55, roughness: 0.45 }),
      steelMid: new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.72, roughness: 0.3 }),
      steelBright: new THREE.MeshStandardMaterial({ color: 0xcbd5e1, metalness: 0.9, roughness: 0.2 }),
      wheel: new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.85, roughness: 0.28 }),
      headlight: new THREE.MeshBasicMaterial({ color: 0xfef9c3 }),
    };

    // Ballast ground bed
    const ballastMat = new THREE.MeshStandardMaterial({ color: 0xc8d2de, roughness: 0.95, metalness: 0.05 });
    const ground = new THREE.Mesh(new THREE.BoxGeometry(60, 0.2, 16), ballastMat);
    ground.position.y = -0.14;
    scene.add(ground);
    scene.userData.ballastMat = ballastMat;

    // Concrete sleepers scrolling along -X
    const sleeperMat = new THREE.MeshStandardMaterial({ color: 0x9aa6b8, roughness: 0.88, metalness: 0.08 });
    scene.userData.sleeperMat = sleeperMat;
    sleeperGroup = new THREE.Group();
    const sleeperGeo = new THREE.BoxGeometry(0.24, 0.1, 2.15);
    for (let i = -24; i <= 24; i++) {
      const s = new THREE.Mesh(sleeperGeo, sleeperMat);
      s.position.set(i * 0.78, -0.02, 0);
      sleeperGroup.add(s);
    }
    scene.add(sleeperGroup);

    // Gleaming twin steel rails
    const railGeo = new THREE.BoxGeometry(60, 0.09, 0.08);
    for (const rz of [-0.66, 0.66]) {
      const rail = new THREE.Mesh(railGeo, mats.steelBright);
      rail.position.set(0, 0.05, rz);
      scene.add(rail);
    }

    // Overhead Electric (OHE) catenary wire & scrolling portal masts
    const wire = new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.014, 60, 8), mats.darkTrim);
    wire.rotation.z = Math.PI / 2;
    wire.position.set(0, 3.6, 0);
    scene.add(wire);

    poleGroup = new THREE.Group();
    for (let i = -2; i <= 2; i++) {
      const mast = new THREE.Group();
      const post = new THREE.Mesh(new THREE.BoxGeometry(0.16, 4.4, 0.16), mats.steelMid);
      post.position.set(0, 2.0, -2.1);
      mast.add(post);
      const arm = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.1, 2.5), mats.steelMid);
      arm.position.set(0, 3.72, -0.85);
      mast.add(arm);
      const drop = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.25, 6), mats.darkTrim);
      drop.position.set(0, 3.65, 0);
      mast.add(drop);
      mast.position.x = i * 9;
      poleGroup.add(mast);
    }
    scene.add(poleGroup);

    // Assemble sleek 3-car aerodynamic EMU trainset
    trainGroup = new THREE.Group();

    const leadCar = buildCoach(6.2, mats);
    leadCar.position.x = 0.0;
    trainGroup.add(leadCar);

    const nose = buildAeroNose(mats);
    nose.position.x = 2.92;
    trainGroup.add(nose);

    const midCar = buildCoach(6.6, mats);
    midCar.position.x = -6.75;
    trainGroup.add(midCar);

    const panto = buildPantograph(mats);
    panto.position.set(-5.6, 2.22, 0);
    trainGroup.add(panto);

    // Flexible rubber inter-car gangway diaphragm
    const coupler = new THREE.Mesh(new THREE.BoxGeometry(0.55, 1.5, 1.48), mats.darkTrim);
    coupler.position.set(-3.32, 1.25, 0);
    trainGroup.add(coupler);

    const rearCar = buildCoach(6.6, mats);
    rearCar.position.x = -13.7;
    trainGroup.add(rearCar);

    const coupler2 = new THREE.Mesh(new THREE.BoxGeometry(0.55, 1.5, 1.48), mats.darkTrim);
    coupler2.position.set(-10.22, 1.25, 0);
    trainGroup.add(coupler2);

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
      const w = Math.max(320, host.clientWidth || 780);
      const h = Math.max(150, host.clientHeight || 210);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });

    host.addEventListener("pointermove", (e) => {
      const rect = host.getBoundingClientRect();
      pointerX = ((e.clientX - rect.left) / rect.width - 0.5) * 1.4;
      pointerY = ((e.clientY - rect.top) / rect.height - 0.5) * 0.5;
    });

    host.addEventListener("pointerleave", () => {
      pointerX = 0;
      pointerY = 0;
    });

    // React seamlessly to Day / Night theme switches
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
      // Smooth high-speed motion illusion via scrolling sleepers & OHE masts
      sleeperGroup.position.x -= dt * 7.8;
      if (sleeperGroup.position.x <= -0.78) sleeperGroup.position.x += 0.78;

      poleGroup.position.x -= dt * 7.8;
      if (poleGroup.position.x <= -9) poleGroup.position.x += 9;

      // Subtle suspension breathing on the railcar
      trainGroup.position.y = Math.sin(now * 0.005) * 0.015;
    }

    // Gentle damped camera orbit following pointer
    currentCamX += (pointerX - currentCamX) * 0.06;
    currentCamY += (pointerY - currentCamY) * 0.06;
    camera.position.set(7.6 + currentCamX * 1.15, 2.52 - currentCamY * 0.55, 6.2 - Math.abs(currentCamX) * 0.3);
    camera.lookAt(0.4, 1.15, 0);

    renderer.render(scene, camera);
    animId = requestAnimationFrame(renderFrame);
  }

  document.addEventListener("DOMContentLoaded", () => {
    // Allow Three.js CDN script to finish initializing cleanly
    if (typeof window.THREE !== "undefined") {
      init();
    } else {
      window.addEventListener("load", init, { once: true });
    }
  });
})();
