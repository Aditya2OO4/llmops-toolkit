/* llmops guard.js (docs/GUARD.md 1b): optional click-timing beacon (numbers only).
 * Off when Do Not Track / Global Privacy Control is set. */
(function () {
  var s = document.currentScript, n = navigator, w = window, d = document;
  if (!s || w.__llmopsGuard) return;
  if (n.doNotTrack === "1" || w.doNotTrack === "1" || n.globalPrivacyControl === true) return;
  var svc = s.getAttribute("data-service"), key = s.getAttribute("data-key");
  if (!svc || !key) return;
  w.__llmopsGuard = 1;
  var env = s.getAttribute("data-env") || "local";
  var url = new URL(s.src).origin + "/v1/ingest?key=" + encodeURIComponent(key);
  var now = function () { return performance.now(); };
  var t0 = now(), first = null, clicks = [], keys = 0, bad = 0, moved = 0, scrolled = 0;
  var movedClicks = 0, scrolledClicks = 0, touch = 0, mouse = 0, dirty = 0, form = null, done = null, last = "";

  function g(f) { return function (e) { try { f(e); } catch (x) { } }; }
  function on(t, name, f, o) { t.addEventListener(name, g(f), o || true); }
  function act() { if (first === null) first = Math.round(now() - t0); dirty = 1; }
  function trust(e) { bad += e.isTrusted ? 0 : 1; }

  var visits = [], t = Date.now();
  try { visits = JSON.parse(sessionStorage.getItem("_lg") || "[]"); } catch (x) { visits = []; }
  visits = visits.filter(function (v) { return typeof v === "number" && t - v >= 0 && t - v < 60000; });
  visits.push(t);
  try { sessionStorage.setItem("_lg", JSON.stringify(visits)); } catch (x) { }
  var navGap = null;
  for (var i = 1; i < visits.length; i++) navGap = navGap === null ? visits[i] - visits[i - 1] : Math.min(navGap, visits[i] - visits[i - 1]);

  on(d, "pointermove", function () { moved = 1; }, { passive: true, capture: true });
  on(w, "scroll", function () { scrolled = 1; }, { passive: true, capture: true });
  on(d, "pointerdown", function (e) { if (e.pointerType === "touch") touch = 1; else mouse = 1; });
  on(d, "click", function (e) {
    trust(e); act();
    if (!e.detail) { keys++; return; }
    clicks.push(now());
    movedClicks += moved; scrolledClicks += scrolled;
  });
  on(d, "keydown", function (e) { trust(e); keys++; act(); });
  on(d, "focusin", function (e) {
    var el = e.target;
    if (el && el.form && /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) && (!form || form.el !== el.form)) form = { el: el.form, at: now(), auto: 0, f: [] };
  });
  on(d, "input", function (e) {
    trust(e);
    var k = e.inputType, el = e.target;
    if (!form || el.form !== form.el) return;
    if (form.f.indexOf(el) < 0) form.f.push(el);
    if (!k || k === "insertReplacementText" || k === "insertFromPaste" || k === "insertFromDrop") form.auto = 1;
  });
  on(d, "submit", function (e) {
    trust(e);
    if (!form || form.el !== e.target) return;
    var auto = form.auto;
    for (var j = 0; j < form.f.length; j++) {
      try { if (form.f[j].matches(":-webkit-autofill") || form.f[j].matches(":autofill")) auto = 1; } catch (x) { }
    }
    done = { ms: Math.round(now() - form.at), n: form.f.length, auto: auto };
    send(1);
  });

  function pick(list, q) { return list.length ? Math.round(list[Math.floor((list.length - 1) * q)]) : null; }
  var pg = s.getAttribute("data-page"), ok = (s.getAttribute("data-pages") || "").split(",");
  function page() {
    return pg ? pg.slice(0, 200) : (location.pathname || "/").split("/").map(function (p, i) {
      if (ok[0] && i && p) return i > 1 ? ":id" : ok.indexOf(p) < 0 ? ":other" : p;
      return /^\d+$|^[0-9a-f]{8,}$|@/i.test(p) || p.length > 24 ? ":id" : p;
    }).join("/").slice(0, 200) || "/";
  }
  function report() {
    var gaps = [];
    for (var j = 1; j < clicks.length; j++) gaps.push(clicks[j] - clicks[j - 1]);
    gaps.sort(function (a, b) { return a - b; });
    var c = clicks.length;
    return {
      type: "interaction", service: svc, env: env, ts: Date.now() / 1000, page: page(),
      input_mode: touch ? "touch" : mouse || c ? "mouse" : keys ? "keyboard_only" : "mouse",
      ms_to_first_action: first, click_gap_ms_p10: pick(gaps, 0.1), click_gap_ms_median: pick(gaps, 0.5),
      clicks: c, keys: keys, pages_per_min: visits.length, nav_gap_ms_min: navGap,
      form_fill_ms: done ? done.ms : null, form_fields: done ? done.n : 0, autofill: !!(done && done.auto),
      pointer_moved_before_click: !c || movedClicks * 2 >= c, scrolled_before_click: !!c && scrolledClicks * 2 >= c,
      untrusted_events: bad
    };
  }
  function send(force) {
    var body = JSON.stringify([report()]), same = body.replace(/"ts":[^,]*,/, "");
    if (!force && same === last) return;
    last = same;
    dirty = 0;
    try { if (n.sendBeacon && n.sendBeacon(url, new Blob([body], { type: "text/plain" }))) return; } catch (x) { }
    try { fetch(url, { method: "POST", body: body, mode: "no-cors", keepalive: true, headers: { "Content-Type": "text/plain" } }); } catch (x) { }
  }
  setInterval(g(function () { if (dirty) send(); }), 10000);
  on(w, "pagehide", function () { send(); });
  on(d, "visibilitychange", function () { if (d.visibilityState === "hidden") send(); });
})();
