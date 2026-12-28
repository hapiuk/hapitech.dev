// The Rig studio screen (templates/admin/assets/rig.html). All editing goes through core.mjs: every change adds a step, and the
// model shown is always the original with every step replayed on it, so undo is just dropping the last step.
// A model with no animations (or not exactly one skeleton) has nothing to edit, so it opens as a plain preview: turn, zoom, move.
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js'
import { applyOps, qinv, qrot, Rig } from './core.mjs'

const root = document.getElementById('studio'), $ = s => root.querySelector(s)
const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids.filter(k => k != null)); return n }
const msg = (text, bad) => { const m = $('[data-msg]'); m.textContent = text; m.hidden = !text; m.classList.toggle('is-bad', !!bad) }
const saved = JSON.parse(document.getElementById('savedRigs').textContent)
const token = document.querySelector('meta[name="csrf-token"]').content

let original, ops = [], rig, model, bones = new Map(), dots, lines, mixer, action, clipName = '', playing = true, selected = null, name = '', dirty = false
const bend = { x: 0, y: 0, z: 0 }, still = matchMedia('(prefers-reduced-motion: reduce)').matches

const canvas = $('[data-canvas]'), scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(35, 1, 0.01, 500)
let renderer, controls
const clock = new THREE.Clock(), ray = new THREE.Raycaster(), v = new THREE.Vector3(), q = new THREE.Quaternion(), e = new THREE.Euler()

function stage() {
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); canvas.append(renderer.domElement)
  controls = new OrbitControls(camera, renderer.domElement)
  scene.add(new THREE.HemisphereLight(0xffffff, 0x555560, 2.4))
  const sun = new THREE.DirectionalLight(0xffffff, 2.2); sun.position.set(2, 4, 3); scene.add(sun)
  new ResizeObserver(() => { const w = canvas.clientWidth, h = canvas.clientHeight; if (!w || !h) return; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix() }).observe(canvas)
  let down = null
  renderer.domElement.addEventListener('pointerdown', ev => { down = [ev.clientX, ev.clientY] })
  renderer.domElement.addEventListener('pointerup', ev => { if (down && Math.hypot(ev.clientX - down[0], ev.clientY - down[1]) < 5) pick(ev) })
  renderer.setAnimationLoop(frame)
}

function pick(ev) {
  if (!dots?.visible) return
  const r = renderer.domElement.getBoundingClientRect(); let best = null, near = 18
  for (const [n, b] of bones) {
    b.getWorldPosition(v).project(camera)
    const d = Math.hypot((v.x + 1) / 2 * r.width - (ev.clientX - r.left), (1 - v.y) / 2 * r.height - (ev.clientY - r.top))
    if (v.z < 1 && d < near) { near = d; best = n }
  }
  if (best) select(best)
}

function frame() {
  const dt = clock.getDelta()
  if (!model) return
  if (mixer) {
    mixer.update(playing ? dt * Number($('[data-speed]').value) : 0)
    if (action) { const d = action.getClip().duration || 1; if (document.activeElement !== $('[data-time]') || playing) $('[data-time]').value = action.time / d; $('[data-clock]').textContent = `${action.time.toFixed(2)}s / ${d.toFixed(2)}s` }
  }
  if (!rig) { controls.update(); renderer.render(scene, camera); return }      // plain preview
  // the bend being tried out, on top of the animation; taken off again after drawing
  const b = selected && bones.get(selected), was = b && b.quaternion.clone()
  if (b) b.quaternion.multiply(bendQ())
  model.updateMatrixWorld(true)
  const p = dots.geometry.attributes.position, c = dots.geometry.attributes.color, l = lines.geometry.attributes.position
  let i = 0, k = 0
  for (const [n, bone] of bones) {
    bone.getWorldPosition(v); p.setXYZ(i, v.x, v.y, v.z); n === selected ? c.setXYZ(i, 1, 0.55, 0.1) : c.setXYZ(i, 0.35, 0.6, 1); i++
    const up = bone.userData.up && bones.get(bone.userData.up)
    if (up) { l.setXYZ(k++, v.x, v.y, v.z); up.getWorldPosition(v); l.setXYZ(k++, v.x, v.y, v.z) }
  }
  p.needsUpdate = c.needsUpdate = l.needsUpdate = true
  controls.update(); renderer.render(scene, camera)
  if (b) b.quaternion.copy(was)
}
const bendQ = () => q.setFromEuler(e.set(bend.x * Math.PI / 180, bend.y * Math.PI / 180, bend.z * Math.PI / 180))

function frameUp() {
  model.updateMatrixWorld(true)
  const box = new THREE.Box3().setFromObject(model, true), size = box.getSize(new THREE.Vector3()).length() || 1; box.getCenter(controls.target)
  camera.near = size / 100; camera.far = size * 50; camera.position.copy(controls.target).add(new THREE.Vector3(1.1, 0.45, 1.1).multiplyScalar(size * Math.max(1, 1.25 / camera.aspect))); camera.updateProjectionMatrix()
}

const editable = bytes => {
  const d = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  if (bytes.length < 20 || d.getUint32(0, true) !== 0x46546c67) throw new Error('This isn\'t a .glb model.')
  const j = JSON.parse(new TextDecoder().decode(bytes.subarray(20, 20 + d.getUint32(12, true))))
  const squashed = (j.extensionsRequired || []).some(e => /draco|meshopt|quantization/i.test(e))      // an in-game copy: look, don't edit
  return !!(!squashed && j.skins?.length === 1 && j.animations?.length)
}
async function preview() {
  const gltf = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(original.buffer, '')
  model = gltf.scene; scene.add(model); frameUp()
  if (!gltf.animations.length) return
  model.traverse(n => { n.frustumCulled = false })
  mixer = new THREE.AnimationMixer(model); model.userData.clips = gltf.animations
  const names = gltf.animations.map(c => c.name)
  $('[data-clip]').replaceChildren(...names.map(n => el('option', { value: n, textContent: n })))
  clipName = names.includes('walk') ? 'walk' : names[0]; $('[data-clip]').value = clipName
  $('[data-bones]').closest('label').hidden = true; $('[data-play]').hidden = false
  start()
}

function forget(o) { o.traverse(n => { n.geometry?.dispose(); for (const m of [n.material].flat().filter(Boolean)) { for (const t of Object.values(m)) if (t?.isTexture) t.dispose(); m.dispose() } }); scene.remove(o) }

let turn = 0
async function show(first) {
  const mine = ++turn, bytes = applyOps(original, ops), gltf = await new GLTFLoader().parseAsync(bytes.buffer, '')
  if (mine !== turn) return
  const time = action?.time || 0
  rig = new Rig(bytes)                                  // the joints as they are now
  if (model) forget(model); if (dots) { forget(dots); forget(lines) }
  model = gltf.scene; scene.add(model); model.traverse(n => { n.frustumCulled = false })
  // three.js tidies up names ("Toe.L" becomes "ToeL"), so match joints by their position in the file
  const byNode = new Map(); gltf.parser.associations.forEach((a, o) => { if (a?.nodes !== undefined) byNode.set(a.nodes, o) })
  bones = new Map(rig.bones().map(b => { const o = byNode.get(b.node); o.userData.up = b.parent; return [b.name, o] }))
  const mk = n => new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(new Float32Array(n * 3), 3))
  dots = new THREE.Points(mk(bones.size).setAttribute('color', new THREE.BufferAttribute(new Float32Array(bones.size * 3), 3)), new THREE.PointsMaterial({ size: 9, sizeAttenuation: false, vertexColors: true, depthTest: false }))
  lines = new THREE.LineSegments(mk(bones.size * 2), new THREE.LineBasicMaterial({ color: 0x9db8ff, depthTest: false, transparent: true, opacity: 0.6 }))
  for (const o of [lines, dots]) { o.renderOrder = 9; o.frustumCulled = false; o.visible = $('[data-bones]').checked; scene.add(o) }
  mixer = new THREE.AnimationMixer(model); model.userData.clips = gltf.animations; action = null
  if (first) {
    frameUp()
    $('[data-clip]').replaceChildren(el('option', { value: '', textContent: 'Rest pose' }), ...rig.clips.map(c => el('option', { value: c.name, textContent: c.name })))
    clipName = rig.clips.some(c => c.name === 'walk') ? 'walk' : rig.clips[0]?.name || ''; $('[data-clip]').value = clipName
    $('[data-play]').hidden = false
  }
  start(time)
  if (!bones.has(selected)) selected = null
  panel()
}

function start(time = 0) {
  mixer.stopAllAction(); action = null
  const i = model.userData.clips.findIndex(c => c.name === clipName)
  if (i >= 0) { action = mixer.clipAction(model.userData.clips[i]); action.play(); action.time = Math.min(time, action.getClip().duration) }
}
function play(on) { playing = on; $('[data-toggle]').textContent = on ? 'Pause' : 'Play' }

async function change(...more) {
  const before = ops
  ops = [...ops, ...more]
  try { applyOps(original, ops) } catch (err) { ops = before; msg(err.message, true); return false }
  dirty = true; bend.x = bend.y = bend.z = 0; msg('')
  await show(); return true
}
async function undo(to = ops.length - 1) { ops = ops.slice(0, to); dirty = true; bend.x = bend.y = bend.z = 0; msg(''); await show() }

function select(n) { selected = n; bend.x = bend.y = bend.z = 0; panel() }
const fresh = base => { let n = base, i = 2; while (rig.json.nodes.some(x => x.name === n)) n = base + i++; return n }
const between = (a, b) => { const side = (b.match(/[._]?[LR]$/) || [''])[0]; return fresh(a.replace(/[._]?[LR]$/, '') + '_mid' + side) }

// ---- the panel
const field = (label, input, out) => el('label', { className: 'field' }, el('span', {}, label, out || null), input)
function slider(min, max, step, value, on, unit = '') {
  const out = el('output', { textContent: value + unit }), i = el('input', { type: 'range', min, max, step, value })
  i.addEventListener('input', () => { out.textContent = i.value + unit; on?.(Number(i.value)) })
  return [i, out]
}
const button = (text, on, kind = 'btn--ghost') => el('button', { type: 'button', className: `btn btn--sm ${kind}`, textContent: text, onclick: on })
const box = (title, open, ...kids) => { const d = el('details', { className: 'rigbox', open: opened.has(title) ? opened.get(title) : open }, el('summary', { textContent: title }), el('div', { className: 'stack' }, ...kids)); d.addEventListener('toggle', () => opened.set(title, d.open)); return d }
const opened = new Map()

function quick() {
  const all = rig.bones(), get = n => all.find(b => b.name === n), out = { 'Bendier spine': [], 'Paw joints': [], 'Smoother tail': [] }
  for (const b of all) for (const c of b.children) {
    if (/_mid/.test(b.name + c)) continue
    const add = (k, extra) => out[k].push({ op: 'split', bone: b.name, child: c, at: 0.5, blend: 0.5, name: between(b.name, c), ...extra })
    if (/spine|hips|pelvis/i.test(b.name) && /spine|chest/i.test(c)) add('Bendier spine', { share: 0.5 })
    else if (/horselink|ankle|foot|paw/i.test(b.name) && /toe|foot|paw/i.test(c)) add('Paw joints')
    else if (/tail/i.test(b.name) && /tail/i.test(c)) add('Smoother tail', { share: 0.5 })
  }
  const taken = new Set()
  for (const list of Object.values(out)) for (const o of list) { while (taken.has(o.name)) o.name = o.name.replace(/(\d*)([._][LR])?$/, (_, n, lr = '') => (Number(n) || 1) + 1 + lr); taken.add(o.name) }
  return Object.entries(out).filter(([, l]) => l.length).map(([label, list]) => button(`${label} (+${list.length})`, () => change(...list)))
}

const say = o => ({ split: `Joint ${o.name} between ${o.bone} and ${o.child}`, extend: `Joint ${o.name} after ${o.bone}`, move: `Moved ${o.bone}`, rename: `${o.bone} renamed ${o.name}`,
  key: `Bend ${o.bone} in ${o.clip} at ${Number(o.t).toFixed(2)}s` }[o.op] || o.op)

function panel() {
  const side = $('[data-side]'), at = side.scrollTop, all = rig.bones(), b = all.find(x => x.name === selected)
  const pickBone = el('select', { onchange: ev => select(ev.target.value || null) }, el('option', { value: '', textContent: 'Choose, or click one on the model' }), ...all.map(x => el('option', { value: x.name, textContent: x.name, selected: x.name === selected })))
  const parts = [field(`Joint (${all.length} in total)`, pickBone)]
  const q1 = quick(); if (q1.length) parts.push(box('Quick start', true, el('p', { className: 'small muted', textContent: 'Adds joints in the usual places. Spine and tail joints share the existing movement straight away; paw joints stay still until you bend them.' }), el('div', { className: 'row' }, ...q1)))
  if (b) {
    const L = rig.node(b.node), long = Math.hypot(...L.t) || 0.05
    const sl = ['x', 'y', 'z'].map(k => field({ x: 'Bend', y: 'Twist', z: 'Sideways' }[k], ...slider(-90, 90, 1, bend[k], n => { bend[k] = n; if (playing && clipName) play(false) }, '°')))
    const all0 = () => !bend.x && !bend.y && !bend.z
    parts.push(box('Bend it', true, ...sl, el('div', { className: 'row' },
      clipName ? button('Set at this moment', () => { const t = action.time; bendQ(); change({ op: 'key', clip: clipName, bone: selected, t, q: [q.x, q.y, q.z, q.w] }).then(() => play(false)) }, '') : null,
      clipName ? button('Set from here to the end', () => {
        const t = action.time, d = action.getClip().duration; bendQ(); const Q = [q.x, q.y, q.z, q.w]
        change({ op: 'key', clip: clipName, bone: selected, t, q: Q }, { op: 'key', clip: clipName, bone: selected, t: d, q: Q }).then(() => play(false)) }) : null,
      button('Reset', () => { bend.x = bend.y = bend.z = 0; panel() })),
      el('p', { className: 'small muted', textContent: clipName ? 'Pause where you want the change, bend the joint, then set it. The movement blends between the moments you set. To limit a change, also set a moment with no bend before and after it.' : 'This only tries the bend. Choose an animation to keep one.' })))
    if (b.children.length) {
      let atV = 50, bl = 40, sh = 0
      const child = el('select', {}, ...b.children.map(c => el('option', { value: c, textContent: c }))), nm = el('input', { value: between(b.name, b.children[0]), maxLength: 60 })
      child.onchange = () => { nm.value = between(b.name, child.value) }
      parts.push(box('Add a joint part-way', true, field('Towards', child), field('Position', ...slider(5, 95, 1, atV, n => { atV = n }, '%')), field('Softness of the bend', ...slider(0, 100, 5, bl, n => { bl = n }, '%')),
        field('Take some of the next joint\'s movement', ...slider(0, 100, 5, sh, n => { sh = n }, '%')), field('Name', nm),
        button('Add joint', async () => { const n = nm.value.trim(); if (await change({ op: 'split', bone: b.name, child: child.value, at: atV / 100, blend: bl / 100, share: sh / 100, name: n })) select(n) }, '')))
    }
    let far = 60
    const tip = el('input', { value: fresh(b.name.replace(/[._]?[LR]$/, '') + '_tip' + (b.name.match(/[._]?[LR]$/) || [''])[0]), maxLength: 60 })
    parts.push(box('Add a joint at the end', !b.children.length, field('Distance', ...slider(10, 200, 5, far, n => { far = n }, '%')), field('Name', tip), button('Add joint', async () => {
      const dir = qrot(qinv(L.q), L.t).map((x, i) => x / long * long * far / 100 / L.s[i]), n = tip.value.trim()
      if (await change({ op: 'extend', bone: b.name, by: dir, name: n, blend: 0.5 })) select(n) }, '')))
    const by = [0, 0, 0]
    parts.push(box('Move or rename', false, ...['Left / right', 'Along', 'Front / back'].map((t, i) => field(t, ...slider(-50, 50, 1, 0, n => { by[i] = n / 100 * long }, '%'))), button('Move joint', () => change({ op: 'move', bone: b.name, by: [...by] })),
      (() => { const i = el('input', { value: b.name, maxLength: 60 }); return el('div', { className: 'stack' }, field('Name', i), button('Rename', async () => { const n = i.value.trim(); if (n !== b.name && await change({ op: 'rename', bone: b.name, name: n })) select(n) })) })()))
  }
  parts.push(box(`Changes (${ops.length})`, true, ops.length ? el('ol', { className: 'steps' }, ...ops.map(o => el('li', { textContent: say(o) }))) : el('p', { className: 'small muted', textContent: 'No changes yet.' }),
    ops.length ? el('div', { className: 'row' }, button('Undo last', () => undo()), button('Start again', () => { if (confirm('Remove every change?')) undo(0) })) : null))
  const title = el('input', { value: name, maxLength: 120, placeholder: 'e.g. Bendier spine', oninput: ev => { name = ev.target.value } })
  const load = saved.length ? field('Open a saved edit', el('select', { onchange: ev => { const s = saved.find(x => String(x.id) === ev.target.value); if (s && (!dirty || confirm('Lose the changes you haven\'t saved?'))) open(s) } }, el('option', { value: '', textContent: 'Choose' }), ...saved.map(s => el('option', { value: s.id, textContent: s.name })))) : null
  parts.push(box('Save', true, load, field('Name', title), el('div', { className: 'row' }, button('Save', save, ''), button('Download new model', download))))
  side.replaceChildren(...parts); side.hidden = false; side.scrollTop = at
}

async function open(s) { ops = s.ops; name = s.name; await show(); dirty = false }
async function save() {
  try {
    const res = await fetch(root.dataset.save, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': token }, body: JSON.stringify({ name, ops }) }), d = await res.json()
    msg(d.message, !d.ok); if (!d.ok) return
    dirty = false; const old = saved.find(x => x.id === d.id); old ? Object.assign(old, { ops, name }) : saved.push({ id: d.id, name, ops }); panel()
  } catch { msg('Couldn\'t save. Check your connection and try again.', true) }
}
function download() {
  const url = URL.createObjectURL(new Blob([applyOps(original, ops)], { type: 'model/gltf-binary' }))
  el('a', { href: url, download: root.dataset.file.replace(/\.glb$/i, '') + '-rigged.glb' }).click(); setTimeout(() => URL.revokeObjectURL(url), 5000)
}

$('[data-toggle]').onclick = () => play(!playing)
$('[data-clip]').onchange = ev => { clipName = ev.target.value; start(); if (rig) panel() }
$('[data-time]').oninput = ev => { play(false); if (action) action.time = Number(ev.target.value) * action.getClip().duration }
$('[data-bones]').onchange = ev => { if (dots) dots.visible = lines.visible = ev.target.checked }
document.querySelector('[data-go]')?.addEventListener('change', ev => { location.href = ev.target.value })
addEventListener('beforeunload', ev => { if (dirty) ev.preventDefault() })

try {
  const res = await fetch(root.dataset.model)
  if (!res.ok) throw new Error('The model file couldn\'t be loaded.')
  original = new Uint8Array(await res.arrayBuffer())
  const edit = editable(original)
  root.classList.toggle('is-preview', !edit)
  if (edit) new Rig(original)
  stage(); if (still) play(false)
  if (edit) {
    const s = saved.find(x => String(x.id) === root.dataset.open); if (s) { ops = s.ops; name = s.name }
    await show(true)
  } else await preview()
  msg('')
  root.dataset.ready = '1'
} catch (err) { msg(err.message, true) }
