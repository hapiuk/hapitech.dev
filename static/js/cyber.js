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
