// The finished Kindred cats, drawn by Kindred's own code (kindred-app/src/pet: fur, whiskers, eyes, tongue, coat), so the
// dashboard shows what the app shows. The .glb alone has none of that. Same page as the Rig studio (rig.html), view only.
// Bundled by build.mjs: run it again after Kindred's cat code changes.
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { loadPetModel, normalisePet } from 'kindred/pet/loader.ts'
import { Pet } from 'kindred/pet/pet.ts'

const root = document.getElementById('studio'), $ = s => root.querySelector(s)
const msg = (text, bad) => { const m = $('[data-msg]'); m.textContent = text; m.hidden = !text; m.classList.toggle('is-bad', !!bad) }
document.querySelector('[data-go]')?.addEventListener('change', ev => { location.href = ev.target.value })
root.classList.add('is-preview')

try {
  const res = await fetch(root.dataset.cat)
  if (!res.ok) throw new Error("The cat's settings couldn't be loaded.")
  const data = normalisePet(await res.json(), 'cat', '')
  data.files = { [data.model.file]: root.dataset.model }
  const canvas = $('[data-canvas]'), scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(30, 1, 0.02, 50)
  const renderer = new THREE.WebGLRenderer({ antialias: true })
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap; canvas.append(renderer.domElement)
  scene.background = new THREE.Color('#b9c3cc')
  // the app's early afternoon light (src/scene/diorama.ts)
  const key = new THREE.DirectionalLight('#fff4e4', 2.24), rim = new THREE.DirectionalLight('#ffffff', 0.85), fill = new THREE.DirectionalLight('#ffe6d0', 0.35)
  key.position.set(2.4, 4.2, 3); rim.position.set(-2.6, 2.2, -3.2); fill.position.set(-2.2, 1.4, 3.6)
  key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.bias = -0.0006; key.shadow.normalBias = 0.02; key.shadow.radius = 4
  Object.assign(key.shadow.camera, { left: -1.5, right: 1.5, top: 1.5, bottom: -1.5, near: 1, far: 10 })
  const floor = new THREE.Mesh(new THREE.CircleGeometry(1.1, 64), new THREE.MeshStandardMaterial({ color: '#c9bba8', roughness: 1 }))
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true
  scene.add(new THREE.HemisphereLight('#d6ecff', '#f0dcc0', 0.76), new THREE.AmbientLight('#ffffff', 0.24), key, rim, fill, floor)

  const model = await loadPetModel(data), pet = new Pet(data, model)
  scene.add(pet.root); pet.lockFurShells(10)
  const controls = new OrbitControls(camera, renderer.domElement)
  controls.target.set(0, model.height * 0.55, 0); controls.minDistance = 0.35; controls.maxDistance = 6; controls.maxPolarAngle = Math.PI * 0.55
  new ResizeObserver(() => { const w = canvas.clientWidth, h = canvas.clientHeight; if (!w || !h) return; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix() }).observe(canvas)
  camera.aspect = canvas.clientWidth / canvas.clientHeight || 1
  camera.position.copy(controls.target).add(new THREE.Vector3(0.62, 0.3, 0.86).normalize().multiplyScalar(2.1 * Math.max(1, 1.1 / camera.aspect)))

  // ---- controls: "Relaxing" is the app's own idle life, everything else is one movement on repeat
  const clips = model.clips.map(c => c.name), pick = $('[data-clip]'), bar = $('[data-time]'), clock = new THREE.Clock()
  const option = (value, text) => Object.assign(document.createElement('option'), { value, textContent: text })
  pick.replaceChildren(option('', 'Relaxing, as in the app'), ...clips.map(n => option(n, n.replaceAll('_', ' '))))
  $('[data-bones]').closest('label').hidden = true; $('[data-play]').hidden = false
  let playing = !matchMedia('(prefers-reduced-motion: reduce)').matches, time = 0
  const play = on => { playing = on; $('[data-toggle]').textContent = on ? 'Pause' : 'Play' }
  const length = () => model.clips.find(c => c.name === pick.value)?.duration || 0
  const choose = () => {
    const free = !pick.value
    pet.setQaTime(null); pet.qaHold = !free; pet.idleAllowed = free
    if (free) { pet.mixer?.stopAllAction(); pet.root.position.set(0, 0, 0); pet.setBase('idle', 0) } else pet.playQaClip(pick.value)
    bar.disabled = free; bar.value = 0; time = 0
    if (!free) pet.idleAllowed = false
  }
  $('[data-toggle]').onclick = () => { pet.setQaTime(null); play(!playing) }
  bar.oninput = () => { play(false); time = Number(bar.value) * length(); pet.setQaTime(Math.min(time, length() - 0.001)) }
  pick.onchange = () => { choose(); play(true) }
  bar.disabled = true; play(playing)
  let t = 0
  renderer.setAnimationLoop(() => {
    const dt = Math.min(clock.getDelta(), 0.05) * (playing ? Number($('[data-speed]').value) : 0), d = length()
    t += dt
    pet.update(dt, t)
    if (d) { if (playing) { time = (time + dt) % d; bar.value = time / d } $('[data-clock]').textContent = `${time.toFixed(2)}s / ${d.toFixed(2)}s` } else $('[data-clock]').textContent = ''
    controls.update(); renderer.render(scene, camera)
  })
  msg(''); root.dataset.ready = '1'
} catch (err) { msg(err.message, true) }
