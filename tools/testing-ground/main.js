// HapiTech testing ground: a first-person range for trying game assets in the browser.
// Build: npm install && npm run build (writes static/testing-ground/range.bundle.js)
import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'

const $ = id => document.getElementById(id), root = $('range'), V = (x, y, z) => new T.Vector3(x, y, z)
const MAG = 17, FPS = 60, EYE = 1.62, touch = matchMedia('(pointer:coarse)').matches
const clamp = T.MathUtils.clamp, rnd = (a, b) => a + Math.random() * (b - a)

let renderer
try { renderer = new T.WebGLRenderer({ canvas: $('view'), antialias: true, powerPreference: 'high-performance' }) }
catch (e) { $('loadText').textContent = 'This page needs WebGL, which your browser has turned off or does not support.'; throw e }
renderer.setPixelRatio(Math.min(devicePixelRatio, touch ? 1.5 : 2)); renderer.toneMapping = T.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.1
renderer.shadowMap.enabled = true; renderer.autoClear = false
const world = new T.Scene(), hands = new T.Scene(), cam = new T.PerspectiveCamera(70, 1, .05, 80), gunCam = new T.PerspectiveCamera(50, 1, .01, 5), orbCam = new T.PerspectiveCamera(35, 1, .01, 50)
const env = new T.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), .04).texture
world.environment = env; world.environmentIntensity = .35; hands.environment = env; hands.environmentIntensity = .75
world.background = new T.Color(0x0b0d11); world.fog = new T.Fog(0x0b0d11, 22, 46)

// ---------------------------------------------------------------- textures drawn in code
const canvasTex = (w, h, draw, rep) => { const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h); const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8; if (rep) { t.wrapS = t.wrapT = T.RepeatWrapping; t.repeat.set(...rep) } return t }
const concrete = (base, rep, joints) => canvasTex(512, 512, (g, w, h) => {
  g.fillStyle = base; g.fillRect(0, 0, w, h)
  for (let i = 0; i < 5000; i++) { g.fillStyle = `rgba(${Math.random() < .5 ? '0,0,0' : '255,255,255'},${Math.random() * .05})`; const s = rnd(1, 5); g.fillRect(rnd(0, w), rnd(0, h), s, s) }
  if (joints) { g.strokeStyle = 'rgba(0,0,0,.45)'; g.lineWidth = 3; g.strokeRect(0, 0, w, h) }
}, rep)
const paper = canvasTex(512, 720, (g, w, h) => {
  g.fillStyle = '#e9e4d6'; g.fillRect(0, 0, w, h); g.fillStyle = '#23262c'
  g.beginPath(); g.arc(w / 2, 150, 74, 0, 7); g.fill(); g.beginPath(); g.roundRect(w / 2 - 42, 200, 84, 60, 10); g.fill(); g.beginPath(); g.roundRect(70, 246, w - 140, 430, [90, 90, 30, 30]); g.fill()
  g.strokeStyle = '#e9e4d6'; g.lineWidth = 3; g.fillStyle = '#e9e4d6'; g.font = '600 24px sans-serif'; g.textAlign = 'center'
  ;[[42, 10], [88, 9], [134, 8]].forEach(([r, n]) => { g.beginPath(); g.arc(w / 2, 430, r, 0, 7); g.stroke(); g.fillText(n, w / 2, 430 - r + 27) })
  g.beginPath(); g.arc(w / 2, 150, 34, 0, 7); g.stroke()
})
const glow = canvasTex(128, 128, (g) => { const a = g.createRadialGradient(64, 64, 0, 64, 64, 64); a.addColorStop(0, '#fff'); a.addColorStop(.25, 'rgba(255,214,140,.9)'); a.addColorStop(1, 'rgba(255,120,20,0)'); g.fillStyle = a; g.fillRect(0, 0, 128, 128) })
const puff = canvasTex(64, 64, (g) => { const a = g.createRadialGradient(32, 32, 0, 32, 32, 32); a.addColorStop(0, 'rgba(255,255,255,.55)'); a.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = a; g.fillRect(0, 0, 64, 64) })
const holeTex = canvasTex(64, 64, (g) => { const a = g.createRadialGradient(32, 32, 5, 32, 32, 30); a.addColorStop(0, '#050505'); a.addColorStop(.35, 'rgba(15,15,15,.95)'); a.addColorStop(.5, 'rgba(120,120,120,.5)'); a.addColorStop(1, 'rgba(120,120,120,0)'); g.fillStyle = a; g.fillRect(0, 0, 64, 64) })

// ---------------------------------------------------------------- the range
const solid = [], M = (color, roughness = .9, metalness = 0, map) => new T.MeshStandardMaterial({ color, roughness, metalness, map })
function box(w, h, d, x, y, z, m, hit = true) { const o = new T.Mesh(new T.BoxGeometry(w, h, d), m); o.position.set(x, y, z); o.castShadow = o.receiveShadow = true; world.add(o); if (hit) solid.push(o); return o }
const W = 9, L = 30
box(W, .2, L + 6, 0, -.1, -L / 2 + 3, M(0xffffff, .85, 0, concrete('#4b4f55', [4, 14], true))).castShadow = false
box(W, .2, L + 6, 0, 3.3, -L / 2 + 3, M(0x24272d)).castShadow = false
for (const s of [-1, 1]) box(.2, 3.4, L + 6, s * W / 2, 1.6, -L / 2 + 3, M(0xffffff, .95, 0, concrete('#5a5e64', [12, 1.4], true))).castShadow = false
box(W, 3.4, .3, 0, 1.6, -L, M(0x3a3029, 1, 0, concrete('#5b4a3c', [6, 2]))); box(W, 3.4, .2, 0, 1.6, 6, M(0x3c4047))
const wood = M(0x2b2f36, .55, .1), steel = M(0x868c95, .35, .9), accent = new T.MeshStandardMaterial({ color: 0x6b97ff, emissive: 0x3f6fe0, emissiveIntensity: .9 })
box(W, .06, .55, 0, .98, -1.05, wood); box(W, .95, .06, 0, .48, -1.15, M(0x1c1f25)); box(W, .015, .02, 0, 1.0, -.78, accent, false)
for (const x of [-3, -1, 1, 3]) box(.07, 2.4, .9, x, 2.0, -1.2, M(0x23262c, .6))
for (const z of [5, 10, 15, 20, 25]) {
  box(W, .004, .05, 0, .003, -z, accent, false)
  const t = canvasTex(256, 128, g => { g.fillStyle = '#c9d4ea'; g.font = '700 84px sans-serif'; g.textAlign = 'center'; g.fillText(z + ' m', 128, 94) })
  const p = new T.Mesh(new T.PlaneGeometry(.8, .4), new T.MeshBasicMaterial({ map: t, transparent: true })); p.position.set(-W / 2 + .11, 1.9, -z); p.rotation.y = Math.PI / 2; world.add(p)
}
for (let z = 2; z > -L; z -= 5) { box(1.6, .04, .16, 0, 3.17, z, new T.MeshStandardMaterial({ color: 0xffffff, emissive: 0xeaf1ff, emissiveIntensity: 2.6 }), false).castShadow = false }
for (const z of [-3, -13, -23]) { const l = new T.PointLight(0xe6eeff, z > -5 ? 11 : 24, 16, 1.7); l.position.set(0, 2.9, z); world.add(l) }
const sun = new T.SpotLight(0xfff1dc, 90, 32, .8, .6, 1.5); sun.position.set(2.5, 3.1, 1); sun.target.position.set(0, .6, -11); sun.castShadow = true; sun.shadow.mapSize.set(1024, 1024); sun.shadow.bias = -.0006; world.add(sun, sun.target)
const key = new T.DirectionalLight(0xfff3e2, 2.2); key.position.set(-1.5, 3, 1.5); hands.add(key); const fill = new T.DirectionalLight(0xbfd2ff, .9); fill.position.set(2, .5, 1); hands.add(fill)
const flash = new T.PointLight(0xffb45e, 0, 9, 1.8), flash2 = flash.clone(); flash2.distance = 2; world.add(flash); hands.add(flash2)

// targets: paper silhouettes, falling steel and hanging gongs
const targets = []
function paperTarget(x, z) { const g = new T.Group(); g.position.set(x, 0, -z); const p = new T.Mesh(new T.PlaneGeometry(.5, .7), M(0xffffff, .95, 0, paper)); p.position.y = 1.5; p.material.side = T.DoubleSide; p.castShadow = true; g.add(p)
  for (const s of [-1, 1]) { const w = new T.Mesh(new T.CylinderGeometry(.006, .006, 1.35), steel); w.position.set(s * .2, 2.52, 0); g.add(w) }
  world.add(g); const t = { kind: 'paper', group: g, mesh: p, sway: 0, vel: 0 }; p.userData.t = t; solid.push(p); targets.push(t) }
function popper(x, z) { const g = new T.Group(); g.position.set(x, 0, -z); const s = new T.Shape(); s.moveTo(-.09, 0); s.lineTo(-.09, .4); s.absarc(0, .62, .16, Math.PI * 1.2, -Math.PI * .2, true); s.lineTo(.09, .4); s.lineTo(.09, 0)
  const p = new T.Mesh(new T.ExtrudeGeometry(s, { depth: .015, bevelEnabled: false }), M(0xd8dde6, .5, .35)); p.castShadow = true; g.add(p); const b = new T.Mesh(new T.BoxGeometry(.4, .05, .3), steel); b.position.y = .025; g.add(b)
  world.add(g); const t = { kind: 'steel', group: g, mesh: p, fall: 0, down: 0 }; p.userData.t = t; solid.push(p); targets.push(t) }
function gong(x, z) { const g = new T.Group(); g.position.set(x, 2.1, -z); const p = new T.Mesh(new T.CylinderGeometry(.18, .18, .02, 32), M(0xf0a63a, .5, .4)); p.rotation.x = Math.PI / 2; p.position.y = -.7; p.castShadow = true; g.add(p)
  for (const s of [-1, 1]) { const w = new T.Mesh(new T.CylinderGeometry(.006, .006, .62), steel); w.position.set(s * .1, -.3, 0); g.add(w) } const bar = new T.Mesh(new T.BoxGeometry(.5, .04, .04), steel); g.add(bar)
  world.add(g); const t = { kind: 'gong', group: g, mesh: p, sway: 0, vel: 0 }; p.userData.t = t; solid.push(p); targets.push(t) }
paperTarget(-.55, 7); paperTarget(.55, 10); paperTarget(-2.1, 15); paperTarget(2.2, 20); [-1.5, -1.1, 1.5, 1.9].forEach((x, i) => popper(x, i < 2 ? 9 : 12)); gong(-3, 12); gong(0, 18); gong(3.1, 25)

// ---------------------------------------------------------------- sound: recordings, with sounds made in code until they load
let ac, master, muted = false
function audio() { if (ac) return; const C = window.AudioContext || window.webkitAudioContext; if (!C) return; ac = new C(); master = ac.createGain(); master.gain.value = muted ? 0 : .5; master.connect(ac.destination)
  for (const n in RAW) RAW[n].then(b => b && ac.decodeAudioData(b)).then(b => { if (b) BUF[n] = b }).catch(() => {}) }
const BUF = {}, RAW = {}, played = [], [sndDir, sndV] = root.dataset.model.split('pistol.glb')
for (const n of ['shot1', 'shot2', 'dry', 'click1', 'click2', 'back1', 'back2', 'home1', 'home2', 'magout', 'magin']) RAW[n] = fetch(sndDir + 'sounds/' + n + '.wav' + sndV).then(r => r.ok ? r.arrayBuffer() : null).catch(() => null)
function sample(n, vol, spare, rate = 1) { played.push(n); if (played.length > 40) played.shift(); if (!ac) return; if (!BUF[n]) return spare?.(); const s = ac.createBufferSource(), g = ac.createGain(); s.buffer = BUF[n]; s.playbackRate.value = rate; g.gain.value = vol; s.connect(g).connect(master); s.start() }
function noise(len, f, q, vol, type = 'lowpass', at = 0) { if (!ac) return; const n = ac.sampleRate * len | 0, b = ac.createBuffer(1, n, ac.sampleRate), d = b.getChannelData(0); for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / n, 3); const s = ac.createBufferSource(); s.buffer = b; const F = ac.createBiquadFilter(); F.type = type; F.frequency.value = f; F.Q.value = q; const g = ac.createGain(); g.gain.value = vol; s.connect(F).connect(g).connect(master); s.start(ac.currentTime + at) }
function tone(f, len, vol, at = 0, drop = 1, type = 'sine') { if (!ac) return; const o = ac.createOscillator(), g = ac.createGain(), t = ac.currentTime + at; o.type = type; o.frequency.setValueAtTime(f, t); o.frequency.exponentialRampToValueAtTime(f * drop, t + len); g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(.0001, t + len); o.connect(g).connect(master); o.start(t); o.stop(t + len) }
const SND = { shot() { sample(Math.random() < .5 ? 'shot1' : 'shot2', 1.6, SND.boom, rnd(.97, 1.03)) }, dry() { sample('dry', .8, SND.click) }, press() { sample('click1', .45, SND.click) }, catch_() { sample('click2', .5, SND.click) }, back(n = 1) { sample('back' + n, .8, SND.clack) }, home(n = 1) { sample('home' + n, .9, SND.clack) }, magOut() { sample('magout', .7) }, magIn() { sample('magin', 1, SND.clack) },
  boom() { noise(.09, 6500, .6, 1.5); noise(.5, 900, .5, .8); tone(150, .16, 1.1, 0, .3) }, click(at = 0) { noise(.025, 3200, 3, .55, 'bandpass', at) }, clack(at = 0) { noise(.05, 1700, 2, .9, 'bandpass', at); noise(.03, 4200, 3, .5, 'bandpass', at + .02) }, ding(d) { const v = clamp(4 / d, .15, .5); tone(1650, .8, v, d / 340, .995); tone(2730, .5, v * .5, d / 340, .995) }, brass() { tone(rnd(3600, 4600), .09, .06, 0, .98) } }

// ---------------------------------------------------------------- the pistol
const rig = new T.Group(), sway = new T.Group(); hands.add(rig); rig.add(sway)
const clips = {}, bones = {}, props = {}, vis = { mag: MAG, chamber: true }   // vis: the rounds you can see, which lags ammo during a reload
const FOLLOW = [2.13, 1.35, .65, 0]   // the magazine follower rises as the last rounds go
let gun, mixer, act, state = 'load', onDone = null, tris = 0
let ammo = MAG, chamber = true, locked = false, score = 0, shots = 0, hits = 0, speed = 1, orbit = false, marks = []
// gun space: +X muzzle, +Y up, metres. Turned so the muzzle faces -Z, away from the player.
const SIGHT_Y = .05232, POSE = { hip: V(.085, -.115, -.34), aim: V(0, -SIGHT_Y, -.29) }

function play(name, then, fade = 0) { const c = clips[name]; if (!c) return; const n = mixer.clipAction(c); if (act) act.stop(); n.reset(); n.setLoop(T.LoopOnce); n.clampWhenFinished = true; n.timeScale = 1; n.play(); act = n; act.name = name; onDone = then || null; fired.clear() }
const idle = () => { state = 'ready'; play(locked ? 'Idle_Empty' : 'Idle') }
const fired = new Set(), EVENTS = {   // frame -> effect, the same frames the Unreal notes use
  // each sound starts a few frames early, so its loudest moment lands on the movement
  Fire: { 5: eject }, Fire_Last: { 5: () => { eject(); SND.catch_() } },
  Slide_Rack: { 20: () => SND.back(), 27: eject, 31: () => SND.home(), 35: () => { ammo--; sync() } },
  Reload_Tactical: { 7: () => SND.press(), 10: () => SND.magOut(), 20: dropMag, 44: newMag, 89: () => SND.magIn() },
  Reload_Empty: { 7: () => SND.press(), 10: () => SND.magOut(), 20: dropMag, 44: newMag, 89: () => SND.magIn(), 117: () => SND.catch_(), 118: () => SND.home(), 122: () => { vis.mag = MAG - 1; vis.chamber = true } },
  Inspect: { 62: () => SND.back(2), 112: () => SND.home(2), 172: () => { SND.press(); SND.magOut() }, 259: () => SND.magIn() }, Inspect_Empty: { 152: () => { SND.press(); SND.magOut() }, 239: () => SND.magIn() } }
const sync = () => { vis.mag = ammo; vis.chamber = chamber; hud() }
function events() { const e = EVENTS[act?.name]; if (!e) return; const f = act.time * FPS; for (const k in e) if (f >= +k && !fired.has(k)) { fired.add(k); e[k]() } }

function shoot() {   // no fire-rate cap: a new shot cuts the last one's animation short
  const firing = state === 'busy' && /^Fire/.test(act?.name); if (state !== 'ready' && !firing) return
  if (firing && act.name !== 'Fire_Dry' && !fired.has('5')) EVENTS[act.name][5]()   // its casing still comes out
  if (!chamber) { SND.dry(); if (!locked) { state = 'busy'; play('Fire_Dry', idle) } kickV.y += .02; toast('Empty: reload first'); return }
  if (!orbit) shots++; const last = ammo === 0; if (last) { chamber = false; locked = true } else ammo--
  state = 'busy'; play(last ? 'Fire_Last' : 'Fire', idle); SND.shot(); sync(); if (orbit) return
  muzzle(); kickV.z += rnd(1.5, 1.8); kickV.y += rnd(3.0, 3.8) * (aiming ? .75 : 1); kickV.x += rnd(-.7, .7); const up = rnd(.016, .022) * (aiming ? .8 : 1); lookKick.x += up * 2.7; lookKick.y += rnd(-.02, .02); settle += up * .85
  ray.setFromCamera(new T.Vector2(0, 0), cam); if (!aiming) { ray.ray.direction.x += rnd(-.012, .012); ray.ray.direction.y += rnd(-.012, .012); ray.ray.direction.normalize() }
  const h = ray.intersectObjects(solid, false)[0]; if (h) impact(h); hud()
}
const canReload = () => ammo < MAG || !chamber
function reload() { if (state !== 'ready') return; if (!canReload()) return toast('Magazine is full'); state = 'busy'; const e = locked; play(e ? 'Reload_Empty' : 'Reload_Tactical', () => { if (e || !chamber) { ammo = MAG - 1; chamber = true } else ammo = MAG; locked = false; sync(); idle() }) }
function inspect() { if (state !== 'ready') return; state = 'busy'; play(locked ? 'Inspect_Empty' : 'Inspect', idle) }
function rack() { if (state !== 'ready') return; if (locked) return toast('Slide is locked back: reload first'); if (!ammo) return toast('Last round: fire it or reload'); state = 'busy'; play('Slide_Rack', idle) }

const ray = new T.Raycaster(); ray.far = 60
const holeGeo = new T.PlaneGeometry(1, 1), holeMat = new T.MeshBasicMaterial({ map: holeTex, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4 })
function impact(h) {
  const t = h.object.userData.t, n = h.face.normal.clone().transformDirection(h.object.matrixWorld); if (n.dot(ray.ray.direction) > 0) n.negate()
  const m = new T.Mesh(holeGeo, holeMat); m.scale.setScalar(t?.kind === 'paper' ? .028 : .05); m.position.copy(h.point).addScaledVector(n, .003); m.lookAt(h.point.clone().add(n)); world.add(m); if (t) { h.object.attach(m) } marks.push(m); if (marks.length > 150) marks.shift().removeFromParent()
  smoke(h.point.clone().addScaledVector(n, .03), t && t.kind !== 'paper' ? 0xffd9a0 : 0xb9b4aa, .12, .45)
  if (!t) return
  hits++; let pts = 5
  if (t.kind === 'paper') { const p = h.object.worldToLocal(h.point.clone()), r = Math.hypot(p.x, p.y + .068), head = Math.hypot(p.x, p.y - .204); pts = head < .072 ? 10 : r < .041 ? 10 : r < .086 ? 9 : r < .131 ? 8 : 5; t.vel += .5 }
  else { pts = 10; SND.ding(h.distance); if (t.kind === 'steel') { if (!t.down) t.down = .01 } else t.vel += 2.4 }
  score += pts; const mk = $('hit'); mk.classList.remove('on'); void mk.offsetWidth; mk.classList.add('on'); toast('+' + pts)
}

// loose things: casings, magazines, smoke
const loose = [], clouds = []; let boneBox
function toWorld(bone) { sway.updateWorldMatrix(true, true); const p = V(), q = new T.Quaternion(), s = V(); bones[bone].matrixWorld.decompose(p, q, s); return { p, q } }
function drop(proto, bone, vel, spin, r, whole) { if (!proto || orbit) return; const { p, q } = toWorld(bone), o = proto.clone(); o.scale.setScalar(.01); o.position.copy(p); o.quaternion.copy(q).multiply(proto.userData.q); o.castShadow = true; world.add(o); loose.push({ o, v: vel, w: spin, r, rest: 0, whole }); if (loose.length > 60) loose.shift().o.removeFromParent() }
function eject() { const R = V(1, 0, 0).applyQuaternion(cam.quaternion), U = V(0, 1, 0), B = V(0, 0, 1).applyQuaternion(cam.quaternion); drop(props.casing, 'socket_shell_eject', R.multiplyScalar(rnd(1.5, 2.2)).addScaledVector(U, rnd(1.5, 2.1)).addScaledVector(B, rnd(.2, .7)), V(rnd(-20, 20), rnd(-30, 30), rnd(-20, 20)), .005) }
function dropMag() { drop(!vis.mag ? props.magEmpty : props.magFull, 'magazine', V(0, -1.6, 0), V(rnd(-1, 1), rnd(-1, 1), rnd(-2, 2)), .014, true); hideMag = true }
let hideMag = false; function newMag() { hideMag = false; vis.mag = MAG }
function smoke(p, color, size, life, into = world) { const s = new T.Sprite(new T.SpriteMaterial({ map: puff, color, transparent: true, depthWrite: false, opacity: .5 })); s.position.copy(p); s.scale.setScalar(size); into.add(s); clouds.push({ s, life, t: 0, size }) }
const star = new T.Sprite(new T.SpriteMaterial({ map: glow, transparent: true, depthWrite: false, blending: T.AdditiveBlending })); star.visible = false; hands.add(star); let starT = 0
function muzzle() { const { p } = toWorld('socket_muzzle'); star.position.copy(p).addScaledVector(V(0, 0, -1).applyQuaternion(cam.quaternion), .04); star.scale.setScalar(rnd(.10, .15)); star.material.rotation = rnd(0, 6); star.visible = true; starT = .045; flash.position.copy(p); flash2.position.copy(p); flash.intensity = 16; flash2.intensity = 1.2; smoke(star.position, 0xcfd4dc, .05, .5, hands) }

// ---------------------------------------------------------------- input
let settle = 0, yaw = 0, pitch = 0, aiming = false, aimK = 0, bobT = 0; const keys = {}, pos = V(0, EYE, 0), look = { x: 0, y: 0 }, lookKick = { x: 0, y: 0 }, kick = V(0, 0, 0), kickV = V(0, 0, 0)
const locker = () => { audio(); if (!touch && !orbit && document.pointerLockElement !== $('view')) { const p = $('view').requestPointerLock?.(); p?.catch?.(() => {}) } }
let started = false
function start() { if (state === 'load') return; started = true; audio(); ac?.resume(); root.classList.add('playing'); locker() }
$('start').onclick = start
document.addEventListener('pointerlockchange', () => { if (!document.pointerLockElement && !orbit && !touch) { root.classList.remove('playing'); started = false; aiming = false; for (const k in keys) keys[k] = false } })
const turn = (dx, dy) => { const s = .0021 * (1 - aimK * .45); yaw -= dx * s; pitch = clamp(pitch - dy * s, -1.35, 1.35); look.x += dx; look.y += dy }
addEventListener('mousemove', e => { if (document.pointerLockElement) turn(clamp(e.movementX, -200, 200), clamp(e.movementY, -200, 200)) })
$('view').addEventListener('mousedown', e => { if (!started || touch || orbit) return; if (e.button === 0) shoot(); if (e.button === 2) aiming = true })
addEventListener('mouseup', e => { if (e.button === 2) aiming = false }); addEventListener('contextmenu', e => { if (e.target === $('view')) e.preventDefault() })
addEventListener('keydown', e => { if (e.repeat || e.ctrlKey || e.metaKey || e.target.matches?.('input,select,textarea') || $('commentBox').open) return; const k = e.key.toLowerCase(); if (k === 'i') return setOrbit(!orbit); if (!started) return; keys[k] = true; if (k === 'r') reload(); if (k === 'f') rack(); if (k === 'v') inspect(); if (k === 'c') openComment(); if (k === 't') resetRange(); if (k === 'm') mute() })
addEventListener('keyup', e => { keys[e.key.toLowerCase()] = false }); addEventListener('blur', () => { for (const k in keys) keys[k] = false; aiming = false })
if (touch) { root.classList.add('touch'); let id = null, lx, ly
  $('view').addEventListener('touchstart', e => { if (orbit || id !== null) return; const t = e.changedTouches[0]; id = t.identifier; lx = t.clientX; ly = t.clientY }, { passive: true })
  $('view').addEventListener('touchmove', e => { for (const t of e.changedTouches) if (t.identifier === id) { turn((t.clientX - lx) * 2.4, (t.clientY - ly) * 2.4); lx = t.clientX; ly = t.clientY } }, { passive: true })
  for (const n of ['touchend', 'touchcancel']) $('view').addEventListener(n, e => { for (const t of e.changedTouches) if (t.identifier === id) id = null })
  $('tFire').addEventListener('pointerdown', shoot); $('tAim').onclick = () => { aiming = !aiming }; $('tReload').onclick = reload; $('tInspect').onclick = inspect }
function mute() { muted = !muted; if (master) master.gain.value = muted ? 0 : .5; $('mute').textContent = muted ? 'Sound off' : 'Sound on' }
function resetRange() { score = shots = hits = 0; marks.forEach(m => m.removeFromParent()); marks = []; loose.forEach(l => l.o.removeFromParent()); loose.length = 0; targets.forEach(t => { t.down = 0; t.fall = 0 }); hud(); toast('Range reset') }

// ---------------------------------------------------------------- inspect mode
const orb = new OrbitControls(orbCam, $('view')); orb.enabled = false; orb.enableDamping = true; orb.minDistance = .16; orb.maxDistance = 1.2; orb.enablePan = false
function setOrbit(v) { if (state === 'load') return; orbit = v; root.classList.toggle('inspect', v); orb.enabled = v; aiming = false; hideMag = false; sync(); idle()
  if (v) { document.exitPointerLock?.(); root.classList.add('playing'); hands.add(sway); sway.position.set(0, 0, 0); sway.rotation.set(0, 0, 0); hands.background = new T.Color(0x14171d); orb.target.set(0, -.022, -.045); orbCam.position.set(-.42, .12, -.22); orb.update() }
  else { rig.add(sway); hands.background = null; $('arms').checked = true; showArms(true); setSpeed(1); $('wire').checked = false; wire(false); root.classList.toggle('playing', touch && started); started = touch && started; idle() } }
$('inspectBtn').onclick = $('inspectStart').onclick = () => setOrbit(true); $('exitInspect').onclick = () => setOrbit(false); $('mute').onclick = mute
const setSpeed = v => { speed = v; $('speed').value = v; $('speedOut').textContent = Number(v).toFixed(2) + '×' }
$('speed').oninput = e => setSpeed(+e.target.value)
const wire = v => gun.traverse(o => { if (o.isMesh) o.material.wireframe = v }); $('wire').onchange = e => wire(e.target.checked)
let armsMesh = []; const showArms = v => armsMesh.forEach(o => { o.visible = v }); $('arms').onchange = e => showArms(e.target.checked)
$('load').oninput = e => { const n = +e.target.value; ammo = Math.max(0, n - 1); chamber = n > 0; locked = !n; hideMag = false; sync(); idle() }
const ACTS = [['Inspect', inspect], ['Fire', shoot], ['Reload', reload], ['Rack slide', rack]]

// ---------------------------------------------------------------- comments
const box_ = $('commentBox'), say = (s, c = '') => { $('cStatus').textContent = s; $('cStatus').className = c }
function openComment() { document.exitPointerLock?.(); say(''); if (!box_.open) box_.showModal(); $('cText').focus() }
$('commentBtn').onclick = openComment; $('cClose').onclick = () => box_.close()
$('commentForm').onsubmit = async e => { e.preventDefault(); const f = new FormData(e.target), b = $('cSend'); if (b.disabled) return; b.disabled = true; say('Sending')
  try { const r = await fetch(location.pathname.replace(/\/$/, '') + '/comment', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': document.querySelector('meta[name=csrf-token]').content }, body: JSON.stringify(Object.fromEntries(f)) }), d = await r.json().catch(() => ({}))
    if (r.ok && d.ok) { say('Sent. Thank you!', 'good'); $('cText').value = '' } else say(d.message || 'That did not send. Try again in a moment.', 'bad') } catch { say('That did not send. Check your connection and try again.', 'bad') } finally { b.disabled = false } }

// ---------------------------------------------------------------- hud
let toastT; function toast(s) { const t = $('toast'); t.textContent = s; t.classList.add('on'); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('on'), 900) }
function hud() { $('load').value = $('loadOut').textContent = ammo + (chamber ? 1 : 0); $('ammo').textContent = ammo + (chamber ? 1 : 0); $('ammo').classList.toggle('low', ammo < 4); $('score').textContent = score; $('acc').textContent = shots ? Math.round(hits / shots * 100) + '%' : '–' }

// ---------------------------------------------------------------- load
new GLTFLoader().load(root.dataset.model, g => {
  gun = g.scene; const pull = n => { const o = gun.getObjectByName(n); if (!o) return null; o.removeFromParent(); o.position.set(0, 0, 0); o.userData.q = o.quaternion.clone(); return o }
  props.casing = pull('SM_Casing'); props.magFull = pull('SM_Magazine_Full'); props.magEmpty = pull('SM_Magazine_Empty')
  gun.traverse(o => { if (o.isBone) bones[o.name] = o; if (o.isMesh) { o.frustumCulled = false; if (/Hands/.test(o.material.name)) armsMesh.push(o); else tris += (o.geometry.index ? o.geometry.index.count : o.geometry.attributes.position.count) / 3; for (const k of ['map', 'normalMap', 'roughnessMap']) if (o.material[k]) o.material[k].anisotropy = 8 } })
  g.animations.forEach(c => { clips[c.name.replace(/^A_Pistol(Arms)?_/, '')] = c }); mixer = new T.AnimationMixer(gun)
  gun.rotation.y = Math.PI / 2; sway.add(gun); mixer.addEventListener('finished', () => { const f = onDone; onDone = null; f?.() })
  for (const [t, f] of ACTS) { const b = document.createElement('button'); b.type = 'button'; b.textContent = t; b.onclick = () => { audio(); f() }; $('anims').append(b) }
  $('stats').textContent = `${Math.round(tris).toLocaleString('en-GB')} triangles without hands · ${Object.keys(clips).length} animations`
  idle(); hud(); root.classList.add('ready'); $('loadText').textContent = ''
}, e => { if (e.total) $('loadText').textContent = `Loading ${Math.min(100, Math.round(e.loaded / e.total * 100))}%` }, e => { console.error(e); $('loadText').textContent = 'The model could not be loaded. Refresh the page to try again.' })

// ---------------------------------------------------------------- frame
function size() { const w = innerWidth, h = innerHeight; renderer.setSize(w, h, false); for (const c of [cam, gunCam, orbCam]) { c.aspect = w / h; c.updateProjectionMatrix() } gunCam.fov = w < h ? 72 : 50; gunCam.updateProjectionMatrix(); orbCam.fov = w < h ? 62 : 35; orbCam.updateProjectionMatrix() }
addEventListener('resize', size); size()
const restOf = b => { const m = gun.getObjectByProperty('isSkinnedMesh', true).skeleton, inv = n => m.boneInverses[m.bones.indexOf(n)].clone().invert(); return V().setFromMatrixPosition(inv(b.parent).invert().multiply(inv(b))) }   // where the bone sits at rest, in its parent
const tmp = V(), fwd = V(), right = V(), AX = V()
function step(dt) {
  mixer?.update(dt * speed); if (mixer) { events(); if (bones.magazine) bones.magazine.scale.setScalar(hideMag ? .0001 : 1)
    for (let i = 1; i < 4; i++) bones['round_' + i]?.scale.setScalar(vis.mag >= i ? 1 : .0001); if (!vis.chamber) bones.round_chamber?.scale.setScalar(.0001)
    const f = bones.mag_follower; if (f) { const u = FOLLOW[Math.min(3, vis.mag)], r = f.userData.rest ??= restOf(f); f.position.set(r.x + u * .33, r.y, r.z + u) } }
  // movement stays inside the shooting bay
  fwd.set(-Math.sin(yaw), 0, -Math.cos(yaw)); right.set(-fwd.z, 0, fwd.x); tmp.set(0, 0, 0); if (keys.w) tmp.add(fwd); if (keys.s) tmp.sub(fwd); if (keys.d) tmp.add(right); if (keys.a) tmp.sub(right)
  root.classList.toggle('aiming', aiming); const moving = tmp.lengthSq() > 0; if (moving) { pos.addScaledVector(tmp.normalize(), dt * (aiming ? 1 : 2)); bobT += dt * 9 } pos.x = clamp(pos.x, -W / 2 + .5, W / 2 - .5); pos.z = clamp(pos.z, -.45, 5)
  aimK += ((aiming && state !== 'load' ? 1 : 0) - aimK) * (1 - Math.exp(-dt * 14))
  { const back = settle * (1 - Math.exp(-dt * 7)); settle -= back; pitch = clamp(pitch + lookKick.x * dt * 6 - back, -1.35, 1.35) } yaw += lookKick.y * dt * 6; lookKick.x *= Math.exp(-dt * 16); lookKick.y *= Math.exp(-dt * 16)
  cam.position.set(pos.x, pos.y + Math.sin(bobT) * .012 * (moving ? 1 : 0), pos.z); cam.rotation.set(pitch, yaw, 0, 'YXZ'); cam.fov = 70 - aimK * 16; cam.updateProjectionMatrix(); cam.updateMatrixWorld()
  gunCam.position.copy(cam.position); gunCam.quaternion.copy(cam.quaternion); gunCam.updateMatrixWorld()
  // recoil spring
  kickV.addScaledVector(kick, -dt * 260); kickV.multiplyScalar(Math.exp(-dt * 20)); kick.addScaledVector(kickV, dt)
  if (!orbit) {
    rig.position.copy(cam.position); rig.quaternion.copy(cam.quaternion); look.x *= Math.exp(-dt * 12); look.y *= Math.exp(-dt * 12); const t = performance.now() / 1000, rel = /^(Reload|Inspect|Slide_Rack)/.test(act?.name) ? clamp(Math.min(act.time, act.getClip().duration - act.time) * 5, 0, 1) : 0, loose_ = 1 - aimK * .92 * (1 - rel)
    sway.position.lerpVectors(POSE.hip, POSE.aim, aimK * (1 - rel)); sway.position.x += (-look.x * .00012 + Math.sin(bobT * .5) * .006 * moving + Math.sin(t * .9) * .0015) * loose_; sway.position.y += (look.y * .00012 + Math.abs(Math.sin(bobT * .5)) * .006 * moving + Math.sin(t * 1.4) * .0015) * loose_; sway.position.z += kick.z * .32 
    sway.rotation.set(kick.y * .55, (kick.x * .3 - look.x * .0005 * loose_) + .02 * (1 - aimK), 0)
  } else orb.update()
  for (const t of targets) { if (t.kind === 'steel') { if (t.down) { t.down += dt; t.fall = t.down < 3 ? Math.min(1.5, t.fall + dt * 5) : t.fall - dt * 2; if (t.fall <= 0) { t.fall = 0; t.down = 0 } } t.mesh.rotation.x = -t.fall } else { t.vel -= t.sway * dt * 30; t.vel *= Math.exp(-dt * 1.6); t.sway += t.vel * dt; t.kind === 'gong' ? t.group.rotation.x = -t.sway : t.mesh.rotation.x = -t.sway * .35 } }
  for (const l of loose) { if (l.rest > .4) continue; l.v.y -= 9.81 * dt; l.o.position.addScaledVector(l.v, dt); const a = l.w.length(); if (a > .01) l.o.rotateOnWorldAxis(AX.copy(l.w).divideScalar(a), a * dt)
    const over = l.o.position.z < -.775 && l.o.position.z > -1.33, floor = (over && l.o.position.y > .9 ? 1.01 : 0) + l.r
    if (l.o.position.y < floor) { l.o.position.y = floor; if (Math.abs(l.v.y) > .5) l.whole ? SND.click() : SND.brass(); l.v.y *= -.32; l.v.x *= .55; l.v.z *= .55; l.w.multiplyScalar(.4); if (Math.abs(l.v.y) < .25) { l.rest += dt + .1; l.v.set(0, 0, 0); if (l.rest > .4) lieFlat(l) } } l.o.position.x = clamp(l.o.position.x, -W / 2 + .12, W / 2 - .12) }
  for (let i = clouds.length; i--;) { const c = clouds[i]; c.t += dt; const k = c.t / c.life; if (k >= 1) { c.s.removeFromParent(); c.s.material.dispose(); clouds.splice(i, 1); continue } c.s.scale.setScalar(c.size * (1 + k * 2.4)); c.s.position.y += dt * .12; c.s.material.opacity = .45 * (1 - k) }
  starT -= dt; if (starT <= 0) star.visible = false; const d = Math.exp(-dt * 32); flash.intensity *= d; flash2.intensity *= d
}
function lieFlat(l) { // settle on its longest side, facing any way
  const q = l.o.quaternion, ax = l.whole ? V(0, 1, 0) : V(1, 0, 0); ax.applyQuaternion(q); const flat = V(ax.x, 0, ax.z); if (flat.lengthSq() < .01) flat.set(1, 0, 0); q.premultiply(new T.Quaternion().setFromUnitVectors(ax, flat.normalize())) }
let last = performance.now(), frames = 0, fpsT = 0
let paused = false
function frame(now) { const dt = Math.min(.05, (now - last) / 1000); last = now; if (!paused) step(dt); renderer.clear(); if (orbit) renderer.render(hands, orbCam); else { renderer.render(world, cam); if (gun) { renderer.clearDepth(); renderer.render(hands, gunCam) } }
  frames++; fpsT += dt; if (fpsT > .5) { $('fps').textContent = Math.round(frames / fpsT) + ' fps'; frames = 0; fpsT = 0 } }
renderer.setAnimationLoop(frame)
if (new URLSearchParams(location.search).has('debug')) window.__range = { shoot, reload, rack, setOrbit, step, pause: v => { paused = v }, start, inspect, vis, played, sounds: () => Object.keys(BUF).length, audio, aim: v => { aiming = v }, state: () => ({ state, ammo, chamber, locked, score, shots, hits, loose: loose.length, vis: { ...vis }, shown: [1, 2, 3].map(i => +(bones['round_' + i].scale.x > .5)).join('') + '/' + +(bones.round_chamber.scale.x > .5), clip: act?.name, slide: bones.slide?.position.toArray(), mag: bones.magazine?.position.toArray(), aimK }), look: (y, p) => { yaw = y; pitch = p }, slow: v => setSpeed(v), play }
