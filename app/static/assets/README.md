# Optional UHD Background Assets

RailPulse India automatically detects and activates these files (no code changes needed):

- **`train-bg.mp4`** — Drop any looping UHD/4K video of a real Indian train running (recommended: muted, 1080p–4K, under 15 MB). It will play smoothly full-bleed behind the glass UI.
- **`train.glb`** — Drop any sculpted high-poly `.glb` Vande Bharat / high-speed train 3D model (e.g., from Sketchfab or Blender). RailPulse automatically loads it via Three.js `GLTFLoader` with studio `RoomEnvironment` lighting, auto-framing, built-in animations, and gentle camera orbit.

If neither file is present, RailPulse displays the included daylight/golden-hour Vande Bharat Express photography backdrop (`vande-bharat-day.jpg` & `vande-bharat-dusk.jpg`, CC BY-SA 4.0).
