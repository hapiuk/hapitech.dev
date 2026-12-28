// The store's model viewer, loaded the first time someone picks a model. view(stage) -> { show(url), stop() }.
// Models with an Idle play it. Everything turns slowly until it's dragged; people who ask for less motion get a still model they can turn.
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js'

export function view(stage) {
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })        // throws when the browser has no WebGL
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
  const canvas = renderer.domElement, scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(28, 1, .01, 5000), hold = new THREE.Group()
  canvas.tabIndex = 0; canvas.setAttribute('role', 'img')
  stage.append(canvas)
  const sun = new THREE.DirectionalLight(0xffffff, 2.4)
  scene.add(hold, new THREE.HemisphereLight(0xffffff, 0x666672, 2.6), sun, sun.target)
  const orbit = new OrbitControls(cam, canvas)
  Object.assign(orbit, { enableDamping: true, enablePan: false, enableZoom: false, autoRotate: !still, autoRotateSpeed: 1.4, maxPolarAngle: Math.PI * .56 })
  canvas.style.touchAction = 'pan-y'                                                // a finger can still scroll the page past it
  orbit.addEventListener('start', () => { orbit.autoRotate = false })
  canvas.addEventListener('keydown', e => {
    const by = { ArrowLeft: -.25, ArrowRight: .25 }[e.key]
    if (!by) return
    e.preventDefault(); orbit.autoRotate = false
    cam.position.sub(orbit.target).applyAxisAngle(THREE.Object3D.DEFAULT_UP, by).add(orbit.target)
  })
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder), ready = new Map(), clock = new THREE.Clock()
  let mixer = null, wanted = 0, seen = true, r = 1
  function size() {
    const w = stage.clientWidth, h = stage.clientHeight
    if (!w || !h) return
    renderer.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix()
  }
  function frame() {
    const dt = Math.min(clock.getDelta(), .1)
    mixer?.update(dt); orbit.update(dt); renderer.render(scene, cam)
  }
  const run = () => renderer.setAnimationLoop(seen && !stage.hidden && hold.children.length ? frame : null)
  new ResizeObserver(size).observe(stage)
  new IntersectionObserver(([e]) => { seen = e.isIntersecting; run() }).observe(stage)

  return {
    async show(url, label) {
      const mine = ++wanted
      if (!ready.has(url)) ready.set(url, loader.loadAsync(url).catch(e => { ready.delete(url); throw e }))
      const g = await ready.get(url)
      if (mine !== wanted) return false                                             // they've already picked another
      hold.clear(); hold.add(g.scene)
      mixer = null
      const idle = g.animations.find(a => a.name === 'Idle')
      if (idle) { mixer = new THREE.AnimationMixer(g.scene); mixer.clipAction(idle).play(); mixer.update(0); if (still) mixer = null }
      g.scene.updateMatrixWorld(true)
      const box = new THREE.Box3().setFromObject(g.scene, true), mid = box.getCenter(new THREE.Vector3())
      r = box.getBoundingSphere(new THREE.Sphere()).radius
      size()
      const half = Math.atan(Math.tan(cam.fov * Math.PI / 360) * Math.min(1, cam.aspect))
      cam.near = r / 50; cam.far = r * 20; cam.updateProjectionMatrix()
      cam.position.copy(mid).add(new THREE.Vector3(.55, .32, 1).normalize().multiplyScalar(r / Math.sin(half) * .96))
      orbit.target.copy(mid); orbit.autoRotate = !still; orbit.update()
      sun.position.set(2, 4, 3).multiplyScalar(r).add(mid); sun.target.position.copy(mid)
      canvas.setAttribute('aria-label', `${label} in 3D${idle ? ', idling' : ''}. Use the left and right arrow keys to turn it.`)
      clock.getDelta(); frame(); run()
      return true
    },
    stop() { wanted++; renderer.setAnimationLoop(null) },
  }
}
