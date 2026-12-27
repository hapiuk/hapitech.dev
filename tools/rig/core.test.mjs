// node --test tools/rig/core.test.mjs   (uses the real Kindred cats when they're next door, else skips those checks)
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import test from 'node:test'
import { applyOps, Rig, RigError } from './core.mjs'

const CATS = Object.fromEntries(['binky', 'minka'].map(c => [c, new URL(`../../../digital-pet-clone-app/pets/${c}/model.glb`, import.meta.url)]).filter(([, u]) => existsSync(u)))
const far = (a, b) => a.reduce((m, p, i) => Math.max(m, Math.hypot(p[0] - b[i][0], p[1] - b[i][1], p[2] - b[i][2])), 0)
const near = (a, b, max, what) => { const d = far(a, b); assert.ok(d < max, `${what}: moved ${d}`) }
const SPLITS = {
  binky: [['spine_03', 'chest', 'spine_03b'], ['frontHorselink.L', 'frontFoot.L', 'frontWrist.L'], ['tail2', 'tail4', 'tail2b']],
  minka: [['rearHorselink.L', 'rearToe.L', 'rearFoot.L'], ['frontHorselink.R', 'frontToe.R', 'frontFoot.R'], ['spine2', 'spine_03', 'spine2b'], ['hips', 'spine2', 'loin']],
}

for (const [cat, url] of Object.entries(CATS)) {
  const file = readFileSync(url), before = new Rig(file)
  const ops = SPLITS[cat].map(([bone, child, name]) => ({ op: 'split', bone, child, name, at: 0.5, blend: 0.4 }))
  ops.push({ op: 'extend', bone: cat === 'binky' ? 'frontToe.L' : 'rearToe.R', name: 'toeTip', by: [0, 0, 0.03] })
  const out = applyOps(file, ops), after = new Rig(out)

  test(`${cat}: new joints leave every existing animation exactly as it was`, () => {
    assert.equal(after.skin.joints.length, before.skin.joints.length + ops.length)
    near(before.skinned(null, 0), after.skinned(null, 0), 1e-5, 'rest pose')
    before.clips.forEach((clip, i) => { for (const f of [0, 0.31, 0.77]) { const t = before.duration(clip) * f; near(before.skinned(clip, t), after.skinned(after.clips[i], t), 2e-5, clip.name) } })
  })

  test(`${cat}: each new joint really holds skin, and weights still add up to 1`, () => {
    const held = new Map()
    for (const { joints, weights } of after.prims) for (let v = 0; v < weights.length; v += 4) {
      let sum = 0
      for (let k = 0; k < 4; k++) { sum += weights[v + k]; if (weights[v + k] > 0.05) held.set(joints[v + k], (held.get(joints[v + k]) || 0) + 1) }
      assert.ok(Math.abs(sum - 1) < 1e-3, `weights add up to ${sum}`)
    }
    for (const op of ops) { const n = held.get(after.skin.joints.indexOf(after.find(op.name))) || 0; assert.ok(n > 5, `${op.name} holds ${n} points`) }
  })

  test(`${cat}: textures are untouched`, () => {
    const image = r => r.json.images.map(im => { const v = r.json.bufferViews[im.bufferView]; return Buffer.from(r.bin.subarray(v.byteOffset || 0, (v.byteOffset || 0) + v.byteLength)) })
    image(before).forEach((b, i) => assert.ok(b.equals(image(after)[i])))
  })

  test(`${cat}: bending a joint in one clip changes that clip only, and only near the key`, () => {
    const [bone] = SPLITS[cat][0], clip = before.clips.find(c => c.name === 'walk'), end = before.duration(clip), id = [0, 0, 0, 1]
    const keyed = new Rig(applyOps(file, [{ op: 'key', clip: 'walk', bone, t: 0, q: id }, { op: 'key', clip: 'walk', bone, t: end / 2, q: [0.2, 0, 0, 0.98] }, { op: 'key', clip: 'walk', bone, t: end, q: id }]))
    const w = keyed.clips.find(c => c.name === 'walk')
    near(before.skinned(clip, 0), keyed.skinned(w, 0), 1e-4, 'start')
    near(before.skinned(clip, end), keyed.skinned(w, end), 1e-4, 'end')
    assert.ok(far(before.skinned(clip, end / 2), keyed.skinned(w, end / 2)) > 0.05)
    const o = before.clips.findIndex(c => c.name === 'sit'); near(before.skinned(before.clips[o], 0.4), keyed.skinned(keyed.clips[o], 0.4), 2e-5, 'sit')
  })

  test(`${cat}: sharing a bend keeps the end of the chain turned the same way`, () => {
    const [bone, child, name] = SPLITS[cat][0], r = new Rig(applyOps(file, [{ op: 'split', bone, child, name, at: 0.5, share: 0.5 }]))
    const clip = before.clips.find(c => c.name === 'sit'), i = before.clips.indexOf(clip), t = before.duration(clip) / 2
    const a = before.world(clip, t)(before.find(child)), b = r.world(r.clips[i], t)(r.find(child))
    for (const k of [0, 1, 2, 4, 5, 6, 8, 9, 10]) assert.ok(Math.abs(a[k] - b[k]) < 1e-3)
  })

  test(`${cat}: moving a joint keeps the rest pose`, () => {
    near(before.skinned(null, 0), new Rig(applyOps(file, [{ op: 'move', bone: SPLITS[cat][0][0], by: [0, 0.03, -0.02] }])).skinned(null, 0), 1e-5, 'rest pose')
  })

  test(`${cat}: bad changes are refused`, () => {
    for (const op of [{ op: 'split', bone: 'nope', child: 'head', name: 'x' }, { op: 'split', bone: 'root', child: 'head', name: 'x' }, { op: 'rename', bone: 'head', name: 'root' },
      { op: 'rename', bone: 'head', name: '<b>' }, { op: 'key', clip: 'moonwalk', bone: 'head', t: 0, q: [0, 0, 0, 1] }, { op: 'extend', bone: 'head', name: 'x', by: [0, 0, 0] }, { op: 'explode' }]) assert.throws(() => applyOps(file, [op]), RigError)
  })
}
test('not a model', () => assert.throws(() => new Rig(new Uint8Array(40)), RigError))
