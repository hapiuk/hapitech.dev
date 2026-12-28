// HapiTech Reviews: opens a client's Google or Facebook page and runs the matching collect script on it.
// It only acts when Aaron presses Scan on the dashboard or the toolbar button. Nothing runs on its own.
const api = globalThis.browser ?? globalThis.chrome
const google = /^https:\/\/(www|maps)\.google\.(com|co\.uk)\//, facebook = /^https:\/\/([a-z-]+\.)?facebook\.com\//

async function collect(tabId, url) {
  const run = files => api.scripting.executeScript({ target: { tabId }, files, world: 'MAIN' })
  if (facebook.test(url)) return run(['facebook.js'])
  if (google.test(url)) { await run(['reviews-tab.js']); return run(['google.js']) }
}
async function ready(tabId, tab) {
  if (tab.status !== 'complete' || !tab.url || !(google.test(tab.url) || facebook.test(tab.url))) return
  const key = 'scan' + tabId, asked = (await api.storage.session.get(key))[key]
  if (!asked) return
  await api.storage.session.remove(key)
  if (Date.now() - asked < 10 * 60e3) collect(tabId, tab.url)        // time to accept cookies or log in first
}
api.runtime.onMessage.addListener((m, from) => {
  if (m?.type !== 'scan' || !(google.test(m.url) || facebook.test(m.url))) return
  api.tabs.create({ url: m.url, openerTabId: from.tab?.id }).then(async t => {
    await api.storage.session.set({ ['scan' + t.id]: Date.now() })
    ready(t.id, await api.tabs.get(t.id))                             // it may have finished loading already
  })
})
api.tabs.onUpdated.addListener((tabId, change, tab) => { if (change.status === 'complete') ready(tabId, tab) })
api.action.onClicked.addListener(tab => { if (tab.id && tab.url) collect(tab.id, tab.url) })
