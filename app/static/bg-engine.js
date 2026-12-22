/*
 * RailPulse India — Plug-and-Play UHD Background Engine
 * Checks /api/media once on load:
 *   1. If /static/assets/train-bg.mp4 exists -> plays looping UHD video background.
 *   2. Else if /static/assets/train.glb exists -> loads real sculpted 3D model via Three.js GLTFLoader.
 *   3. Else -> leaves the crisp full-bleed Vande Bharat photography backdrop untouched (zero extra bytes).
 */
(() => {
  async function mountVideo(host, url) {
    const video = document.createElement("video");
    video.src = url;
    video.autoplay = true;
    video.loop = true;
    video.muted = true;
    video.playsInline = true;
    video.setAttribute("aria-hidden", "true");
    host.replaceChildren(video);
    try {
      await video.play();
    } catch {
      // Autoplay blocked by browser policy; backdrop photo stays visible.
    }
  }

  async function mountGLB(host, url) {
    const THREE = await import("https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js");
    const { GLTFLoader } = await import("https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/loaders/GLTFLoader.js");
    const { RoomEnvironment } = await import("https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/environments/RoomEnvironment.js");

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.05;
    host.replaceChildren(renderer.domElement);

    const scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

    const camera = new THREE.PerspectiveCamera(36, window.innerWidth / window.innerHeight, 0.1, 200);
    camera.position.set(8, 2.8, 9);

    const key = new THREE.DirectionalLight(0xffffff, 1.8);
    key.position.set(10, 12, 8);
    scene.add(key);

    const rim = new THREE.DirectionalLight(0xf97316, 1.0);
    rim.position.set(-10, 5, -8);
    scene.add(rim);

    const loader = new GLTFLoader();
    const gltf = await loader.loadAsync(url);
    const model = gltf.scene;

    // Auto-frame any downloaded .glb model cleanly in the viewport
    const box = new THREE.Box3().setFromObject(model);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z, 0.001);
    const scale = 9.0 / maxDim;
    model.scale.setScalar(scale);
    model.position.sub(center.multiplyScalar(scale));
    scene.add(model);

    // Play built-in animations if the .glb includes them
    const mixer = gltf.animations && gltf.animations.length ? new THREE.AnimationMixer(model) : null;
    if (mixer) {
      gltf.animations.forEach((clip) => mixer.clipAction(clip).play());
    }

    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let last = performance.now();
    let angle = 0.55;

    function tick(now) {
      if (document.visibilityState === "visible") {
        const dt = Math.min(0.05, (now - last) / 1000);
        last = now;
        if (mixer && !reduced) mixer.update(dt);
        if (!reduced) angle += dt * 0.08;
        camera.position.set(Math.cos(angle) * 10.5, 2.6, Math.sin(angle) * 10.5);
        camera.lookAt(0, 0, 0);
        renderer.render(scene, camera);
      } else {
        last = now;
      }
      requestAnimationFrame(tick);
    }

    window.addEventListener("resize", () => {
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    });

    requestAnimationFrame(tick);
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const host = document.getElementById("bg-3d-host");
    if (!host) return;
    try {
      const res = await fetch("/api/media");
      if (!res.ok) return;
      const media = await res.json();
      if (media.video_url) {
        await mountVideo(host, media.video_url);
      } else if (media.model_url) {
        await mountGLB(host, media.model_url);
      }
    } catch {
      // Keep photographic backdrop silently on any network/WebGL error.
    }
  });
})();
