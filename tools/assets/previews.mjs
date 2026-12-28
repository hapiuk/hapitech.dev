#!/usr/bin/env node
// node tools/assets/previews.mjs <folder>: draw a picture of every .glb in the folder that has none yet (<name>.webp next to it).
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { homedir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = fileURLToPath(new URL('.', import.meta.url)), modules = process.env.RIG_MODULES || resolve(here, '../../../verminfront/node_modules') + '/'
const need = createRequire(modules + 'x.js')
const folder = resolve(process.argv[2]), todo = readdirSync(folder).filter(f => f.endsWith('.glb') && !existsSync(join(folder, f.replace(/glb$/, 'webp'))))
if (!todo.length) { console.log('previews: nothing new'); process.exit(0) }
const npx = join(homedir(), '.npm/_npx'), found = [modules, ...(existsSync(npx) ? readdirSync(npx).map(d => join(npx, d, 'node_modules/')) : [])].find(d => existsSync(join(d, 'playwright-core')))
if (!found) { console.error('playwright-core not found'); process.exit(1) }
const { chromium } = createRequire(found + 'x.js')('playwright-core')
const { rolldown } = await import(need.resolve('rolldown'))
const b = await rolldown({ input: here + 'preview-page.mjs', resolve: { alias: { 'three/examples': modules + 'three/examples', three: modules + 'three/build/three.module.js' } } })
const code = (await b.generate({ format: 'iife' })).output[0].code
await b.close()
const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] })
const queue = [...todo], bad = []
await Promise.all([1, 2, 3].map(async () => {
  const page = await browser.newPage()
  await page.route('http://models.local/**', r => { const f = new URL(r.request().url()).pathname.slice(1); return f ? r.fulfill({ body: readFileSync(join(folder, f)), contentType: 'model/gltf-binary' }) : r.fulfill({ body: '<!doctype html>', contentType: 'text/html' }) })
  await page.goto('http://models.local/'); await page.addScriptTag({ content: code })
  for (let f; (f = queue.shift());) {
    try { writeFileSync(join(folder, f.replace(/glb$/, 'webp')), Buffer.from((await page.evaluate(u => window.shoot(u), '/' + f)).split(',')[1], 'base64')) } catch (e) { bad.push(`${f}: ${e.message.split('\n')[0]}`) }
  }
}))
await browser.close()
console.log(`previews: ${todo.length - bad.length} drawn${bad.length ? `, ${bad.length} failed\n  ` + bad.join('\n  ') : ''}`)
