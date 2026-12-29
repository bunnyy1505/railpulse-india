const test = require("node:test");
const assert = require("node:assert/strict");
global.window = {};
require("../app/static/flight-path.js");
require("../app/static/flight-camera.js");
const { makePath } = window.RailJourney;
const first = { latitude: 22, longitude: 75, distance_km: 0 };
const second = { latitude: 22, longitude: 76, distance_km: 110 };
const now = Date.now();
const status = {
  map_position: first,
  map_path: [first, second],
  stops: [],
  last_updated_ist: new Date(now).toISOString(),
  run_state: "IN_TRANSIT",
  average_speed_kmph: 74, reported_speed_kmph: 90,
};
test("Motion uses the current speed and ends within two minutes", () => {
  const path = makePath(status);
  assert.ok(Math.abs(path.offset(now+60000)*path.metersPerPixel - 1500)<.01);
  assert.equal(path.offset(now+120000),path.offset(now+180000));
  assert.equal(path.offset(now-5000),0);
});
test("An average alone, a missing fix time, a halt or a stale record cannot move a live pin", () => {
  for (const extra of [{reported_speed_kmph:null},{reported_speed_kmph:0},{run_state:"ARRIVED"},
    {cached:true,cache_expires_in_seconds:0},{last_updated_ist:"unknown"},
    {last_updated_ist:new Date(now-121000).toISOString()},
    {current_station_code:"X",stops:[{station_code:"X",status:"AT_STATION"}]}]) {
    assert.equal(makePath({...status,...extra}).offset(now+90000),0);
  }
});
test("Repeated points and a single location yield finite projections", () => {
  for (const map_path of [[],[first],[first,first],[first,first,second]]) {
    const path = makePath({...status,map_path});
    assert.ok(Number.isFinite(path.heading(0)));
    assert.ok(Number.isFinite(path.at(-1).x));
  }
});
test("Motion cannot overshoot the next mapped position", () => {
  const path = makePath({...status,map_path:[first,{...second,longitude:75.001}]});
  assert.equal(path.offset(now+10000),path.points.at(-1).s);
  const stop = makePath({...status,next_station_code:"Y",stops:[{station_code:"Y",distance_km:.1}]});
  assert.ok(Math.abs(stop.offset(now+90000)*stop.metersPerPixel-100)<.001);
});
test("Perspective tile boundaries invert to their screen positions", () => {
  for (const pitch of [0,.55,.96]) for (const yaw of [0,.96,2.2,5]) {
    const camera = window.RailCamera.camera(390,850,{x:2456781,y:1234578},14.6,pitch,yaw,184,320);
    for(const [x,y] of [[0,0],[390,850],[195,425],[390,0],[0,850]]) {
      const point = camera.screen(camera.ground(x,y));
      assert.ok(Math.hypot(point.x-x,point.y-y)<1e-6);
    }
  }
});
