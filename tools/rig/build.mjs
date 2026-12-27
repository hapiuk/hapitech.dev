// node tools/rig/build.mjs: bundle the Rig studio screen into static/js/rig.bundle.js (three.js comes from the VerminFront project next door)
import { existsSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
const here = fileURLToPath(new URL('.', import.meta.url)), modules = process.env.RIG_MODULES || fileURLToPath(new URL('../../../verminfront/node_modules/', import.meta.url))
if (!existsSync(modules + 'three')) { console.error(`three.js not found in ${modules}`); process.exit(1) }
const { rolldown } = await import(createRequire(modules + 'x.js').resolve('rolldown'))
const b = await rolldown({ onLog(level, log) { if (level === 'warn') throw new Error(log.message) }, input: here + 'studio.mjs', resolve: { alias: { 'three/examples': modules + 'three/examples', three: modules + 'three/build/three.module.js' } } })
const { output } = await b.generate({ format: 'es', minify: true })
await b.close()
writeFileSync(here + '../../static/js/rig.bundle.js', '/* three.js (MIT) + tools/rig. Built by tools/rig/build.mjs; edit the sources, not this file. */\n' + output[0].code)
console.log(`static/js/rig.bundle.js: ${(output[0].code.length / 1024).toFixed(0)} KB`)
