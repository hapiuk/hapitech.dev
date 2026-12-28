// On the HapiTech dashboard: say the add-on is here, and send Scan buttons to it.
const api = globalThis.browser ?? globalThis.chrome
document.documentElement.dataset.htAddon = api.runtime.getManifest().version
document.addEventListener('click', e => {
  const a = e.target.closest?.('a[data-scan]')
  if (!a) return
  e.preventDefault(); e.stopImmediatePropagation()
  api.runtime.sendMessage({ type: 'scan', url: a.href })
}, true)
