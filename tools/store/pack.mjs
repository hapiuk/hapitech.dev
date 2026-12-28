// Makes what the store sells: one zip per bundle (plain GLB files + LICENCE.txt) in instance/store, and its picture in static/media/store.
//   node tools/store/pack.mjs             needs instance/asset-push/manifest.json and instance/assets (tools/assets/push.mjs makes them)
//   node tools/store/pack.mjs --server    also sends the zips to the server
import { execFileSync } from 'node:child_process'
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = resolve(dirname(fileURLToPath(import.meta.url)), '../..'), P = p => join(HERE, p)
const need = createRequire(process.env.GLTF_MODULES || resolve(HERE, '../digital-pet-clone-app/package.json'))     // gltf-transform, meshoptimizer and sharp live there
const { NodeIO } = need('@gltf-transform/core'), { ALL_EXTENSIONS } = need('@gltf-transform/extensions'), { textureCompress, dequantize } = need('@gltf-transform/functions')
const { MeshoptDecoder } = need('meshoptimizer'), sharp = need('sharp')
await MeshoptDecoder.ready
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.decoder': MeshoptDecoder })

const LICENCE = `HapiTech model bundle: licence

You can use these models in personal and commercial projects, including games,
apps, videos and prints you sell. You can change them however you like.

You can't resell or share the model files themselves, changed or not, on their
own or as part of another asset pack.

The models were made with the help of AI tools and prepared for games by HapiTech.
Questions: https://hapitech.dev
`
const { assets } = JSON.parse(readFileSync(P('instance/asset-push/manifest.json'))), byId = new Map(assets.map(a => [a.id, a]))
const { products } = JSON.parse(readFileSync(P('utils/store_catalogue.json')))
mkdirSync(P('instance/store'), { recursive: true }); mkdirSync(P('static/media/store'), { recursive: true })

async function plain(src, out) {                     // no compression or WebP textures, so every 3D program can open it
  const doc = await io.read(src), used = doc.getRoot().listExtensionsUsed().map(e => e.extensionName)
  if (!used.some(n => /meshopt|quantization|webp/i.test(n))) return copyFileSync(src, out)
  await doc.transform(dequantize(), textureCompress({ encoder: sharp, targetFormat: 'png' }))
  for (const e of doc.getRoot().listExtensionsUsed()) if (/meshopt|quantization|webp/i.test(e.extensionName)) e.dispose()
  await io.write(out, doc)
}
async function picture(stores, out) {                // the models side by side, in one or two rows
  const n = stores.length, top = n > 4 ? Math.ceil(n / 2) : n, rows = n > 4 ? [stores.slice(0, top), stores.slice(top)] : [stores], W = 960, H = 600, parts = []
  for (const [r, row] of rows.entries()) {
    const cell = Math.min(W / row.length, 330), size = Math.round(Math.min(cell * 1.12, H / rows.length * 1.04))
    for (const [i, s] of row.entries()) {
      const img = await sharp(P(`instance/assets/${s.replace(/glb$/, 'webp')}`)).resize(size, size, { fit: 'inside' }).toBuffer()
      parts.push({ input: img, left: Math.max(0, Math.min(W - size, Math.round(W / 2 + (i - (row.length - 1) / 2) * cell - size / 2))), top: Math.max(0, Math.min(H - size, Math.round(H * (r + .5) / rows.length - size / 2))) })
    }
  }
  await sharp({ create: { width: W, height: H, channels: 4, background: { r: 0, g: 0, b: 0, alpha: 0 } } }).composite(parts).webp({ quality: 84 }).toFile(out)
}
for (const p of products.filter(p => p.kind === 'bundle')) {
  const dir = mkdtempSync(join(tmpdir(), 'ht-pack-')), root = join(dir, p.slug), zip = P(`instance/store/${p.slug}.zip`), stores = []
  mkdirSync(root)
  try {
    for (const [name, id, file] of p.items) {
      const f = byId.get(id)?.files.find(f => f.store?.endsWith('.glb') && f.path.split('/').pop() === file)
      if (!f) throw new Error(`${p.slug}: ${id} has no ${file}`)
      stores.push(f.store); await plain(P('instance/assets/' + f.store), join(root, name.toLowerCase().replace(/[^a-z0-9]+/g, '-') + '.glb'))
    }
    writeFileSync(join(root, 'LICENCE.txt'), LICENCE)
    rmSync(zip, { force: true }); execFileSync('python3', ['-m', 'zipfile', '-c', zip, p.slug], { cwd: dir })
    await picture(stores, P(`static/media/store/${p.slug}.webp`)); console.log('ok', p.slug, stores.length, 'models')
  } finally { rmSync(dir, { recursive: true, force: true }) }
}
if (process.argv.includes('--server')) execFileSync('rsync', ['-rt', '--chmod=D750,F640', P('instance/store/'), 'hapitech-server:/opt/hapitech/apps/hapi/hapitech/instance/store/'], { stdio: 'inherit' })
