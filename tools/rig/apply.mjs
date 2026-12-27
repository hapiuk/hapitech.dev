#!/usr/bin/env node
// Make a new .glb from a model and a rig edit saved in the dashboard ("Download steps").
//   node tools/rig/apply.mjs model.glb edit.json new-model.glb
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { applyOps } from './core.mjs'
const [model, edit, out] = process.argv.slice(2)
if (!out) { console.error('Use: node tools/rig/apply.mjs model.glb edit.json new-model.glb'); process.exit(2) }
if (existsSync(out)) { console.error(`${out} already exists. Choose a new name.`); process.exit(2) }
const data = JSON.parse(readFileSync(edit, 'utf8')), ops = Array.isArray(data) ? data : data.ops
writeFileSync(out, applyOps(readFileSync(model), ops))
console.log(`Wrote ${out} with ${ops.length} change${ops.length === 1 ? '' : 's'}.`)
