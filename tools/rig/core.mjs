// tools/rig/core.mjs: edit the skeleton and animations inside a .glb. No dependencies; runs in the browser and in Node.
//
// The original file is never changed. A "rig edit" is a list of steps (ops) replayed on it:
//   {op:'split', bone, child, at, name, blend, share}  new joint part-way (at: 0-1) along the bone from `bone` to `child`
//   {op:'extend', bone, name, by:[x,y,z], blend}       new joint beyond the end of a chain (a paw tip, tail tip, ear tip)
//   {op:'move', bone, by:[x,y,z]}                      move a joint inside the body (in the joint's own rest axes)
//   {op:'rename', bone, name}
//   {op:'key', clip, bone, t, q:[x,y,z,w]}             bend a joint at time t of a clip, on top of the existing animation
// Bones are addressed by name. Textures and everything else in the file are passed through byte for byte.
//
// Why old animations keep playing: a new joint starts lined up with its parent, and skin weight only moves from the parent
// to it, so nothing changes shape until the new joint itself is bent (by `share` or `key`).

const COMP = { 5120: Int8Array, 5121: Uint8Array, 5122: Int16Array, 5123: Uint16Array, 5125: Uint32Array, 5126: Float32Array }
const SIZE = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 }
export const MAX_OPS = 400

// ---- small maths (column-major matrices, xyzw quaternions)
export const qmul = (a, b) => [a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1], a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
  a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3], a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2]]
export const qinv = q => [-q[0], -q[1], -q[2], q[3]]
export const qnorm = q => { const l = Math.hypot(...q) || 1; return q.map(v => v / l) }
export const qrot = (q, v) => { const r = qmul(qmul(q, [v[0], v[1], v[2], 0]), qinv(q)); return [r[0], r[1], r[2]] }
export function slerp(a, b, t) {
  let d = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]
  if (d < 0) { b = b.map(v => -v); d = -d }
  if (d > 0.9995) return qnorm(a.map((v, i) => v + (b[i] - v) * t))
  const w = Math.acos(d), s = Math.sin(w), x = Math.sin((1 - t) * w) / s, y = Math.sin(t * w) / s
  return a.map((v, i) => v * x + b[i] * y)
}
const add = (a, b) => a.map((v, i) => v + b[i]), sub = (a, b) => a.map((v, i) => v - b[i]), mulv = (a, b) => a.map((v, i) => v * b[i])
export function compose(t, q, s) {
  const [x, y, z, w] = q
  return [(1 - 2 * (y * y + z * z)) * s[0], 2 * (x * y + z * w) * s[0], 2 * (x * z - y * w) * s[0], 0,
    2 * (x * y - z * w) * s[1], (1 - 2 * (x * x + z * z)) * s[1], 2 * (y * z + x * w) * s[1], 0,
    2 * (x * z + y * w) * s[2], 2 * (y * z - x * w) * s[2], (1 - 2 * (x * x + y * y)) * s[2], 0, t[0], t[1], t[2], 1]
}
export function mmul(a, b) {
  const o = new Array(16)
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3]
  return o
}
export const mapply = (m, p) => [0, 1, 2].map(r => m[r] * p[0] + m[4 + r] * p[1] + m[8 + r] * p[2] + m[12 + r])
const shift = v => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, v[0], v[1], v[2], 1]
const smooth = x => { x = Math.min(1, Math.max(0, x)); return x * x * (3 - 2 * x) }

export class RigError extends Error {}
const need = (ok, msg) => { if (!ok) throw new RigError(msg) }

// ---- the file
export class Rig {
  constructor(buffer) {
    const bytes = buffer instanceof Uint8Array ? buffer : new Uint8Array(buffer)
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
    need(bytes.length > 20 && view.getUint32(0, true) === 0x46546c67, 'This is not a .glb file.')
    const jsonLength = view.getUint32(12, true)
    this.json = JSON.parse(new TextDecoder().decode(bytes.subarray(20, 20 + jsonLength)))
    const j = this.json
    need(!(j.extensionsRequired || []).some(e => /draco|meshopt|quantization/i.test(e)), 'This is the squashed, in-game copy of the model. Open the full-size one instead.')
    need(j.skins?.length === 1, j.skins?.length ? 'Models with more than one skeleton are not supported yet.' : 'This model has no skeleton yet, so there is nothing to edit.')
    need((j.buffers || []).length === 1 && !j.buffers[0].uri, 'This model keeps its data in separate files, which is not supported.')
    const at = 20 + jsonLength
    this.bin = bytes.slice(at + 8, at + 8 + view.getUint32(at, true))   // our own copy
    this.extra = []; this.extraLength = 0
    this.skin = j.skins[0]
    this.parent = new Map(); j.nodes.forEach((n, i) => (n.children || []).forEach(c => this.parent.set(c, i)))
    for (const i of this.skin.joints) need(!j.nodes[i].matrix, 'This skeleton stores its joints as matrices, which is not supported.')
    this.ibm = this.skin.joints.map((_, i) => Array.from(this.read(this.skin.inverseBindMatrices).subarray(i * 16, i * 16 + 16)))
    this.prims = j.meshes.flatMap(m => m.primitives).filter(p => p.attributes.JOINTS_0 !== undefined).map(p => {
      need(p.attributes.JOINTS_1 === undefined, 'This model uses more than four joints per point, which is not supported yet.')
      return { p, pos: this.read(p.attributes.POSITION), joints: Uint16Array.from(this.read(p.attributes.JOINTS_0)), weights: this.weights(p.attributes.WEIGHTS_0) }
    })
    this.clips = (j.animations || []).map((a, i) => ({ a, name: a.name || `clip ${i + 1}`,
      tracks: a.channels.map(c => {
        const s = a.samplers[c.sampler]
        need((s.interpolation || 'LINEAR') !== 'CUBICSPLINE', 'This animation uses curves, which are not supported yet.')
        return { node: c.target.node, path: c.target.path, mode: s.interpolation || 'LINEAR', times: Float32Array.from(this.read(s.input)),
          values: c.target.path === 'weights' ? null : Float64Array.from(this.read(s.output)), channel: c, sampler: s }
      }) }))
    this.keys = new Map()
  }

  /** A tightly packed copy of an accessor (handles interleaved buffers). */
  read(index) {
    const a = this.json.accessors[index], v = this.json.bufferViews[a.bufferView], T = COMP[a.componentType], n = SIZE[a.type]
    need(!a.sparse && v, 'This model packs its data in a way that is not supported.')
    const out = new T(a.count * n), stride = v.byteStride || n * T.BYTES_PER_ELEMENT, start = (v.byteOffset || 0) + (a.byteOffset || 0)
    const view = new DataView(this.bin.buffer, this.bin.byteOffset + start)
    const get = { 5120: 'getInt8', 5121: 'getUint8', 5122: 'getInt16', 5123: 'getUint16', 5125: 'getUint32', 5126: 'getFloat32' }[a.componentType]
    for (let i = 0; i < a.count; i++) for (let k = 0; k < n; k++) out[i * n + k] = view[get](i * stride + k * T.BYTES_PER_ELEMENT, true)
    return out
  }
  weights(index) {
    const a = this.json.accessors[index], raw = this.read(index), max = { 5121: 255, 5123: 65535 }[a.componentType] || 1
    return Float32Array.from(raw, v => v / max)
  }

  node(i) { const n = this.json.nodes[i]; return { t: n.translation || [0, 0, 0], q: n.rotation || [0, 0, 0, 1], s: n.scale || [1, 1, 1] } }
  bones() {
    return this.skin.joints.map((i, slot) => ({ name: this.json.nodes[i].name, node: i, slot, parent: this.skin.joints.includes(this.parent.get(i)) ? this.json.nodes[this.parent.get(i)].name : null,
      children: (this.json.nodes[i].children || []).filter(c => this.skin.joints.includes(c)).map(c => this.json.nodes[c].name) }))
  }
  find(name) {
    const i = this.skin.joints.find(n => this.json.nodes[n].name === name)
    need(i !== undefined, `There is no joint called "${name}".`)
    return i
  }
  freshName(name) {
    name = String(name || '').trim()
    need(/^[\w.\- ]{1,60}$/.test(name), 'Joint names can use letters, numbers, spaces, dots, dashes and underscores.')
    need(!this.json.nodes.some(n => n.name === name), `There is already a joint called "${name}".`)
    return name
  }

  /** Move skin weight from joint `from` to joint `to`; how(p) says how much (0-1) for a point, in from's own space. */
  reweight(from, to, how) {
    const a = this.skin.joints.indexOf(from), b = this.skin.joints.indexOf(to), m = this.ibm[a]
    let moved = 0
    for (const { pos, joints, weights } of this.prims) for (let v = 0; v < pos.length / 3; v++) {
      let slot = -1, spare = -1
      for (let k = 0; k < 4; k++) { const i = v * 4 + k; if (joints[i] === a && weights[i] > 0) slot = i; else if (!(weights[i] > 0)) spare = i }
      if (slot < 0) continue
      const f = how(mapply(m, [pos[v * 3], pos[v * 3 + 1], pos[v * 3 + 2]]))
      if (f <= 0.001) continue
      moved++
      if (f >= 0.999 || (spare < 0 && f >= 0.5)) joints[slot] = b            // all of it (or no room for a fifth: nearest wins)
      else if (spare >= 0) { joints[spare] = b; weights[spare] = weights[slot] * f; weights[slot] *= 1 - f }
    }
    return moved
  }

  addJoint(name, parent, t) {
    const i = this.json.nodes.push({ name, translation: t, rotation: [0, 0, 0, 1], scale: [1, 1, 1] }) - 1
    const p = this.json.nodes[parent]
    p.children = [...(p.children || []), i]; this.parent.set(i, parent)
    this.skin.joints.push(i)
    this.ibm.push(mmul(shift(t.map(v => -v)), this.ibm[this.skin.joints.indexOf(parent)]))
    return i
  }

  apply(op) {
    need(op && typeof op === 'object', 'That change is not readable.')
    const fn = { split: this.split, extend: this.extend, move: this.move, rename: this.rename, key: this.key }[op.op]
    need(fn, `Unknown change "${op.op}".`)
    fn.call(this, op)
    return this
  }

  split({ bone, child, at = 0.5, name, blend = 0.25, share = 0 }) {
    const B = this.find(bone), C = this.find(child), J = this.json
    need(this.parent.get(C) === B, `"${child}" is not joined to "${bone}".`)
    need(at >= 0.05 && at <= 0.95, 'Place the new joint between the two ends.')
    const c = this.node(C).t, len2 = c[0] ** 2 + c[1] ** 2 + c[2] ** 2
    need(len2 > 1e-10, 'These two joints are in the same place.')
    const n = c.map(v => v * at), N = this.addJoint(this.freshName(name), B, n)
    J.nodes[B].children = J.nodes[B].children.filter(i => i !== C)
    J.nodes[N].children = [C]; this.parent.set(C, N)
    J.nodes[C].translation = sub(c, n)
    for (const clip of this.clips) for (const t of clip.tracks) if (t.node === C && t.path === 'translation')
      for (let i = 0; i < t.values.length; i += 3) for (let k = 0; k < 3; k++) t.values[i + k] -= n[k]
    // points are shared out by how far along the bone they sit, blended over `blend` of its length
    this.reweight(B, N, p => smooth(((p[0] * c[0] + p[1] * c[1] + p[2] * c[2]) / len2 - at) / Math.max(blend, 0.01) + 0.5))
    if (share > 0) this.shareBend(C, N, Math.min(1, share))
  }

  /** Let joint N take part of joint C's bend in every clip, so a sharp fold at C becomes a curve through N and C. */
  shareBend(C, N, share) {
    const rest = qnorm(this.node(C).q)
    for (const clip of this.clips) {
      const rot = clip.tracks.find(t => t.node === C && t.path === 'rotation')
      if (!rot) continue
      const out = new Float64Array(rot.values.length)
      for (let i = 0; i < rot.values.length; i += 4) {
        const c = qnorm(Array.from(rot.values.subarray(i, i + 4)))
        const n = slerp([0, 0, 0, 1], qmul(c, qinv(rest)), share)
        out.set(n, i); rot.values.set(qmul(qinv(n), c), i)
      }
      clip.tracks.push({ node: N, path: 'rotation', mode: rot.mode, times: rot.times, values: out })
    }
  }

  extend({ bone, name, by, blend = 0.5 }) {
    const B = this.find(bone)
    need(Array.isArray(by) && by.length === 3 && by.every(Number.isFinite), 'Say where the new joint goes.')
    const len2 = by[0] ** 2 + by[1] ** 2 + by[2] ** 2
    need(len2 > 1e-10, 'Move the new joint away from the old one.')
    const N = this.addJoint(this.freshName(name), B, [...by])
    this.reweight(B, N, p => smooth(((p[0] * by[0] + p[1] * by[1] + p[2] * by[2]) / len2 - 1) / Math.max(blend, 0.01) + 0.5))
  }

  move({ bone, by }) {
    const B = this.find(bone)
    need(Array.isArray(by) && by.length === 3 && by.every(Number.isFinite), 'Say where to move the joint.')
    const { q, s } = this.node(B), slot = this.skin.joints.indexOf(B)
    // where the joint sits in its parent; its children and the skin stay put
    const nudge = (i, d) => {
      this.json.nodes[i].translation = add(this.node(i).t, d)
      for (const clip of this.clips) for (const t of clip.tracks) if (t.node === i && t.path === 'translation')
        for (let k = 0; k < t.values.length; k++) t.values[k] += d[k % 3]
    }
    nudge(B, qrot(q, mulv(by, s)))
    for (const c of this.json.nodes[B].children || []) nudge(c, by.map(v => -v))
    this.ibm[slot] = mmul(shift(by.map(v => -v)), this.ibm[slot])
  }

  rename({ bone, name }) { const i = this.find(bone); this.json.nodes[i].name = this.freshName(name) }

  key({ clip, bone, t, q }) {
    const c = this.clips.find(x => x.name === clip)
    need(c, `There is no animation called "${clip}".`)
    const node = this.find(bone)
    need(Number.isFinite(t) && t >= 0 && Array.isArray(q) && q.length === 4 && q.every(Number.isFinite) && Math.hypot(...q) > 0.01, 'That pose is not readable.')
    const id = `${clip}\0${node}`, list = this.keys.get(id) || { c, node, at: [] }
    list.at = list.at.filter(k => Math.abs(k.t - t) > 1e-4).concat({ t, q: qnorm(q) }).sort((a, b) => a.t - b.t)
    this.keys.set(id, list)
  }

  duration(clip) { return Math.max(0, ...clip.tracks.map(t => t.times[t.times.length - 1] || 0)) }

  /** Blend the hand-made bends into the animation tracks (30 steps a second). */
  bake() {
    for (const { c, node, at } of this.keys.values()) {
      const old = c.tracks.find(t => t.node === node && t.path === 'rotation'), end = Math.max(this.duration(c), at[at.length - 1].t)
      const rest = this.node(node).q, times = new Set(old ? Array.from(old.times) : [])
      for (let f = 0; f <= Math.ceil(end * 30); f++) times.add(Math.min(end, f / 30))
      at.forEach(k => times.add(k.t))
      const T = Float32Array.from([...new Set(Array.from(times, Math.fround))].sort((a, b) => a - b)), V = new Float64Array(T.length * 4)
      T.forEach((t, i) => {
        const k = at.findIndex(x => x.t >= t), bend = k === 0 ? at[0].q : k < 0 ? at[at.length - 1].q
          : slerp(at[k - 1].q, at[k].q, smooth((t - at[k - 1].t) / (at[k].t - at[k - 1].t)))
        V.set(qnorm(qmul(old ? sample(old, t) : rest, bend)), i * 4)
      })
      if (old) { old.times = T; old.values = V; old.mode = 'LINEAR'; old.own = true } else c.tracks.push({ node, path: 'rotation', mode: 'LINEAR', times: T, values: V })
    }
    this.keys.clear()
  }

  push(array, type, target, minmax) {
    const bytes = new Uint8Array(array.buffer, array.byteOffset, array.byteLength), pad = (4 - (bytes.length % 4)) % 4, start = this.bin.length + ((4 - (this.bin.length % 4)) % 4)
    const view = { buffer: 0, byteOffset: start + this.extraLength, byteLength: bytes.length }; if (target) view.target = target
    this.extra.push(bytes, new Uint8Array(pad)); this.extraLength += bytes.length + pad
    const acc = { bufferView: this.json.bufferViews.push(view) - 1, componentType: Number(Object.keys(COMP).find(k => COMP[k] === array.constructor)), count: array.length / SIZE[type], type }
    if (minmax) { let lo = Infinity, hi = -Infinity; for (const v of array) { lo = Math.min(lo, v); hi = Math.max(hi, v) } acc.min = [lo]; acc.max = [hi] }
    return this.json.accessors.push(acc) - 1
  }

  /** Bytes of the edited .glb. Call once, after every change. */
  save() {
    this.bake()
    const j = this.json
    this.skin.inverseBindMatrices = this.push(Float32Array.from(this.ibm.flat()), 'MAT4')
    for (const { p, joints, weights } of this.prims) {
      p.attributes = { ...p.attributes, JOINTS_0: this.push(joints, 'VEC4', 34962), WEIGHTS_0: this.push(weights, 'VEC4', 34962) }
    }
    const inputs = new Map()
    for (const { a, tracks } of this.clips) {
      const samplers = [], channels = []
      for (const t of tracks) {
        if (!t.values) { channels.push({ ...t.channel, sampler: samplers.push(t.sampler) - 1 }); continue }
        const id = t.times.join(); if (!inputs.has(id)) inputs.set(id, this.push(t.times, 'SCALAR', undefined, true))
        samplers.push({ input: inputs.get(id), interpolation: t.mode, output: this.push(Float32Array.from(t.values), t.path === 'rotation' ? 'VEC4' : 'VEC3') })
        channels.push({ sampler: samplers.length - 1, target: { node: t.node, path: t.path } })
      }
      a.samplers = samplers; a.channels = channels
    }
    const gap = (4 - (this.bin.length % 4)) % 4, binLength = this.bin.length + gap + this.extraLength
    j.buffers[0].byteLength = binLength
    let text = new TextEncoder().encode(JSON.stringify(j)); const tp = (4 - (text.length % 4)) % 4
    const out = new Uint8Array(12 + 8 + text.length + tp + 8 + binLength), v = new DataView(out.buffer)
    v.setUint32(0, 0x46546c67, true); v.setUint32(4, 2, true); v.setUint32(8, out.length, true)
    v.setUint32(12, text.length + tp, true); v.setUint32(16, 0x4e4f534a, true); out.set(text, 20); out.fill(32, 20 + text.length, 20 + text.length + tp)
    let o = 20 + text.length + tp; v.setUint32(o, binLength, true); v.setUint32(o + 4, 0x004e4942, true); o += 8
    out.set(this.bin, o); o += this.bin.length + gap
    for (const b of this.extra) { out.set(b, o); o += b.length }
    return out
  }

  // ---- posing (used by the tests)
  world(clip, time) {
    const pose = this.json.nodes.map((_, i) => this.node(i))
    if (clip) for (const t of clip.tracks) if (t.values) pose[t.node] = { ...pose[t.node], [{ translation: 't', rotation: 'q', scale: 's' }[t.path]]: sample(t, time) }
    const memo = new Map(), get = i => {
      if (!memo.has(i)) { const m = compose(pose[i].t, qnorm(pose[i].q), pose[i].s); memo.set(i, this.parent.has(i) ? mmul(get(this.parent.get(i)), m) : m) }
      return memo.get(i)
    }
    return get
  }
  skinned(clip, time) {
    const get = this.world(clip, time), M = this.skin.joints.map((n, i) => mmul(get(n), this.ibm[i])), out = []
    for (const { pos, joints, weights } of this.prims) for (let v = 0; v < pos.length / 3; v++) {
      const p = [pos[v * 3], pos[v * 3 + 1], pos[v * 3 + 2]], r = [0, 0, 0]
      for (let k = 0; k < 4; k++) { const w = weights[v * 4 + k]; if (w > 0) { const q = mapply(M[joints[v * 4 + k]], p); for (let i = 0; i < 3; i++) r[i] += q[i] * w } }
      out.push(r)
    }
    return out
  }
}

export function sample(t, time) {
  const n = t.path === 'rotation' ? 4 : 3, T = t.times, at = i => Array.from(t.values.subarray(i * n, i * n + n))
  if (time <= T[0]) return at(0)
  if (time >= T[T.length - 1]) return at(T.length - 1)
  let i = 1; while (T[i] < time) i++
  if (t.mode === 'STEP') return T[i] === time ? at(i) : at(i - 1)
  const f = (time - T[i - 1]) / (T[i] - T[i - 1]), a = at(i - 1), b = at(i)
  return n === 4 ? slerp(a, b, f) : a.map((v, k) => v + (b[k] - v) * f)
}

/** Replay a list of changes on a .glb and return the new file's bytes. */
export function applyOps(buffer, ops) {
  need(Array.isArray(ops) && ops.length <= MAX_OPS, 'Too many changes in one edit.')
  const rig = new Rig(buffer)
  for (const op of ops) rig.apply(op)
  return rig.save()
}
