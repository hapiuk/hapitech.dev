// Runs inside the browser opened by previews.mjs: window.shoot(url) draws one model and returns a WebP picture of it.
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js'

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true })
renderer.setSize(480, 480)
const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
window.shoot = async url => {
  const g = await loader.loadAsync(url), scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(28, 1, 0.01, 5000)
  scene.add(g.scene, new THREE.HemisphereLight(0xffffff, 0x666672, 2.6))
  const sun = new THREE.DirectionalLight(0xffffff, 2.4); sun.position.set(2, 4, 3); scene.add(sun)
  g.scene.updateMatrixWorld(true)
  const box = new THREE.Box3().setFromObject(g.scene, true), mid = box.getCenter(new THREE.Vector3()), r = box.getBoundingSphere(new THREE.Sphere()).radius
  if (!(r > 0)) throw new Error('nothing to draw')
  const from = new THREE.Vector3(0.75, 0.45, 1).normalize().multiplyScalar(r / Math.sin(14 * Math.PI / 180) * 0.92)
  cam.near = r / 50; cam.far = r * 20; cam.updateProjectionMatrix(); cam.position.copy(mid).add(from); cam.lookAt(mid)
  sun.position.add(mid); sun.target.position.copy(mid); scene.add(sun.target)
  renderer.render(scene, cam)
  const out = renderer.domElement.toDataURL('image/webp', 0.86)
  g.scene.traverse(o => { o.geometry?.dispose(); [o.material].flat().forEach(m => { if (!m) return; Object.values(m).forEach(t => t?.isTexture && t.dispose()); m.dispose() }) })
  return out
}
