/* research-lab v2 app: routing, data, actions. Live mode talks to `lab serve`; snapshot mode reads window.LAB_SNAPSHOT. */
(function () {
  "use strict";
  var V = window.LabViews, el = document.getElementById("app"), snap = window.LAB_SNAPSHOT || null;
  var token = "", cache = {}, current = "", shown = "", turn = 0, version = "", landing = false;

  var m = location.hash.match(/token=([\w-]+)/);
  if (m) { token = m[1]; try { sessionStorage.setItem("labToken", token); } catch (e) {} history.replaceState(null, "", "#/"); landing = true; }
  else { try { token = sessionStorage.getItem("labToken") || ""; } catch (e) {} }
  var live = !snap && !!token;

  function api(path, params) {
    var q = Object.keys(params || {}).map(function (k) { return k + "=" + encodeURIComponent(params[k]); }).join("&");
    return fetch(path + (q ? "?" + q : ""), { headers: { "X-Lab-Token": token } }).then(function (r) {
      if (!r.ok) return r.json().then(function (j) { throw new Error(j.error || r.statusText); });
      var ct = r.headers.get("Content-Type") || "";
      return ct.indexOf("json") >= 0 ? r.json() : r.text();
    });
  }
  function homeState(hid) {
    if (snap) return Promise.resolve(snap.state);
    if (cache[hid]) return Promise.resolve(cache[hid]);
    return api("/api/state", { home: hid }).then(function (s) {
      if (version && s.version !== version) location.reload();  // the kit was upgraded under this page
      version = s.version; cache[hid] = s; return s; });
  }
  function labState() {
    if (snap) return Promise.resolve(snap.state.lab || { homes: [{ id: snap.state.home.id, title: snap.state.home.title, objective: snap.state.home.objective, preset: snap.state.home.preset, narratives: {}, signals: snap.state.signal_counts }] });
    return api("/api/lab");
  }
  function expDetail(hid, eid) {
    if (snap) return Promise.resolve((snap.exp || {})[eid] || { card: { id: eid, title: "Not in this snapshot" }, page: { questions: [] } });
    return api("/api/exp", { home: hid, id: eid });
  }

  // live: a refresh of the view already open, which keeps the reader's place. Otherwise it is a new page.
  function route(refresh) {
    refresh = refresh === true;
    var mine = ++turn;  // a slow answer for a page the reader has left is dropped
    function render(html) {
      if (mine !== turn) return;
      draw(html, refresh);
    }
    var h = location.hash.replace(/^#\/?/, "");
    var qs = {}, qi = h.indexOf("?");
    if (qi >= 0) { h.slice(qi + 1).split("&").forEach(function (p) { var kv = p.split("="); qs[kv[0]] = decodeURIComponent(kv[1] || ""); }); h = h.slice(0, qi); }
    var parts = h.split("/").filter(Boolean);
    if (snap && snap.state.home && !parts.length) parts = [snap.state.home.id];
    current = location.hash;
    var ctx = { live: live };
    if (!parts.length) return labState().then(function (s) {
      if (landing && (s.homes || []).length === 1) { landing = false; location.replace("#/" + s.homes[0].id); return; }  // one home: open it
      landing = false; render(V.lab(s)); }).catch(fail);
    function fail(e) { if (!refresh) render('<p class="error">' + V.esc(e.message) + "</p>"); }
    var hid = parts[0], a = parts[1] || "", b = parts[2] || "";
    return homeState(hid).then(function (s) {
      if (mine === turn) document.title = (V.needs(s) ? "(" + V.needs(s) + ") " : "") + s.home.title;
      if (!a) return render(V.home(s, ctx));
      if (a === "inbox") return render(V.inbox(s, ctx, qs));
      if (a === "map") return render(V.map(s, b));
      if (a === "knowledge") return render(V.knowledge(s, qs.q));
      if (a === "timeline") return render(V.timeline(s, b));
      if (a === "usage") return render(V.usage(s, ctx));
      if (a === "ops") return render(V.operations(s, ctx));
      if (a === "archive") return render(V.archive(s));
      if (/^E\d+$/i.test(a) && b === "run") {
        var x = (s.experiments || []).filter(function (e) { return e.id === a.toUpperCase(); })[0];
        return (x && x.run_ask ? api("/api/file", { home: hid, path: x.run_ask.file }) : Promise.resolve("")).then(function (t) { render(V.runFile(s, a.toUpperCase(), t)); });
      }
      if (/^E\d+/i.test(a)) return expDetail(hid, a.toUpperCase()).then(function (d) { render(V.experiment(s, d, ctx)); });
      if (/^N\d+$/i.test(a) && b === "paper") {
        var n = (s.narratives || []).filter(function (x) { return x.id === a.toUpperCase(); })[0];
        var getText = snap ? Promise.resolve(snap.state.paper_text || "") :
          (n && n.dir ? api("/api/file", { home: hid, path: "narratives/" + n.dir + "/paper/build/PAPER.md" }).catch(function () { return ""; }) : Promise.resolve(""));
        return getText.then(function (t) { render(V.paper(s, a.toUpperCase(), t, ctx)); });
      }
      if (/^N\d+/i.test(a)) return render(V.narrative(s, a.toUpperCase().split(".")[0], ctx));
      render(V.home(s, ctx));
    }).catch(fail);
  }

  function label(d) { var s = d.querySelector("summary"); return s ? s.textContent.replace(/\d+/g, "#") : ""; }
  function draw(html, refresh) {
    if (refresh && html === shown) return;
    var inSearch = document.activeElement && document.activeElement.id === "search";
    var y = window.scrollY, open = {}, hits = refresh && document.querySelector(".hits");
    if (refresh) document.querySelectorAll("#app details").forEach(function (d) { open[label(d)] = d.open; });
    el.innerHTML = html; shown = html;
    var s = document.getElementById("search");
    if (s) s.addEventListener("keydown", function (ev) { if (ev.key === "Enter") search(s.value); });
    if (refresh) document.querySelectorAll("#app details").forEach(function (d) { var k = label(d); if (k in open) d.open = open[k]; });
    if (hits) el.insertBefore(hits, el.children[2] || null);
    if (inSearch && s) s.focus();
    window.scrollTo(0, refresh ? y : 0);
  }
  function typing() { var a = document.activeElement; return !!a && /INPUT|TEXTAREA/.test(a.tagName) && !!a.value; }

  function search(q) {
    var hid = (location.hash.replace(/^#\/?/, "").split("/")[0]) || "";
    if (!q) return;
    if (snap) {
      var s = snap.state, ql = q.toLowerCase(), hits = [];
      (s.experiments || []).forEach(function (e) { if ((e.id + " " + e.title + " " + e.one_line).toLowerCase().indexOf(ql) >= 0) hits.push({ id: e.id, kind: "experiment", text: e.title }); });
      (s.narratives || []).forEach(function (n) { n.claims.forEach(function (c) { if (c.statement.toLowerCase().indexOf(ql) >= 0) hits.push({ id: n.id, kind: "claim", text: c.ref + " " + c.statement }); }); });
      return showHits(hid, hits);
    }
    api("/api/search", { home: hid, q: q }).then(function (hits) { showHits(hid, hits); });
  }
  function showHits(hid, hits) {
    var box = document.createElement("div");
    box.className = "hits";
    box.innerHTML = "<h2>Search</h2>" + (hits.length ? "<ul>" + hits.slice(0, 30).map(function (r) {
      var target = r.id.split(/[.:]/)[0];
      return '<li><a href="#/' + V.esc(r.home || hid) + "/" + V.esc(target) + '"><b>' + V.esc(r.id) + "</b></a> " + V.esc(r.kind) + " · " + V.esc(r.text.slice(0, 100)) + "</li>";
    }).join("") + "</ul>" : "<p>Nothing found.</p>");
    var old = document.querySelector(".hits"); if (old) old.remove();
    el.insertBefore(box, el.children[2] || null);
  }

  document.addEventListener("click", function (ev) {
    var b = ev.target.closest("button.act");
    if (!b || !live) return;
    var args = JSON.parse(b.getAttribute("data-args"));
    if (b.dataset.confirm && !confirm(b.dataset.confirm)) return;
    if (b.dataset.prompt) {
      var v = prompt(b.dataset.prompt);
      if (v === null || (b.dataset.need && !v.trim())) return;
      if (args[0] === "hunch" && args[1] === "adopt") { if (!v) return; args = args.concat(["--title", v]); }
      else if (args[0] === "hunch" && args[1] === "add") { if (!v) return; args = args.concat([v]); }
      else if (args[0] === "signal" || (args[0] === "hunch" && args[1] === "reject")) args = args.concat(args[0] === "signal" ? [v || "dismissed from the dashboard"] : ["--why", v]);
      else if (v) args = args.concat([v]);
    }
    var hid = location.hash.replace(/^#\/?/, "").split("/")[0];
    b.disabled = true;
    fetch("/api/action", { method: "POST", headers: { "Content-Type": "application/json", "X-Lab-Token": token },
      body: JSON.stringify({ args: args, home: hid }) }).then(function (r) { return r.json(); }).then(function (j) {
        toast(j.output || j.error || "done", j.code ? "bad" : "ok");
        cache = {}; shown = ""; route(true);
      }).catch(function (e) { toast(e.message, "bad"); b.disabled = false; });
  });

  function toast(text, kind) {
    var t = document.createElement("div");
    t.className = "toast " + kind; t.textContent = text.trim().slice(0, 400);
    document.body.appendChild(t); setTimeout(function () { t.remove(); }, 6000);
  }

  // a small card for marks that carry data-tip: the value, what it is, when
  var tip = null;
  function showTip(ev) {
    var m = ev.target.closest && ev.target.closest("[data-tip]");
    if (!m) { if (tip) { tip.remove(); tip = null; } return; }
    if (!tip) { tip = document.createElement("div"); tip.className = "tip"; document.body.appendChild(tip); }
    tip.textContent = "";
    JSON.parse(m.getAttribute("data-tip")).forEach(function (line, i) { var d = document.createElement(i ? "div" : "b"); d.textContent = line; tip.appendChild(d); });
    var r = m.getBoundingClientRect(), x = ev.clientX || r.left + r.width / 2;
    tip.style.left = Math.max(8, Math.min(x - tip.offsetWidth / 2, window.innerWidth - tip.offsetWidth - 8)) + "px";
    tip.style.top = (r.top - tip.offsetHeight - 8 > 0 ? r.top - tip.offsetHeight - 8 : r.bottom + 8) + "px";
  }
  ["pointermove", "focusin", "focusout", "scroll"].forEach(function (t) { document.addEventListener(t, t === "focusout" || t === "scroll" ? function () { if (tip) { tip.remove(); tip = null; } } : showTip, { passive: true }); });

  var g = false;
  document.addEventListener("keydown", function (ev) {
    if (/INPUT|TEXTAREA/.test(ev.target.tagName)) return;
    var hid = location.hash.replace(/^#\/?/, "").split("/")[0];
    if (ev.key === "/") { var s = document.getElementById("search"); if (s) { ev.preventDefault(); s.focus(); } return; }
    if (g) {
      g = false;
      var to = { h: "", i: "inbox", m: "map", k: "knowledge", t: "timeline", u: "usage", o: "ops" }[ev.key];
      if (to !== undefined && hid) location.hash = "#/" + hid + (to ? "/" + to : "");
      return;
    }
    if (ev.key === "g") g = true;
  });

  window.addEventListener("hashchange", function () { route(); });
  if (live && window.EventSource) {
    var es = new EventSource("/api/stream?token=" + encodeURIComponent(token));
    var pending = null, down = null;
    var refresh = function () {
      clearTimeout(pending);
      pending = setTimeout(function () {
        if (typing()) return refresh();  // wait until the reader has finished with the search box
        cache = {}; if (location.hash === current) route(true);
      }, 800);
    };
    es.addEventListener("change", refresh);
    es.onopen = function () { if (down) { down.remove(); down = null; refresh(); } };
    es.onerror = function () {  // the browser retries by itself, unless the server refused the token
      if (down) return;
      down = document.createElement("div"); down.className = "offline";
      down.textContent = "The dashboard's server isn't answering, so this page may be out of date (last update " + V.when(new Date().toISOString()) + "). It reconnects by itself; if it doesn't, run `python3 lab/lab.py serve` and open the link it prints.";
      document.body.insertBefore(down, document.body.firstChild);
    };
    setInterval(refresh, 60000);  // "5 min ago" and a late heartbeat change with the clock alone
  }
  if (!snap && !token) el.innerHTML = '<p class="error">Open the dashboard from the link <code>lab.py serve</code> printed (it carries the session token).</p>';
  else route();
})();
