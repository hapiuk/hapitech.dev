#!/usr/bin/env node
// Send the projects' asset registers to the dashboard. Reads each project's assets/register/register.json (and the prompt
// docs and folders it lists) with the same reader the desktop Asset Register uses, so both always show the same thing.
// Nothing in the projects is changed.
//
//   node tools/assets/push.mjs --local     load into this folder's own test copy of the site
//   node tools/assets/push.mjs --server    load into the live dashboard (over SSH, as hapitech-server)
//   node tools/assets/push.mjs --dry       only say what would be sent
//
// Add --only=other,verminfront to send just those projects. "other" is /mnt/data/HAPITECH_AI/assets: things that belong to
// no project. It needs a project with the slug "other" in the dashboard (kept off the public site).
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { copyFileSync, createReadStream, existsSync, mkdirSync, readFileSync, statSync, writeFileSync, readdirSync, unlinkSync } from 'node:fs'
import { dirname, extname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = resolve(dirname(fileURLToPath(import.meta.url)), '../..'), PROJECTS = resolve(HERE, '..')
const READER = process.env.ASSET_READER || join(PROJECTS, 'verminfront/.dsh/asset-register/assets.js')
const ALL = [{ id: 'verminfront', name: 'VerminFront', root: join(PROJECTS, 'verminfront') }, { id: 'kindred', name: 'Kindred', root: join(PROJECTS, 'kindred-app') },
  { id: 'other', name: 'Other', root: resolve(PROJECTS, '..') }]
const only = process.argv.find(a => a.startsWith('--only='))?.slice(7).split(',')
if (only?.some(id => !ALL.some(p => p.id === id))) { console.error('--only: pick from ' + ALL.map(p => p.id).join(', ')); process.exit(2) }
const LIST = only ? ALL.filter(p => only.includes(p.id)) : ALL
const REMOTE = 'hapitech-server', REMOTE_APP = '/opt/hapitech/apps/hapi/hapitech'
const SEND = new Set(['image', 'audio', 'font']), MAX = 64 * 1024 * 1024
const mode = process.argv[2]
if (!['--local', '--server', '--dry'].includes(mode)) { console.error('Use --local, --server or --dry'); process.exit(2) }

const hash = file => new Promise((ok, no) => { const h = createHash('sha256'); createReadStream(file).on('data', d => h.update(d)).on('end', () => ok(h.digest('hex').slice(0, 32))).on('error', no) })
const { createAssetRegister } = await import(READER)
const register = createAssetRegister({ assetRegister: { projects: LIST } })
const list = await register.list({})
for (const w of list.warnings) console.warn('note:', w)
const stage = join(HERE, 'instance/asset-push'), files = join(stage, 'files')
mkdirSync(files, { recursive: true })
const wanted = new Map(), out = []
const alsoIn = new Map()                                  // "usedIn": ["verminfront"] in a register: other projects that use the same asset
for (const p of LIST) for (const a of JSON.parse(readFileSync(join(p.root, 'assets/register/register.json'), 'utf8')).assets) if (a.usedIn) alsoIn.set(`${p.id}:${a.id}`, a.usedIn)
for (const row of list.assets) {
  const { asset } = await register.detail(row.id), root = LIST.find(p => p.id === asset.project).root
  for (const f of asset.files) {
    const ext = extname(f.path).toLowerCase(), send = !f.missing && f.size <= MAX && (SEND.has(f.kind) || ext === '.glb' || /(^|\/)public\/pets\/[^/]+\/pet\.json$/.test(f.path))      // pet.json: how a finished cat looks
    if (!send) continue
    f.store = `${await hash(join(root, f.path))}${ext}`
    wanted.set(f.store, { from: join(root, f.path), size: f.size })
  }
  out.push({ ...asset, usedIn: alsoIn.get(asset.id) })
}
const bytes = [...wanted.values()].reduce((n, f) => n + f.size, 0)
console.log(`${out.length} assets, ${wanted.size} files to show (${(bytes / 1e6).toFixed(0)} MB)`)
for (const p of list.projects) console.log(`  ${p.name}: ${p.total}`, p.byStatus)
if (mode === '--dry') process.exit(0)
if (!out.length || list.projects.some(p => !p.total)) { console.error('A project came back empty, so nothing was sent.'); process.exit(1) }

for (const [name, f] of wanted) { const to = join(files, name); if (!existsSync(to) || statSync(to).size !== f.size) copyFileSync(f.from, to) }
const drawn = n => n.endsWith('.webp') && wanted.has(n.replace(/webp$/, 'glb'))                  // a model's picture, made below
for (const name of readdirSync(files)) if (!wanted.has(name) && !drawn(name)) unlinkSync(join(files, name))      // our own staging folder only
writeFileSync(join(stage, 'manifest.json'), JSON.stringify({ version: 1, projects: LIST.map(p => p.id), assets: out }))
const run = (cmd, args) => execFileSync(cmd, args, { stdio: 'inherit', cwd: HERE })
run('node', [join(HERE, 'tools/assets/previews.mjs'), files])
if (mode === '--local') {
  run('rsync', ['-a', files + '/', join(HERE, 'instance/assets') + '/'])
  run('.venv/bin/python', ['-m', 'flask', '--app', 'app', 'import-assets', join(stage, 'manifest.json')])
} else {
  run('rsync', ['-a', '--info=stats1', files + '/', `${REMOTE}:${REMOTE_APP}/instance/assets/`])
  run('rsync', ['-a', join(stage, 'manifest.json'), `${REMOTE}:${REMOTE_APP}/instance/asset-manifest.json`])
  run('ssh', [REMOTE, `cd ${REMOTE_APP} && set -a && . /etc/hapitech/hapitech.env && set +a && venv/bin/python -m flask --app app import-assets instance/asset-manifest.json`])
}
