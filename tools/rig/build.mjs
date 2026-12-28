// node tools/rig/build.mjs: bundle the Rig studio, the cat viewer and the store's model viewer into static/js (three.js comes from the VerminFront
// project next door; the cat viewer uses Kindred's cat code and Kindred's three.js)
import { existsSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
const here = fileURLToPath(new URL('.', import.meta.url)), modules = process.env.RIG_MODULES || fileURLToPath(new URL('../../../verminfront/node_modules/', import.meta.url))
if (!existsSync(modules + 'three')) { console.error(`three.js not found in ${modules}`); process.exit(1) }
const { rolldown } = await import(createRequire(modules + 'x.js').resolve('rolldown'))
const kindred = process.env.KINDRED || fileURLToPath(new URL('../../../kindred-app/', import.meta.url))
for (const [input, out, from = modules] of [['studio.mjs', 'rig.bundle.js'], ['../store/viewer.mjs', 'store3d.bundle.js'], ['cat.mjs', 'cat.bundle.js', kindred + 'node_modules/']]) {
  const b = await rolldown({ onLog(level, log) { if (level === 'warn') throw new Error(log.message) }, input: here + input, resolve: { alias: { 'three/examples': from + 'three/examples', three: from + 'three/build/three.module.js', kindred: kindred + 'src' } }, transform: { define: { 'import.meta.env.BASE_URL': '"./"', 'import.meta.env.DEV': 'false' } } })
  const { output } = await b.generate({ format: 'es', minify: true })
  await b.close()
  writeFileSync(here + '../../static/js/' + out, `/* three.js (MIT) + tools/. Built by tools/rig/build.mjs; edit the sources, not this file. */\n` + output[0].code)
  console.log(`static/js/${out}: ${(output[0].code.length / 1024).toFixed(0)} KB`)
}
