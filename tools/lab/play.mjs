// node tools/lab/play.mjs game.html: opens an AI-made game in a clean, offline browser and checks that it works.
// Needs playwright-core (PLAYWRIGHT_CORE can point at it). Prints {"problems": [...]}.
import { createRequire } from 'node:module'
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'

const npx = join(homedir(), '.npm/_npx')
const where = process.env.PLAYWRIGHT_CORE || (existsSync(npx) ? readdirSync(npx) : []).map(d => join(npx, d, 'node_modules/playwright-core')).find(existsSync)
if (!where) { console.error('playwright-core not found'); process.exit(2) }
const { chromium } = createRequire(import.meta.url)(where)
const b = await chromium.launch(), ctx = await b.newContext({ viewport: { width: 800, height: 600 }, offline: true }), p = await ctx.newPage()
const problems = [], errors = []
p.on('pageerror', e => errors.push(e.message))
p.on('dialog', d => d.dismiss())
await p.setContent(readFileSync(process.argv[2], 'utf8'), { waitUntil: 'load', timeout: 15000 }).catch(() => problems.push('The page never finished loading.'))
const shot = async () => (await p.screenshot()).toString('base64')
await p.waitForTimeout(800); const a = await shot(); await p.waitForTimeout(1200); const c = await shot()
if (a === c) { await p.keyboard.press('Enter'); await p.keyboard.press('Space'); await p.mouse.click(400, 300); await p.waitForTimeout(800); if (await shot() === c) problems.push('Nothing moves.'); else problems.push('It didn\'t start straight away.') }
if (!await p.locator('canvas').count()) problems.push('There\'s no game area.')
else {                                            // the keys: hold Left, then Right, and see whether the drawing near the bottom differs
  const strip = () => p.screenshot({ clip: { x: 0, y: 420, width: 800, height: 180 } }).then(s => s.toString('base64'))
  await p.keyboard.down('ArrowLeft'); await p.waitForTimeout(700); const l = await strip(); await p.keyboard.up('ArrowLeft')
  await p.keyboard.down('ArrowRight'); await p.waitForTimeout(700); const r = await strip(); await p.keyboard.up('ArrowRight')
  if (l === r) problems.push('The arrow keys do nothing.')
}
if (errors.length) problems.push(`It has an error: ${errors[0].slice(0, 120)}`)
if (process.argv[3]) await p.screenshot({ path: process.argv[3] })
console.log(JSON.stringify({ problems })); await b.close()
