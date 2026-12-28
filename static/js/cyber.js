/* HapiTech cyber layer: digital rain, a typing terminal line, and the
   tabbed console (sections become tabs, so the page stays short).
   Without JS every section simply shows, one after another. */
(function () {
  "use strict";
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ----------------------------------------------- circuit traces -- */
  /* Traces drawn like the HapiTech logo: straight runs that bend at 45°,
     ending in small rings, with pulses of light running along them. */
  function circuit(canvas) {
    if (!canvas.getContext) return;
    var ctx = canvas.getContext("2d");
    var dpr = Math.min(window.devicePixelRatio || 1, 2), w = 0, h = 0, traces = [], base = null, on = true, last = 0;
    var SKY = [124, 200, 255], VIO = [167, 139, 250], G = 22;
    function mix(t) { return [0, 1, 2].map(function (k) { return Math.round(SKY[k] + (VIO[k] - SKY[k]) * t); }); }
    function rgba(c, a) { return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + a + ")"; }
    function build() {
      traces = [];
      var n = Math.round(w * h / 26000);
      var dirs = [[1, 0], [0, 1], [-1, 0], [0, -1], [1, 1], [-1, 1], [1, -1], [-1, -1]];
      for (var i = 0; i < n; i++) {
        var x = Math.round(Math.random() * w / G) * G, y = Math.round(Math.random() * h / G) * G;
        var d = dirs[(Math.random() * 4) | 0], pts = [[x, y]], len = 0;
        var legs = 2 + ((Math.random() * 3) | 0);
        for (var l = 0; l < legs; l++) {
          var steps = 2 + ((Math.random() * 6) | 0);
          x += d[0] * G * steps; y += d[1] * G * steps; len += Math.hypot(d[0], d[1]) * G * steps;
          pts.push([x, y]);
          /* turn 45° left or right, like the logo's bends */
          var k = dirs.indexOf(d), turn = [[4, 6], [4, 5], [5, 7], [6, 7], [0, 1], [1, 2], [0, 3], [2, 3]][k];
          d = dirs[turn[(Math.random() * 2) | 0]];
        }
        traces.push({ pts: pts, len: len, c: mix(Math.min(1, Math.max(0, pts[0][0] / w))), t: Math.random() * -2, speed: 0.12 + Math.random() * 0.18 });
      }
      /* the still layer, drawn once */
      base = document.createElement("canvas");
      base.width = w * dpr; base.height = h * dpr;
      var b = base.getContext("2d");
      b.setTransform(dpr, 0, 0, dpr, 0, 0);
      b.lineWidth = 1.4; b.lineJoin = "miter";
      traces.forEach(function (tr) {
        b.strokeStyle = rgba(tr.c, 0.16);
        b.beginPath(); b.moveTo(tr.pts[0][0], tr.pts[0][1]);
        for (var q = 1; q < tr.pts.length; q++) b.lineTo(tr.pts[q][0], tr.pts[q][1]);
        b.stroke();
        var e = tr.pts[tr.pts.length - 1];
        b.strokeStyle = rgba(tr.c, 0.3);
        b.beginPath(); b.arc(e[0], e[1], 4, 0, Math.PI * 2); b.stroke();
      });
    }
    function at(tr, dist) {
      for (var q = 1; q < tr.pts.length; q++) {
        var a = tr.pts[q - 1], c = tr.pts[q], seg = Math.hypot(c[0] - a[0], c[1] - a[1]);
        if (dist <= seg) return [a[0] + (c[0] - a[0]) * dist / seg, a[1] + (c[1] - a[1]) * dist / seg];
        dist -= seg;
      }
      return tr.pts[tr.pts.length - 1];
    }
    function resize() {
      var r = canvas.getBoundingClientRect();
      w = r.width; h = r.height;
      canvas.width = w * dpr; canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      build();
      draw(0);
    }
    function draw(dt) {
      ctx.clearRect(0, 0, w, h);
      if (base) ctx.drawImage(base, 0, 0, w, h);
      if (reduce) return;
      traces.forEach(function (tr) {
        tr.t += tr.speed * dt;
        if (tr.t < 0) return;
        var d = tr.t * tr.len;
        if (d > tr.len + 60) { tr.t = -1 - Math.random() * 4; return; }
        for (var k = 0; k < 8; k++) {          /* the pulse and its fading tail */
          var p = at(tr, Math.max(0, Math.min(tr.len, d - k * 6)));
          ctx.fillStyle = rgba(tr.c, (1 - k / 8) * 0.8);
          ctx.fillRect(p[0] - 1.5, p[1] - 1.5, 3, 3);
        }
        if (d >= tr.len) {                      /* the end ring lights up */
          var e = tr.pts[tr.pts.length - 1], f = 1 - (d - tr.len) / 60;
          ctx.strokeStyle = rgba(tr.c, f); ctx.lineWidth = 1.6;
          ctx.beginPath(); ctx.arc(e[0], e[1], 4 + (1 - f) * 6, 0, Math.PI * 2); ctx.stroke();
        }
      });
    }
    function frame(t) {
      if (!on) return;
      requestAnimationFrame(frame);
      if (t - last < 33) return;
      var dt = Math.min(0.1, (t - last) / 1000); last = t;
      draw(dt);
    }
    resize();
    var rt; window.addEventListener("resize", function () { clearTimeout(rt); rt = setTimeout(resize, 150); });
    if (reduce) return;
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (e) {
        var vis = e[0].isIntersecting && !document.hidden;
        if (vis && !on) { on = true; last = performance.now(); requestAnimationFrame(frame); } else if (!vis) on = false;
      }).observe(canvas);
    }
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && !on) { on = true; last = performance.now(); requestAnimationFrame(frame); } else if (document.hidden) on = false;
    });
    requestAnimationFrame(frame);
  }

  /* -------------------------------------------- typing terminal -- */
  function typer(el) {
    var lines = (el.getAttribute("data-lines") || "").split("|").filter(Boolean);
    if (!lines.length) return;
    if (reduce) { el.textContent = lines[0]; return; }
    var li = 0, ci = 0, del = false;
    (function tick() {
      var s = lines[li];
      el.textContent = s.slice(0, ci);
      if (!del && ci < s.length) { ci++; return setTimeout(tick, 38 + Math.random() * 40); }
      if (!del) { del = true; return setTimeout(tick, 2200); }
      if (ci > 0) { ci--; return setTimeout(tick, 14); }
      del = false; li = (li + 1) % lines.length; setTimeout(tick, 300);
    })();
  }

  /* ------------------------------------------- floating panels -- */
  /* The hero screenshots drift like bubbles: the pointer (mouse or finger)
     pushes them away, harder the faster it moves, and a spring brings them home. */
  function bubbles(stack) {
    var calm = stack.hasAttribute("data-calm");            /* only drifts: these are buttons, so they mustn't dodge the pointer */
    var els = [].slice.call(stack.querySelectorAll(".shot"));
    if (!els.length || reduce) return;
    var items = els.map(function (el, i) {
      return { el: el, x: 0, y: 0, vx: 0, vy: 0, r: 0, vr: 0, phase: i * 2.1, home: null };
    });
    var px = -1e4, py = -1e4, pvx = 0, pvy = 0, lastMove = 0, running = false, t0 = performance.now(), last = t0, measured = 0, seen = true;
    function measure() {
      items.forEach(function (it) {
        var r = it.el.getBoundingClientRect();
        it.home = { cx: r.left + r.width / 2 - it.x + window.scrollX, cy: r.top + r.height / 2 - it.y + window.scrollY, w: r.width, h: r.height };
      });
    }
    function point(x, y) {
      var now = performance.now(), dt = Math.max(16, now - lastMove);
      if (px > -1e4) { pvx = (x - px) / dt * 16; pvy = (y - py) / dt * 16; }
      px = x; py = y; lastMove = now;
      wake();
    }
    window.addEventListener("pointermove", function (e) { point(e.pageX, e.pageY); }, { passive: true });
    window.addEventListener("touchmove", function (e) { var t = e.touches[0]; if (t) point(t.pageX, t.pageY); }, { passive: true });
    window.addEventListener("pointerleave", function () { px = py = -1e4; });
    var rt; window.addEventListener("resize", function () { clearTimeout(rt); rt = setTimeout(measure, 150); });
    function step(now) {
      var dt = Math.min(0.05, (now - last) / 1000); last = now;
      var t = (now - t0) / 1000, moving = false;
      if (now - measured > 1000) { measured = now; measure(); }   /* tabs and resizes move the panels */
      var fresh = now - lastMove < 120;
      items.forEach(function (it) {
        if (!it.home || !it.home.w) return;
        var cx = it.home.cx + it.x, cy = it.home.cy + it.y;
        var dx = cx - px, dy = cy - py;
        var reach = Math.max(it.home.w, it.home.h) * 0.62;
        var d = Math.hypot(dx, dy);
        if (!calm && fresh && d < reach) {
          var f = (1 - d / reach);
          var speed = Math.min(40, Math.hypot(pvx, pvy));
          /* pushed away from the pointer and carried a little along its path */
          it.vx += (dx / (d || 1)) * f * (120 + speed * 30) * dt + pvx * f * 0.9;
          it.vy += (dy / (d || 1)) * f * (120 + speed * 30) * dt + pvy * f * 0.9;
          it.vr += (pvx * dy - pvy * dx) / (reach * reach) * f * 4;
        }
        /* gentle idle bob, a spring home, and water-like drag */
        var bobX = Math.sin(t * 0.6 + it.phase) * 4, bobY = Math.cos(t * 0.8 + it.phase) * 7;
        it.vx += ((bobX - it.x) * 5) * dt; it.vy += ((bobY - it.y) * 5) * dt; it.vr += (-it.r * 6) * dt;
        var drag = Math.pow(0.012, dt);
        it.vx *= drag; it.vy *= drag; it.vr *= drag;
        it.x += it.vx * dt * 6; it.y += it.vy * dt * 6; it.r += it.vr * dt * 6;
        it.x = Math.max(-160, Math.min(160, it.x)); it.y = Math.max(-120, Math.min(120, it.y)); it.r = Math.max(-8, Math.min(8, it.r));
        it.el.style.setProperty("--bx", it.x.toFixed(2) + "px");
        it.el.style.setProperty("--by", it.y.toFixed(2) + "px");
        it.el.style.setProperty("--br", it.r.toFixed(2) + "deg");
        if (Math.abs(it.vx) + Math.abs(it.vy) > 0.5) moving = true;
      });
      running = !document.hidden && seen;
      if (running) requestAnimationFrame(step);
    }
    function wake() { if (!running) { running = true; last = performance.now(); requestAnimationFrame(step); } }
    document.addEventListener("visibilitychange", function () { if (!document.hidden) wake(); });
    if ("IntersectionObserver" in window) new IntersectionObserver(function (e) { seen = e[0].isIntersecting; if (seen) wake(); }).observe(stack);
    /* start once the intro fade has finished, so it can take over the transform */
    setTimeout(function () { stack.classList.add("is-floating"); measure(); wake(); }, 1100);
  }

  /* Our work: pick a floating window to bring it forward and read about it. */
  function showcase(root) {
    var shots = [].slice.call(root.querySelectorAll(".show__shot"));
    shots.forEach(function (b) {
      b.addEventListener("click", function () {
        shots.forEach(function (o) {
          o.setAttribute("aria-pressed", o === b);
          document.getElementById(o.getAttribute("aria-controls")).classList.toggle("is-on", o === b);
        });
        b.parentNode.scrollTo({ left: b.offsetLeft - (b.parentNode.clientWidth - b.offsetWidth) / 2, behavior: reduce ? "auto" : "smooth" });
      });
    });
  }

  /* -------------------------------------------------- the console -- */
  function deck(root) {
    var panels = [].slice.call(root.querySelectorAll(":scope > .section[data-tab]"));
    var bar = root.querySelector(".deck__tabs");
    if (!panels.length || !bar) return;
    var tabs = panels.map(function (p, i) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "deck__tab"; b.setAttribute("role", "tab");
      b.id = "tab-" + p.id; b.setAttribute("aria-controls", p.id);
      b.innerHTML = '<span class="n">' + String(i + 1).padStart(2, "0") + "</span>" + p.getAttribute("data-tab");
      p.setAttribute("role", "tabpanel"); p.setAttribute("aria-labelledby", b.id);
      b.addEventListener("click", function () { show(p.id, true); });
      bar.appendChild(b);
      return b;
    });
    function show(id, scroll) {
      var hit = false;
      panels.forEach(function (p, i) {
        var on = p.id === id;
        hit = hit || on;
        p.classList.toggle("is-on", on);
        tabs[i].setAttribute("aria-selected", on ? "true" : "false");
        tabs[i].tabIndex = on ? 0 : -1;
        if (on) { /* keep the tab in view inside the bar, without moving the page */
          var t = tabs[i], l = t.offsetLeft - bar.offsetLeft;
          if (l < bar.scrollLeft || l + t.offsetWidth > bar.scrollLeft + bar.clientWidth) bar.scrollLeft = l - 24;
        }
      });
      if (!hit) return false;
      if (scroll && history.replaceState) history.replaceState(null, "", "#" + id);
      if (scroll) {
        var top = root.getBoundingClientRect().top + window.scrollY - 60;
        if (window.scrollY > top + 4 || window.scrollY < top - window.innerHeight) window.scrollTo({ top: top, behavior: reduce ? "auto" : "smooth" });
      }
      return true;
    }
    bar.addEventListener("keydown", function (e) {
      var i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      var j = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : -1;
      if (j < 0 || j >= tabs.length) return;
      e.preventDefault(); tabs[j].focus(); tabs[j].click();
    });
    /* Links to #services etc. (nav, buttons) open the tab instead of scrolling past it. */
    document.addEventListener("click", function (e) {
      var a = e.target.closest && e.target.closest('a[href^="#"], a[href^="/#"]');
      if (!a) return;
      var id = a.getAttribute("href").replace(/^\/?#/, "");
      if (id && document.getElementById(id) && panels.some(function (p) { return p.id === id; })) {
        e.preventDefault(); show(id, true);
        var nav = document.getElementById("navLinks"); if (nav) nav.classList.remove("open");
      }
    });
    var first = location.hash.slice(1);
    if (!(first && show(first, true))) show(panels[0].id, false);
  }

  document.addEventListener("DOMContentLoaded", function () {
    [].forEach.call(document.querySelectorAll("canvas.rain"), circuit);
    [].forEach.call(document.querySelectorAll(".hero__stack, .show__stage"), bubbles);
    [].forEach.call(document.querySelectorAll("[data-show]"), showcase);
    [].forEach.call(document.querySelectorAll("[data-lines]"), typer);
    [].forEach.call(document.querySelectorAll(".deck"), deck);
    /* Glitch copies of the hero title (its text is editable, so read it here). */
    [].forEach.call(document.querySelectorAll("[data-glitch]"), function (el) {
      el.classList.add("glitch"); el.setAttribute("data-text", el.textContent.replace(/\s+/g, " ").trim());
    });
    var nav = document.getElementById("nav");
    if (nav) document.documentElement.style.setProperty("--nav-h", nav.offsetHeight + "px");
  });
})();
