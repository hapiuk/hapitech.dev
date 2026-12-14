/* HapiTech cyber layer: digital rain, a typing terminal line, and the
   tabbed console (sections become tabs, so the page stays short).
   Without JS every section simply shows, one after another. */
(function () {
  "use strict";
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ------------------------------------------------ digital rain -- */
  function rain(canvas) {
    if (reduce || !canvas.getContext) return;
    var ctx = canvas.getContext("2d");
    var glyphs = "アカサタナハマヤラワ0123456789ABCDEF<>/{}[]$#*+=-_HAPITECH".split("");
    var size = 16, cols = [], w = 0, h = 0, dpr = Math.min(window.devicePixelRatio || 1, 2), last = 0, on = true;
    function resize() {
      var r = canvas.getBoundingClientRect();
      w = r.width; h = r.height;
      canvas.width = w * dpr; canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      var n = Math.ceil(w / size);
      cols = [];
      for (var i = 0; i < n; i++) cols.push(Math.random() * h / size - h / size * 0.3);
    }
    function frame(t) {
      if (!on) return;
      requestAnimationFrame(frame);
      if (t - last < 55) return;              /* ~18 fps: calm, cheap */
      last = t;
      ctx.fillStyle = "rgba(5,7,10,0.16)";
      ctx.fillRect(0, 0, w, h);
      ctx.font = size + "px 'Geist Mono', monospace";
      for (var i = 0; i < cols.length; i++) {
        var y = cols[i] * size;
        var ch = glyphs[(Math.random() * glyphs.length) | 0];
        var hot = Math.random() < 0.012;
        ctx.fillStyle = hot ? "#ff2bd6" : (Math.random() < 0.08 ? "#d8fff0" : "#00ffa8");
        ctx.fillText(ch, i * size, y);
        if (y > h && Math.random() > 0.975) cols[i] = 0;
        cols[i] += 1;
      }
    }
    resize();
    window.addEventListener("resize", resize);
    /* Pause when off screen or the tab is hidden. */
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (e) {
        var vis = e[0].isIntersecting && !document.hidden;
        if (vis && !on) { on = true; requestAnimationFrame(frame); } else if (!vis) on = false;
      }).observe(canvas);
    }
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && !on) { on = true; requestAnimationFrame(frame); } else if (document.hidden) on = false;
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

  /* ------------------------------------------- scramble on hover -- */
  function scramble(el) {
    var text = el.textContent, busy = false, chars = "!<>-_\\/[]{}=+*^?#01";
    el.addEventListener("mouseenter", function () {
      if (busy || reduce) return; busy = true;
      var f = 0, n = text.length;
      (function step() {
        var out = "";
        for (var i = 0; i < n; i++) out += i < f / 2 ? text[i] : (text[i] === " " ? " " : chars[(Math.random() * chars.length) | 0]);
        el.textContent = out;
        if (f++ < n * 2) requestAnimationFrame(step); else { el.textContent = text; busy = false; }
      })();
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
    [].forEach.call(document.querySelectorAll("canvas.rain"), rain);
    [].forEach.call(document.querySelectorAll("[data-lines]"), typer);
    [].forEach.call(document.querySelectorAll(".deck"), deck);
    [].forEach.call(document.querySelectorAll(".nav__links a:not(.btn)"), scramble);
    /* Glitch copies of the hero title (its text is editable, so read it here). */
    [].forEach.call(document.querySelectorAll("[data-glitch]"), function (el) {
      el.classList.add("glitch"); el.setAttribute("data-text", el.textContent.replace(/\s+/g, " ").trim());
    });
    var nav = document.getElementById("nav");
    if (nav) document.documentElement.style.setProperty("--nav-h", nav.offsetHeight + "px");
  });
})();
