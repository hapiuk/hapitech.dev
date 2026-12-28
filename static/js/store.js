/* The store's basket pop-up, booking calendar and model gallery. Without this script the basket is a page and the plain date fields are used. */
(function () {
  "use strict";
  var PARTS = [["Morning", 6, 12], ["Afternoon", 12, 18], ["Evening", 18, 24], ["Night", 0, 6]];
  function el(tag, props, kids) {
    var n = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) { if (k in n) n[k] = props[k]; else n.setAttribute(k, props[k]); });
    (kids || []).forEach(function (c) { n.append(c); });
    return n;
  }
  function two(n) { return (n < 10 ? "0" : "") + n; }
  function iso(d) { return d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate()); }

  /* ---- booking calendar. Times are the customer's own; the server converts them. */
  function picker(box) {
    var day = box.querySelector("input[type=date]"), time = box.querySelector("input[type=time]"), tz = box.querySelector("select"), plain = box.querySelector(".st-when__plain");
    var mine = "";
    try { mine = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (e) {}
    if (!tz.dataset.tz && [].some.call(tz.options, function (o) { return o.value === mine; })) tz.value = mine;

    function earliest() {                              /* 24 hours from now, as the chosen time zone's clock shows it */
      var p = {};
      new Intl.DateTimeFormat("en-GB", { timeZone: tz.value, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
        .formatToParts(new Date(Date.now() + 24 * 3600e3)).forEach(function (x) { p[x.type] = x.value; });
      return p.year + "-" + p.month + "-" + p.day + "T" + p.hour + ":" + p.minute;
    }
    var view = new Date((day.value || earliest().slice(0, 10)) + "T12:00"), part = 0;
    view.setDate(1);
    if (time.value) PARTS.forEach(function (p, i) { var h = +time.value.slice(0, 2); if (h >= p[1] && h < p[2]) part = i; });

    var title = el("span", { "aria-live": "polite" }), days = el("div", { className: "st-days", role: "group", "aria-label": "Day" }),
      prev = el("button", { type: "button", textContent: "‹", "aria-label": "Previous month" }), next = el("button", { type: "button", textContent: "›", "aria-label": "Next month" }),
      parts = el("div", { className: "st-parts", role: "group", "aria-label": "Part of the day" }), times = el("div", { className: "st-times", role: "group", "aria-label": "Time" }),
      sum = el("p", { className: "st-when__sum", "aria-live": "polite" });

    function draw() {
      var min = earliest(), last = day.max, y = view.getFullYear(), m = view.getMonth(), month = y + "-" + two(m + 1);
      if (day.value && time.value && day.value + "T" + time.value < min) time.value = "";
      title.textContent = view.toLocaleDateString("en-GB", { month: "long", year: "numeric" });
      prev.disabled = month <= min.slice(0, 7);
      next.disabled = month >= last.slice(0, 7);
      days.replaceChildren.apply(days, ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map(function (d) { return el("span", { textContent: d, "aria-hidden": "true" }); }));
      for (var i = 0; i < (view.getDay() + 6) % 7; i++) days.append(el("i"));
      for (var d = 1, n = new Date(y, m + 1, 0).getDate(); d <= n; d++) {
        var at = new Date(y, m, d, 12), v = iso(at);
        days.append(el("button", { type: "button", className: "st-day", textContent: d, value: v, disabled: v < min.slice(0, 10) || v > last,
          "aria-pressed": String(v === day.value), "aria-label": at.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" }) }));
      }
      parts.replaceChildren.apply(parts, PARTS.map(function (p, i) { return el("button", { type: "button", textContent: p[0], value: String(i), "aria-pressed": String(i === part) }); }));
      times.replaceChildren();
      for (var h = PARTS[part][1]; h < PARTS[part][2]; h++) [0, 30].forEach(function (mm) {
        var t = two(h) + ":" + two(mm);
        times.append(el("button", { type: "button", className: "st-time", textContent: t, value: t, disabled: !!day.value && day.value + "T" + t < min, "aria-pressed": String(t === time.value) }));
      });
      sum.replaceChildren();
      if (day.value && time.value) sum.append(el("b", { textContent: new Date(day.value + "T12:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" }) + " at " + time.value }), ", your time");
      else sum.append(day.value ? "Now choose a time." : "Choose a day and a time.");
    }
    function again(where) { draw(); var on = where.querySelector("[aria-pressed=true]"); if (on) on.focus(); }
    prev.onclick = function () { view.setMonth(view.getMonth() - 1); draw(); };
    next.onclick = function () { view.setMonth(view.getMonth() + 1); draw(); };
    days.onclick = function (e) { if (e.target.value) { day.value = e.target.value; again(days); } };
    days.onkeydown = function (e) {
      var by = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key], all = [].slice.call(days.querySelectorAll("button")), i = all.indexOf(e.target);
      if (by && i >= 0) { e.preventDefault(); if (all[i + by] && !all[i + by].disabled) all[i + by].focus(); }
    };
    parts.onclick = function (e) { if (e.target.value) { part = +e.target.value; again(parts); } };
    times.onclick = function (e) { if (e.target.value) { time.value = e.target.value; again(times); } };
    tz.onchange = draw;

    var zone = tz.closest("label");
    [].forEach.call(tz.options, function (o) { var v = o.value; o.value = v; o.textContent = v.replace(/_/g, " "); });
    plain.hidden = true;
    day.required = time.required = false;              /* hidden fields can't show the browser's own message */
    box.append(el("div", { className: "st-cal" }, [el("div", {}, [el("div", { className: "st-cal__top" }, [prev, title, next]), days]), el("div", {}, [parts, times])]), sum, zone);
    zone.querySelector("span").textContent = "Your time zone";
    box.missing = function () {
      if (day.value && time.value) return false;
      sum.replaceChildren(el("b", { textContent: "Please choose a day and a time." }));
      box.scrollIntoView({ block: "center" });
      return true;
    };
    draw();
  }

  /* ---- model gallery: pick a thumbnail, see that model in 3D. The strip glides when it's dragged, flicked or stepped through. */
  document.querySelectorAll("[data-gallery]").forEach(function (box) {
    var stage = box.querySelector(".st-stage"), three = box.querySelector(".st-3d"), tip = box.querySelector(".st-stage__tip"),
      strip = box.querySelector(".st-strip"), row = box.querySelector(".st-thumbs"), go = strip.querySelectorAll(".st-strip__go"),
      still = matchMedia("(prefers-reduced-motion: reduce)").matches, viewer = null, picked = 0, anim = 0;
    strip.hidden = false;

    function room() { return row.scrollWidth - row.clientWidth; }
    function ends() {
      var over = room() > 2;
      row.classList.toggle("is-over", over);
      go[0].hidden = go[1].hidden = !over;
      go[0].disabled = row.scrollLeft < 2; go[1].disabled = row.scrollLeft > room() - 2;
    }
    function glide(to) {
      cancelAnimationFrame(anim);
      to = Math.max(0, Math.min(room(), to));
      if (still) { row.scrollLeft = to; return; }
      var from = row.scrollLeft, t0 = performance.now();
      anim = requestAnimationFrame(function step(t) {
        var k = Math.min(1, Math.max(0, (t - t0) / 480));
        row.scrollLeft = from + (to - from) * (1 - Math.pow(1 - k, 3));
        if (k < 1) anim = requestAnimationFrame(step);
      });
    }
    function centre(b) { glide(b.offsetLeft - row.offsetLeft - (row.clientWidth - b.offsetWidth) / 2); }
    row.addEventListener("scroll", ends, { passive: true });
    new ResizeObserver(ends).observe(row);
    go.forEach(function (b) { b.onclick = function () { glide(row.scrollLeft + b.dataset.by * row.clientWidth * .8); }; });

    /* touch already glides by itself; this gives a mouse the same */
    var down = null, last = 0, speed = 0, dragged = false;
    row.addEventListener("pointerdown", function (e) {
      dragged = false;
      if (e.pointerType !== "mouse" || e.button || room() < 2) return;
      cancelAnimationFrame(anim); down = { x: e.clientX, at: row.scrollLeft }; last = e.timeStamp; speed = 0;
    });
    window.addEventListener("pointermove", function (e) {
      if (!down) return;
      if (!dragged && Math.abs(e.clientX - down.x) < 5) return;
      dragged = true; row.classList.add("is-dragging");
      var was = row.scrollLeft, dt = Math.max(1, e.timeStamp - last);
      row.scrollLeft = down.at - (e.clientX - down.x);
      speed = speed * .6 + (row.scrollLeft - was) / dt * .4; last = e.timeStamp;
    });
    function up(e) {
      if (!down) return;
      down = null; row.classList.remove("is-dragging");
      if (dragged && e.timeStamp - last < 80 && Math.abs(speed) > .05) glide(row.scrollLeft + speed * 260);
    }
    window.addEventListener("pointerup", up); window.addEventListener("pointercancel", up);
    row.addEventListener("click", function (e) { if (dragged) { e.preventDefault(); e.stopPropagation(); dragged = false; } }, true);

    function pick(b) {
      var mine = ++picked, url = b.dataset.model, name = b.querySelector("span").textContent;
      row.querySelectorAll(".st-thumb").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      centre(b);
      stage.classList.toggle("is-3d", !!url); three.hidden = !url; tip.hidden = !url;
      if (!url) { if (viewer) viewer.stop(); return; }
      three.classList.remove("is-ready");
      three.style.backgroundImage = 'url("' + b.querySelector("img").src + '")';     /* its picture, until the model is here */
      tip.textContent = name + " · loading";
      import(new URL(box.dataset.viewer, location.href).href).then(function (m) {
        if (mine !== picked) return false;
        viewer = viewer || m.view(three);
        return viewer.show(url, name);
      }).then(function (ok) {
        if (!ok || mine !== picked) return;
        three.classList.add("is-ready"); tip.textContent = name + " · drag to turn";
      }).catch(function () { if (mine === picked) tip.textContent = name + " · 3D preview isn't available here"; });
    }
    row.addEventListener("click", function (e) { var b = e.target.closest(".st-thumb"); if (b) pick(b); });
    ends();
  });

  /* ---- basket pop-up */
  var dialog = document.getElementById("basket"), body = dialog && dialog.querySelector("[data-basket-body]");
  function dress(root) { root.querySelectorAll("[data-when]").forEach(picker); }

  function show(html) {
    var keep = body.querySelector("[data-checkout]") && new FormData(body.querySelector("[data-checkout]"));
    body.innerHTML = html;
    var form = body.querySelector("[data-checkout]"), n = body.querySelector("[data-count]").dataset.count;
    if (form && keep) keep.forEach(function (v, k) {   /* taking something out must not lose what they've typed */
      var f = form.elements[k];
      if (!f || k === "csrf_token" || k === "total") return;
      if (f.type === "checkbox") f.checked = true; else { f.value = v; if (f.dataset.tz !== undefined) f.dataset.tz = v; }
    });
    dress(body);
    document.querySelectorAll("[data-basket-n]").forEach(function (b) { b.textContent = n; b.hidden = n === "0"; });
    if (!dialog.open) dialog.showModal();
    var err = body.querySelector("[role=alert]");
    if (err) err.scrollIntoView({ block: "center" });
  }
  function ask(url, form) {
    return fetch(url, { method: form ? "POST" : "GET", body: form ? new FormData(form) : undefined, headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" }).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return (r.headers.get("content-type") || "").indexOf("json") > 0 ? r.json().then(function (d) { location.href = d.go; }) : r.text().then(show);
    });
  }
  if (dialog && dialog.showModal) {
    var page = dialog.dataset.page || "/store/basket";
    document.addEventListener("click", function (e) {
      if (e.target.closest("[data-basket]")) { e.preventDefault(); ask(page).catch(function () { location.href = page; }); }
      if (e.target === dialog || e.target.closest("[data-close]")) dialog.close();
    });
    document.addEventListener("submit", function (e) {
      var f = e.target;
      if (!f.matches(".st-add, [data-remove], [data-checkout]")) return;
      if (f.matches("[data-checkout]") && [].some.call(f.querySelectorAll("[data-when]"), function (w) { return w.missing(); })) return e.preventDefault();
      e.preventDefault();
      var b = f.querySelector("button:not([type=button])"), was = b.textContent;
      b.disabled = true;
      if (f.matches("[data-checkout]")) b.textContent = "Opening PayPal…";
      ask(f.action, f).catch(function () { b.disabled = false; b.textContent = was; f.submit(); });
    });
    window.addEventListener("pageshow", function (e) { if (e.persisted) location.reload(); });      /* back from PayPal */
    if (/[?&]basket=1/.test(location.search)) { history.replaceState(null, "", location.pathname); ask(page).catch(function () {}); }
  } else {
    dress(document);
    document.addEventListener("submit", function (e) { if ([].some.call(e.target.querySelectorAll("[data-when]"), function (w) { return w.missing && w.missing(); })) e.preventDefault(); });
  }
})();
