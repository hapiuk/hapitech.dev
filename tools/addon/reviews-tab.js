// Google Maps opens on the overview: switch to the Reviews tab and wait for the reviews before collecting.
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms))
  for (let i = 0; i < 40; i++) {
    const tab = [...document.querySelectorAll('button[role="tab"]')].find(b => /^Reviews\b|\bReviews for\b/i.test(b.getAttribute('aria-label') || b.textContent.trim()))
    if (tab) { if (tab.getAttribute('aria-selected') !== 'true') tab.click(); await wait(2500); return }
    if (!/\/maps\//.test(location.pathname)) return
    await wait(500)
  }
})()
