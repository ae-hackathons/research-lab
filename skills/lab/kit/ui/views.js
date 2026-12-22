/* research-lab v2 views. Each view is a pure function of the compiled state that returns HTML.
   No view renders all of a level below its own: every list has a cap (docs/13). Labels come from the state. */
(function (root) {
  "use strict";

  var CAPS = { brief: 5, decisions: 8, board: 10, running: 12, runs: 10, mail: 10, calls: 12, inbox: 10, knowledge: 20, timeline: 60, signals: 20,
               log: 30, archive: 10, connections: 8, agents: 30, jobs: 30, progress: 60, sessions: 40 };
  var JOB = { CHECK: "being checked", HELD: "checked, waiting", REJECTED: "sent back to fix", FETCHING: "bringing results back", PENDING: "in the queue" };
  var MARK = { supported: "●", contested: "◐", refuted: "✕", weak: "◔", testing: "◌", open: "○", cut: "–" };

  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function md(s) { // the small subset of markdown the records use: **bold**, *em*, `code`
    return esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|[^*])\*([^*]+)\*/g, "$1<i>$2</i>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  }
  function attr(o) { return esc(JSON.stringify(o)); }
  function link(href, text, cls) { return '<a href="#' + esc(href) + '"' + (cls ? ' class="' + cls + '"' : "") + ">" + text + "</a>"; }
  function when(t) { // on the reader's own clock
    if (!t) return "";
    var d = new Date(t);
    if (isNaN(d)) return esc(String(t).slice(0, 16));
    var mo = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][d.getMonth()];
    return mo + " " + d.getDate() + ", " + ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
  }
  function ago(t) {
    var m = Math.round((Date.now() - Date.parse(t)) / 60000);
    return isNaN(m) ? "" : m < 1 ? "just now" : m < 60 ? m + " min ago" : m < 2880 ? Math.round(m / 60) + " h ago" : Math.round(m / 1440) + " days ago";
  }
  function usd(n) { return "$" + (+n).toFixed(2) + " at list price"; }
  function day(t) { return t ? when(t).split(",")[0] : ""; }
  function tok(n) { n = +n || 0; return n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n); }
  function badge(text, kind) { return '<span class="badge ' + esc(kind || text) + '">' + esc(text) + "</span>"; }
  function more(n, href, what) { return n > 0 ? '<p class="more">' + link(href, "+ " + n + " more " + (what || "")) + "</p>" : ""; }
  function section(title, body, extra) {
    return '<section><h2>' + esc(title) + (extra ? ' <span class="aside">' + extra + "</span>" : "") + "</h2>" + body + "</section>";
  }
  function btn(label, args, opts) {
    opts = opts || {};
    return '<button class="act' + (opts.primary ? " primary" : "") + '" data-args="' + attr(args) + '"' +
      (opts.prompt ? ' data-prompt="' + esc(opts.prompt) + '"' : "") + (opts.need ? ' data-need="1"' : "") + (opts.confirm ? ' data-confirm="' + esc(opts.confirm) + '"' : "") +
      ">" + esc(label) + "</button>";
  }
  function marks(list) {
    return '<span class="marks" title="core claims">' + (list || []).map(function (m) {
      return '<span class="m ' + esc(m) + '" title="' + esc(m) + '">' + (MARK[m] || "?") + "</span>";
    }).join("") + "</span>";
  }
  function byId(list) { var o = {}; (list || []).forEach(function (x) { o[x.id] = x; }); return o; }
  function hid(state) { return state.home.id; }
  function H(state, rest) { return "/" + hid(state) + (rest ? "/" + rest : ""); }
  function words(s, n) { var w = String(s || "").split(/\s+/); return w.slice(0, n).join(" ") + (w.length > n ? "…" : ""); }

  // What waits on the researcher: open decisions, steps only they can run, and messages agents sent them.
  function openMail(state) { return (state.mail || []).filter(function (m) { return m.state === "open"; }); }
  function runAsks(state) { return (state.experiments || []).filter(function (e) { return e.run_ask; }); }
  function needs(state) { return (state.decisions || []).length + openMail(state).length + runAsks(state).length; }

  function header(state, crumbs, right) {
    var need = needs(state);
    var h = state.home, obj = h.objective || {};
    var nav = [["", "Home"], ["inbox", "Inbox"], ["map", "Map"], ["knowledge", "Knowledge"], ["timeline", "Timeline"], ["usage", "Usage"], ["ops", "Operations"]];
    return '<header class="top"><div class="crumbs">' + link("/", "Lab") + " / " + link(H(state), esc(h.id)) +
      (crumbs ? " / " + crumbs : "") + '</div><div class="right">' + (right || "") + "objective v" + esc(obj.version || 0) +
      " · " + esc(h.preset) + (state.snapshot ? " · snapshot " + when(state.snapshot.taken) : "") +
      '</div></header><nav class="tabs">' + nav.map(function (n) { return link(H(state, n[0]), esc(n[1]) + (n[0] === "inbox" && need ? ' <span class="count" title="waiting on you">' + need + "</span>" : "")); }).join("") +
      '<input id="search" type="search" placeholder="Search  /" autocomplete="off"></nav>';
  }

  // ------------------------------------------------------------ Lab
  function lab(labState) {
    var rows = (labState.homes || []).map(function (h) {
      var n = h.narratives || {}, sg = h.signals || {};
      var burn = (h.gpu_hours_week_budget ? Math.round(100 * h.gpu_hours_week / h.gpu_hours_week_budget) + "% of GPU week" : "") +
        (h.tokens_today ? (h.gpu_hours_week_budget ? " · " : "") + tok(h.tokens_today) + " tokens today" : "");
      return "<tr><td>" + link("/" + h.id, "<b>" + esc(h.id) + "</b>") + '<div class="sub">' + esc(h.title) + "</div></td><td>" +
        esc((h.objective || {}).mode || "") + " · " + esc(h.preset) + '<div class="sub">' + esc(words((h.objective || {}).goal, 18)) +
        "</div></td><td>" + ["active", "seed", "complete", "dropped"].map(function (k) { return n[k] ? n[k] + " " + k : ""; })
        .filter(Boolean).join(" · ") + "</td><td>" + (h.decisions_open ? badge(h.decisions_open + " decisions", "due") : "") +
        "</td><td>" + (sg.bad ? badge(sg.bad + " bad", "bad") : "") + (sg.warn ? " " + badge(sg.warn + " warn", "warn") : "") +
        "</td><td>" + esc(burn) + "</td></tr>";
    }).join("");
    return '<header class="top"><div class="crumbs"><b>Lab</b></div><div class="right">' + when(labState.compiled) +
      "</div></header>" + section("Homes", '<table class="list"><thead><tr><th>Home</th><th>Objective</th><th>Narratives</th>' +
      "<th>Decisions</th><th>Signals</th><th>Budget</th></tr></thead><tbody>" + rows + "</tbody></table>");
  }

  // ------------------------------------------------------------ Home (the supervisor view)
  function home(state, ctx) {
    ctx = ctx || {};
    var h = state.home, obj = h.objective || {};
    var out = header(state);
    out += '<div class="title"><h1>' + esc(h.title) + "</h1><p>" + md(obj.goal || "No objective written yet.") + "</p></div>";
    out += rightNow(state, ctx) + whileAway(state, ctx);
    var b = state.brief || { items: [] };
    out += section("Since you looked", "<ol class=\"brief\">" + b.items.slice(0, CAPS.brief).map(function (it) {
      var to = it.link === "operations" || it.link === "signals" ? "ops" : it.link;
      return "<li>" + md(it.text) + (it.link ? " " + link(H(state, to), "▸", "go") : "") + "</li>";
    }).join("") + "</ol>", (b.since ? "since " + when(b.since) : "since the start") + (ctx.live ? " " + btn("Mark seen", ["brief"], {}) : ""));
    var ds = state.decisions || [], at = state.attention || {};
    if (ds.length) {
      out += section("Decisions (" + ds.length + ")", ds.slice(0, CAPS.decisions).map(function (d) { return decision(d, ctx); }).join("") +
        more(ds.length - CAPS.decisions, H(state, "ops"), "decisions"), "attention " + esc(at.today) + "/" + esc(at.cap) + " today");
    }
    var mail = openMail(state);
    var runs = runAsks(state), also = [];
    if (runs.length) also.push(runs.map(function (e) { return e.id; }).join(", ") + (runs.length > 1 ? " wait" : " waits") + " for you to run a step");
    if (mail.length) also.push(mail.length + " message" + (mail.length > 1 ? "s" : "") + " for you");
    if (also.length) out += '<p class="note">' + esc(also.join(" · ")) + " " + link(H(state, "inbox"), "▸ open the inbox") + "</p>";
    out += section("Narratives", board(state), "");
    var prog = inProgress(state), sc = state.signal_counts || {};
    out += section("Experiments in progress (" + prog.length + ")", (prog.length ? '<ul class="rows">' + prog.slice(0, CAPS.running).map(function (e) {
      return expLine(state, e, ' data-cap="running"'); }).join("") + "</ul>" : '<p class="sub">None.</p>') + more(prog.length - CAPS.running, H(state, "ops"), "in progress"),
      "signals: " + link(H(state, "ops"), (sc.bad || 0) + " bad · " + (sc.warn || 0) + " warn · " + (sc.info || 0) + " info"));
    if ((h.directives || []).length) {
      out += section("Directives", '<ul class="rows">' + h.directives.map(function (r) {
        return "<li><b>" + esc(r.id) + "</b> “" + esc(r.text) + "”" + (r.expires ? ' <span class="sub">until ' + when(r.expires) + "</span>" : "") + "</li>";
      }).join("") + "</ul>");
    }
    return out;
  }

  // Is the lab on, and what is each live agent doing? A snapshot has no heartbeat, so it says nothing here.
  function rightNow(state, ctx) {
    var o = state.operations || {}, hb = o.heartbeat;
    if (!hb) return "";
    var live = (o.agents || []).filter(function (a) { return a.state === "running" || a.state === "idle"; });
    var late = hb.state === "running" && hb.last_beat && hb.every && Date.now() - Date.parse(hb.last_beat) > hb.every * 3 * 60000 + 60000;
    var on = hb.state === "running", line;
    if (!on) line = badge("off", "bad") + " The heartbeat " + (hb.state === "never run" ? "has not been started" : "has stopped" + (hb.last_beat ? " (last beat " + when(hb.last_beat) + ")" : "")) +
      ", so no new agents start. Start it with <code>python3 lab/lab.py run</code>.";
    else if (late) line = badge("late", "warn") + " No beat since " + when(hb.last_beat) + ". The computer may have been asleep.";
    else if (hb.limit) line = badge("resting", "warn") + " " + esc(hb.limit.why.charAt(0).toUpperCase() + hb.limit.why.slice(1)) + ". Agents start again by themselves after " + when(hb.limit.resumes) + ".";
    else if (hb.outage) line = badge("waiting", "warn") + " Agents can't reach Claude, so the lab tries one at each beat: " + esc(hb.outage);
    else if ((hb.paused || []).length) line = badge("paused", "bad") + " " + esc(hb.paused[0]);
    else line = badge("on", "supported") + " " + (live.length ? live.length + " agent" + (live.length > 1 ? "s" : "") + " working" : "no agent needed right now");
    if (on) line += ' <span class="sub">' + (hb.last_beat ? "checked " + when(hb.last_beat) : "") + (hb.next_beat && !late ? ", next " + when(hb.next_beat) : "") + "</span>";
    return section("Right now", "<p>" + line + "</p>" + deciderLine(state, ctx) + usageLine(state) + (live.length ? '<p class="sub">' + esc(who(live)) + "</p>" : ""));
  }

  // Who answers right now: the researcher, or the decider because they have been quiet.
  function deciderLine(state, ctx) {
    var d = state.decider;
    if (!d) return "";
    if (!d.on) return '<p class="sub">The decider is off, so decisions without a default wait for you. ' + (ctx && ctx.live ? btn("Turn it on", ["decider", "on"]) : "") + "</p>";
    var at = d.last ? Date.parse(d.last) + d.after_minutes * 60000 : 0;
    return '<p class="sub">' + (d.away || at < Date.now() ? "You're away, so the decider answers for you" + (d.marked || !d.last ? "" : " (you last did something " + when(d.last) + ")") + ". Do anything here and it stops." :
      "The decider answers for you from " + when(new Date(at).toISOString()) + " if you do nothing here until then. " + (ctx && ctx.live ? btn("I'm away now", ["decider", "away"]) : "")) + "</p>";
  }

  // What the decider did that the researcher hasn't looked over yet.
  function whileAway(state, ctx) {
    var d = state.decider, cs = (d && d.calls) || [];
    if (!cs.length) return "";
    return section("Decided while you were away (" + cs.length + ")", cs.slice(0, CAPS.calls).map(function (c) {
      var head = '<div class="dhead"><b>' + (c.kind === "move" ? link(H(state, c.id), esc(c.id)) : esc(c.id)) + "</b> " + esc(c.title) + '<span class="due">' + when(c.time) + "</span></div>";
      if (c.kind === "move") return '<div class="decision" data-cap="calls">' + head + "<p>" + badge(c.move, c.move === "drop" ? "bad" : "warn") + " " + md(c.why) + "</p>" +
        (ctx.live ? "<p>" + btn("I disagree", ["judge", c.id, "--overrule"], { prompt: "Why? The director gets this, and undoes the " + c.move + ".", need: true }) + "</p>" : "") + "</div>";
      return '<div class="decision" data-cap="calls">' + head + "<p><b>" + esc(c.chose) + ".</b> " + esc(c.label) + '</p><p class="why"><b>Why:</b> ' + md(c.why) + "</p>" +
        (ctx.live ? '<ul class="opts">' + c.others.map(function (o) {
          return "<li>" + btn(o.key + " instead", ["decide", c.id, o.key], { prompt: "Why? (kept as you write it)" + (c.ran ? " What " + c.chose + " already ran isn't undone by itself; the director is told to." : "") }) + " " + esc(o.label) + "</li>"; }).join("") + "</ul>" : "") + "</div>";
    }).join("") + (cs.length > CAPS.calls ? '<p class="sub">+ ' + (cs.length - CAPS.calls) + " more (lab.py decisions --all)</p>" : ""),
      ctx.live ? btn("All fine", ["decider", "ok"]) : "");
  }

  // The decider's three marks on a line, and what it wants done about it.
  var TONE = { moving: "supported", solid: "supported", high: "supported", slow: "warn", fixable: "warn", some: "", waiting: "", stuck: "bad", broken: "bad", low: "bad" };
  function verdict(j) {
    if (!j) return "";
    return '<span class="verdict' + (j.overruled ? " over" : "") + '">' + [["progress", "progress"], ["soundness", "approach"], ["relevance", "relevance"]].map(function (a) {
      var m = j[a[0]]; return '<span title="' + esc(m.why) + '">' + a[1] + " " + badge(m.mark, TONE[m.mark] || "plain") + "</span>"; }).join(" ") +
      " <b>▸ " + esc(j.move) + "</b>" + (j.overruled ? " (you overruled it)" : "") + "</span>";
  }
  function judged(state, j, hist, ctx) {
    if (!j) return "";
    var body = "<p>" + verdict(j) + "</p><p>" + md(j.why) + '</p><dl class="kv">' + [["progress", "Progress"], ["soundness", "Approach"], ["relevance", "Relevance"]].map(function (a) {
      return "<dt>" + a[1] + "</dt><dd>" + md(j[a[0]].why) + "</dd>"; }).join("") + (j.next ? "<dt>Next look</dt><dd>" + md(j.next) + "</dd>" : "") +
      (j.promised ? "<dt>Last time it expected</dt><dd>" + md(j.promised) + "</dd>" : "") + (j.overruled ? "<dt>You said</dt><dd>" + md(j.overruled.why) + "</dd>" : "") + "</dl>";
    if (ctx.live && !j.overruled) body += "<p>" + btn("I disagree", ["judge", j.target, "--overrule"], { prompt: "Why? The decider and the director both get this.", need: true }) + "</p>";
    var old = (hist || []).slice(0, -1).reverse();
    if (old.length) body += "<details><summary>Earlier judgements (" + old.length + ")</summary><ul>" + old.map(function (x) {
      return "<li>" + when(x.time) + " " + verdict(x) + '<div class="sub">' + esc(x.why) + "</div></li>"; }).join("") + "</ul></details>";
    return section("Worth pursuing?", body, "judged " + when(j.time) + (j.strikes > 1 ? " · weak " + j.strikes + " times in a row" : ""));
  }

  // The Claude plan's limits as last reported: "5-hour session 12% used, resets Dec 15, 20:50 · week 39%"
  function usageLine(state) {
    var u = (state.operations || {}).usage, w = u && u.now && u.now.windows, five = w && w.five_hour, week = w && w.seven_day;
    if (!five && !week) return "";
    return '<p class="sub">Claude limits: ' + [five ? "this 5-hour session " + Math.round(five.used * 100) + "% used, resets " + when(five.resets) : "no report yet for this 5-hour session",
      week ? "week " + Math.round(week.used * 100) + "%" : ""].filter(Boolean).join(" · ") + (u.now.extra ? " " + badge("on extra usage", "bad") : "") + " " + link(H(state, "usage"), "▸ history") + "</p>";
  }

  // "director · critics on E007, E014 · runners on E006, E008"
  function who(live) {
    var by = {};
    live.forEach(function (a) { (by[a.role] = by[a.role] || []).push(a.target); });
    return Object.keys(by).sort().map(function (r) {
      return r === "director" ? "director" : r + (by[r].length > 1 ? "s" : "") + " on " + by[r].sort().join(", "); }).join(" · ");
  }

  function inProgress(state) {
    var rank = { running: 0, registered: 1, designed: 2, idea: 3, paused: 4 };
    return (state.experiments || []).filter(function (e) { return e.state in rank; }).sort(function (x, y) {
      return rank[x.state] - rank[y.state] || (x.id < y.id ? -1 : 1); });
  }

  function expLine(state, e, extra) {
    var on = ((state.operations || {}).agents || []).filter(function (a) { return a.target === e.id && (a.state === "running" || a.state === "idle"); });
    var pre = "runner-" + e.id + ": ", held = ((((state.operations || {}).heartbeat || {}).skipped) || []).filter(function (x) { return x.indexOf(pre) === 0; }).map(function (x) { return x.slice(pre.length); })[0];
    var parts = [e.doing || e.state, (e.claims || []).slice(0, 2).join(", ") || (e.pool ? "pool" : e.narrative || ""),
      on.map(function (a) { return a.role + " working on " + (a.host || "claude") + (a.started ? ", started " + ago(a.started) : ""); }).join(" and ") || (!held || e.run_ask ? "" : held.indexOf("max_") >= 0 ? "runner starts when there is room" : "runner held: " + held), e.jobs && e.jobs.length ? e.jobs.length + " jobs" : ""].filter(Boolean);
    return "<li" + (extra || "") + ">" + link(H(state, e.id), "<b>" + esc(e.id) + "</b>") + " " + esc(parts.join(" · ")) + '<div class="sub">' + esc(e.title) + "</div>" + verdict(e.judgement) + "</li>";
  }

  // A step only the researcher can run. The runner wrote the instructions in the experiment's folder.
  function runCard(state, e, ctx) {
    var r = e.run_ask;
    return '<div class="decision" data-cap="runs"><div class="dhead"><b>Run ' + esc(e.id) + " step " + esc(r.step) + "</b> " + esc(e.title) + '<span class="due">' + when(r.time) + "</span></div>" +
      '<p class="why">' + md(r.intro) + "</p><p>" + link(H(state, e.id + "/run"), "Read the instructions") + ' <span class="sub">' + esc(r.path) + "</span></p>" +
      (ctx.live ? "<p>" + btn("It's done", ["mail", "runner-" + e.id], { prompt: "What came back, and where are the files? This goes to " + e.id + "'s runner and starts it.", primary: true, need: true }) + "</p>" : "") + "</div>";
  }
  function runFile(state, eid, text) {
    var e = byId(state.experiments)[eid] || { id: eid, title: "" };
    return header(state, link(H(state, eid), esc(eid)) + " / run") + '<div class="title"><h1>' + esc(eid) + ": what to run</h1><p>" + esc(e.title) + "</p>" +
      (e.run_ask ? '<p class="sub">' + esc(e.run_ask.path) + "</p>" : "") + "</div>" + (text ? '<article class="paper run"><pre>' + esc(text) + "</pre></article>" : '<p class="sub">Nothing to run right now.</p>');
  }

  // A message an agent sent the researcher. Long ones fold.
  function message(m, ctx) {
    var w = String(m.text || "").split(/\s+/), long = w.length > 60;
    return '<div class="decision" data-cap="mail"><div class="dhead"><b>From ' + esc(m.from) + '</b><span class="due">' + when(m.time) + "</span></div>" +
      (long ? "<details><summary>" + md(words(m.text, 40)) + '</summary><p class="why">' + md(m.text) + "</p></details>" : '<p class="why">' + md(m.text) + "</p>") +
      (ctx.live ? "<p>" + btn("Reply", ["mail", "researcher", "--done", String(m.n)], { prompt: "Your reply to " + m.from, primary: true, need: true }) +
        btn("Mark read", ["mail", "researcher", "--done", String(m.n)]) + "</p>" : "") + "</div>";
  }

  function decision(d, ctx) {
    var opts = (d.options || []).map(function (o) {
      var tag = (o.key === d.recommend ? " · recommended" : "") + (o.key === d["default"] ? " · default" : "");
      var runs = o.apply && o.apply.length ? '<div class="runs"><code>lab ' + esc(o.apply.join(" ")) + "</code></div>" : "";
      return '<li><b>' + esc(o.key) + ".</b> " + esc(o.label) + '<span class="sub">' + esc(tag) + "</span>" +
        (ctx.live ? " " + btn(o.key, ["decide", d.id, o.key], { prompt: "Why? (optional, kept verbatim)", primary: o.key === d.recommend }) : "") +
        runs + "</li>";
    }).join("");
    return '<div class="decision" data-cap="decisions"><div class="dhead"><b>' + esc(d.id) + "</b> " + esc(d.title) +
      '<span class="due">' + (d.due ? "due " + when(d.due) : "no deadline") + " · " + (d["default"] ? "default: " + esc(d["default"]) : "no default (" + esc(d.level) + ")") +
      (d.over_cap ? " · over the attention cap" : "") + "</span></div>" + (d.blocks && d.blocks.length ? '<div class="sub">blocks ' + esc(d.blocks.join(", ")) + "</div>" : "") +
      '<p class="why">' + md(d.why) + "</p>" + (d.by ? '<div class="sub">asked by ' + esc(d.by) + "</div>" : "") +
      (d.researcher_only ? '<div class="sub">Only you can answer this: ' + esc(d.researcher_only) + "</div>" : d.decider_at ? '<div class="sub">' +
        (Date.parse(d.decider_at) < Date.now() ? "The decider answers this next if you don't." : "The decider answers at " + when(d.decider_at) + " if you don't.") + " " +
        (ctx.live ? btn("Keep it for me", ["decisions", d.id, "--keep"]) : "") + "</div>" : "") +
      (d.error ? '<div class="err">Option ' + esc(d.failed_option || "") + " could not be applied: " + esc(d.error) + "</div>" : "") +
      "<ul class=\"opts\">" + opts + "</ul></div>";
  }

  function board(state) {
    var by = byId(state.narratives), rows = (state.board || []).slice(0, CAPS.board).map(function (id) {
      var n = by[id], hl = n.health || {}, hs = hl.health || "";
      if (hs === "stalled") hs += " " + (hl.days || 0) + "d";
      var burn = n.burn != null ? Math.round(n.burn * 100) : null;
      return '<tr data-cap="board"><td>' + link(H(state, n.id), "<b>" + esc(n.id) + "</b>") + "</td><td>" + link(H(state, n.id), esc(n.title)) +
        (n.pinned ? " 📌" : "") + '<div class="sub">' + esc(words(n.one_line || n.thesis, 22)) + "</div>" + verdict(n.judgement) + "</td><td class=\"nw\">" + marks(n.marks) + " " +
        esc(n.core_supported + "/" + n.core_total) + " core</td><td>" + badge(n.stage) + "</td><td>" + badge(hs || "-", hl.health || "") +
        "</td><td>" + (burn != null ? '<span class="bar"><span style="width:' + Math.min(burn, 100) + '%"></span></span> ' + burn + "%" : "-") +
        "</td><td>" + (n.running || []).length + "</td></tr>";
    });
    var tail = [];
    if ((state.seeds || []).length) tail.push(state.seeds.length + " seed" + (state.seeds.length > 1 ? "s" : "") + " waiting");
    tail.push("exploration pool " + (state.pool || []).length + "/" + (((state.home.limits || {}).exploration || {}).max_running || "?"));
    var closed = (state.closed_narratives || []).map(function (i) { return by[i]; });
    var comp = closed.filter(function (n) { return n.state === "complete"; }).length, drop = closed.filter(function (n) { return n.state === "dropped"; }).length;
    if (comp || drop) tail.push(link(H(state, "archive"), comp + " complete · " + drop + " dropped (archive)"));
    return '<table class="list board"><thead><tr><th></th><th>Narrative</th><th>Claims</th><th>Stage</th><th>Health</th><th>Budget</th><th>Running</th></tr></thead><tbody>' +
      (rows.join("") || '<tr><td colspan="7" class="sub">No active narratives yet.</td></tr>') + "</tbody></table>" +
      more((state.board || []).length - CAPS.board, H(state, "archive"), "narratives") + '<p class="tail">+ ' + tail.join(" · ") + "</p>";
  }

  // ------------------------------------------------------------ Narrative
  function narrative(state, nid, ctx) {
    ctx = ctx || {};
    var n = byId(state.narratives)[nid];
    if (!n) return header(state) + '<p class="empty">No narrative ' + esc(nid) + ".</p>";
    var out = header(state, esc(n.id), "");
    out += '<div class="title"><h1>' + esc(n.id) + " · " + esc(n.title) + "</h1><p>" + badge(n.stage) + " " +
      (n.health ? badge(n.health.health, n.health.health) + " " : "") + "since " + day(n.created) + " · paper: " + link(H(state, n.id + "/paper"), esc(n.paper)) +
      (ctx.live && n.state === "active" ? " " + btn(n.pinned ? "Unpin" : "Pin", ["narr", "set", n.id, "pinned", n.pinned ? "false" : "true"]) : "") + "</p></div>";
    out += '<dl class="page">' + (n.page || []).map(function (q) {
      return "<dt>" + esc(q.ask) + "</dt><dd>" + (q.items && q.items.length ? "<ul>" + q.items.map(function (x) { return "<li>" + md(x) + "</li>"; }).join("") + "</ul>"
        : (q.text ? md(q.text) : '<span class="sub">Not answered yet.</span>')) + "</dd>";
    }).join("") + "</dl>";
    out += judged(state, n.judgement, n.judgements, ctx);
    out += section("Ledger", '<table class="list"><thead><tr><th>Claim</th><th></th><th>Status</th><th>Evidence</th></tr></thead><tbody>' +
      n.claims.map(function (c) {
        var evs = c.evidence || [];
        var ev = evs.slice(0, 3).map(function (e) {
          return link(H(state, e.hyp.split(".")[0]), esc(e.hyp)) + " " + esc(e.status) + (e.direction === "against" ? " <b>against</b>" : "") +
            (e.strong ? "" : ' <span class="sub">(weak: ' + esc(e.short.join("; ")) + ")</span>");
        }).join("<br>") + (evs.length > 3 ? '<br><span class="sub">+ ' + (evs.length - 3) + " more</span>" : "") || (c.targeting && c.targeting.length ? "testing in " + c.targeting.map(function (x) { return link(H(state, x), esc(x)); }).join(", ") : '<span class="sub">' + esc(c.still_needed || "no test yet") + "</span>");
        var st = c.cut ? "cut" : c.status;
        return "<tr><td><b>" + esc(c.id) + "</b> " + esc(c.role === "core" ? "core" : "supp.") + "</td><td>" + (c.cut ? "<s>" + esc(c.statement) + "</s>" : esc(c.statement)) +
          (c.scope ? '<div class="sub">scope: ' + esc(c.scope) + "</div>" : "") + "</td><td>" + badge((MARK[st] || "") + " " + st, st) +
          (c.override ? '<div class="sub">overridden</div>' : "") + "</td><td>" + ev + "</td></tr>";
      }).join("") + "</tbody></table>");
    var groups = Object.keys(n.by_claim || {}).map(function (cid) {
      var xs = n.by_claim[cid];
      return xs.length ? "<b>" + esc(cid) + ":</b> " + xs.slice(0, 6).map(function (e) {
        return link(H(state, e.id), esc(e.id)) + " " + esc(e.verdict || e.state);
      }).join(", ") + (xs.length > 6 ? " +" + (xs.length - 6) : "") : "";
    }).filter(Boolean);
    out += section("Experiments by claim", groups.length ? "<p>" + groups.join(" · ") + "</p>" : '<p class="sub">None yet.</p>',
      (n.experiments || []).length + " in all");
    if ((n.connections || []).length) {
      out += section("Connections", '<ul class="rows">' + n.connections.slice(0, CAPS.connections).map(function (x) {
        return "<li><b>" + esc(x.id) + "</b> " + esc(x.a) + " " + badge(x.type, x.type === "contradicts" ? "bad" : "") + " " + esc(x.b) + (x.state === "proposed" ? " " + badge("proposed", "warn") : "") + ' <span class="sub">' + esc(x.verdict_why || x.why) + "</span></li>";
      }).join("") + "</ul>");
    }
    var hist = (n.history || []);
    if (hist.length > 1) {
      out += '<details><summary>Thesis history (' + hist.length + ")</summary><ul>" + hist.map(function (h) {
        return "<li>v" + esc(h.version) + " " + day(h.time) + ": " + esc(h.thesis) + ' <span class="sub">' + esc(h.reason) + "</span></li>";
      }).join("") + "</ul></details>";
    }
    var b = n.budget || {};
    out += '<details><summary>Budget</summary><p>' + esc(n.spent_gpu_hours) + " GPU-hours spent" + (b.gpu_hours ? " of " + esc(b.gpu_hours) : " (no budget set)") +
      " · " + tok(n.spent_tokens) + " tokens" + (b.tokens ? " of " + tok(b.tokens) : "") +
      (n.spent_agent_hours ? " · " + esc(n.spent_agent_hours) + " agent-hours" + (b.agent_hours ? " of " + esc(b.agent_hours) : "") : "") +
      (n.spent_usd ? " · " + esc(usd(n.spent_usd)) : "") +
      (b.until ? " · until " + day(b.until) : "") + "</p></details>";
    out += '<p class="tail">' + link(H(state, "map/" + n.id), "Map") + " · " + link(H(state, "timeline/" + n.id), "Timeline for " + esc(n.id)) + "</p>";
    return out;
  }

  // ------------------------------------------------------------ Experiment
  function experiment(state, detail, ctx) {
    ctx = ctx || {};
    var c = detail.card || {}, p = detail.page || {};
    var out = header(state, (c.narrative ? link(H(state, c.narrative), esc(c.narrative)) + " / " : (c.pool ? "pool / " : "")) + esc(c.id));
    var step = p.step != null && (c.state === "registered" || c.state === "running") ? " · step " + p.step + " of " + Math.max(p.steps - 1, 0) : "";
    var tlabel = ((detail.template || {}).verdict_labels || {})[c.verdict] || c.verdict;
    out += '<div class="title"><h1>' + esc(c.id) + " · " + esc(c.title) + "</h1><p>" + badge(c.state) + esc(step) +
      (c.verdict ? " · verdict " + badge(tlabel, c.verdict === "GO" ? "supported" : c.verdict === "NO-GO" ? "refuted" : "weak") : "") +
      " · template <code>" + esc(c.template) + "</code> · " + (c.narrative ? link(H(state, c.narrative), esc(c.narrative)) : "exploration pool" +
      (c.explore_deadline ? ", due " + when(c.explore_deadline) : "")) + ((p.claims || []).length ? " ▸ " + esc(p.claims.join(", ")) : "") + "</p></div>";
    if ((p.missing || []).length) out += '<p class="note">Still to answer for ' + esc(c.state) + ": " + esc(p.missing.join(", ")) + "</p>";
    var eff = (byId(state.experiments)[c.id] || {}).effort;
    if (eff) {
      var spent = eff.sessions + " runner session" + (eff.sessions === 1 ? "" : "s") + ", " + (+eff.hours).toFixed(1) + " hours";
      var cap = Object.keys(eff.budget || {}).filter(function (k) { return eff.budget[k]; }).map(function (k) { return eff.budget[k] + " " + k; }).join(" or ");
      out += eff.over ? '<p class="note">' + badge("dead end", "bad") + " " + esc(spent) + " since anything settled" + (eff.level > 1 ? ", after a reroute" : "") +
        ". No runner starts until it is " + (eff.level > 1 ? "parked or dropped" : "sharpened, repaired, pivoted or ended") + ".</p>"
        : '<p class="sub">Since anything settled: ' + esc(spent) + (cap ? " (rerouted at " + esc(cap) + ")" : "") + "</p>";
    }
    out += '<dl class="page">' + (p.questions || []).map(function (q) {
      var body = q.items && q.items.length ? "<ul>" + q.items.slice(0, 5).map(function (x) { return "<li>" + md(x) + "</li>"; }).join("") + "</ul>" +
        (q.items.length > 5 ? '<p class="sub">+ ' + (q.items.length - 5) + " more in the details</p>" : "")
        : (q.text ? md(q.text) : '<span class="sub">' + (q.due ? "Not answered yet." : "Later.") + "</span>");
      return "<dt>" + esc(q.ask) + "</dt><dd>" + body + "</dd>";
    }).join("") + "</dl>";
    out += judged(state, (byId(state.experiments)[c.id] || {}).judgement, [], ctx);
    out += '<h2 class="details-h">Details</h2>';
    if (c.hunch) out += '<details open><summary>The hunch</summary><blockquote>' + esc(c.hunch) + "</blockquote></details>";
    var df = c.design_fields || {};
    if (Object.keys(df).length) out += "<details><summary>Design</summary><dl class=\"kv\">" + Object.keys(df).map(function (k) {
      return "<dt>" + esc(k.replace(/_/g, " ")) + "</dt><dd>" + md(df[k]) + "</dd>"; }).join("") + "</dl></details>";
    if ((c.ladder || []).length) out += "<details open><summary>Ladder</summary><table class=\"list\"><thead><tr><th>Step</th><th>Question</th><th>Cost</th><th>Go if</th><th>Outcome</th></tr></thead><tbody>" +
      c.ladder.map(function (s) { return "<tr><td>" + esc(s.step) + "</td><td>" + esc(s.question) + "</td><td>" + esc(s.cost) + "</td><td>" + esc(s.go) +
        "</td><td>" + badge(s.outcome || "pending", s.outcome === "pass" ? "supported" : s.outcome === "fail" ? "refuted" : s.outcome) + (s.note ? '<div class="sub">' + esc(s.note) + "</div>" : "") + "</td></tr>"; }).join("") + "</tbody></table></details>";
    if ((c.hypotheses || []).length) out += "<details open><summary>Hypotheses (" + c.hypotheses.length + ")</summary><table class=\"list\"><thead><tr><th>Id</th><th>Claim</th><th>Statement</th><th>Prior</th><th>Status</th><th>Result</th></tr></thead><tbody>" +
      c.hypotheses.map(function (h) { return "<tr><td>" + esc(h.id) + "</td><td>" + esc(h.claim || "exploratory") + "</td><td>" + esc(h.statement) + "</td><td>" + esc(h.prior) +
        "</td><td>" + badge(h.status + (h.post_hoc ? " (post hoc)" : ""), h.status === "holds" ? "supported" : h.status === "fails" ? "refuted" : h.status) + "</td><td>" + esc(h.result) +
        (h.qualifier ? '<div class="sub">' + esc(h.qualifier) + "</div>" : "") + "</td></tr>"; }).join("") + "</tbody></table></details>";
    var facts = detail.facts || {}, fk = Object.keys(facts);
    if (fk.length) out += "<details><summary>Facts (" + fk.length + ")</summary><table class=\"list\"><thead><tr><th>Name</th><th>Value</th><th>Source</th></tr></thead><tbody>" +
      fk.map(function (k) { var v = facts[k].versions[facts[k].versions.length - 1];
        return '<tr><td><code>' + esc(c.id + ":" + k) + "</code></td><td>" + esc(v.value) + (v.unit ? " " + esc(v.unit) : "") + (v.ci ? ' <span class="sub">95% CI ' + esc(v.ci[0]) + " to " + esc(v.ci[1]) + "</span>" : "") +
          (v.seeds ? ' <span class="sub">' + esc(v.seeds) + " seeds</span>" : "") + (facts[k].versions.length > 1 ? ' <span class="sub">(v' + facts[k].versions.length + ")</span>" : "") +
          "</td><td>" + esc(v.source) + "</td></tr>"; }).join("") + "</tbody></table></details>";
    var val = c.validity || {};
    if (Object.keys(val).length) out += "<details><summary>Validity checks</summary><ul>" + Object.keys(val).map(function (k) {
      return "<li>" + esc(k.replace(/_/g, " ")) + " " + badge(val[k].result, val[k].result === "pass" ? "supported" : val[k].result === "fail" ? "refuted" : "") + ' <span class="sub">' + esc(val[k].note) + "</span></li>"; }).join("") + "</ul></details>";
    if (detail.prereg) out += "<details><summary>Pre-registration</summary><p>Frozen " + when(detail.prereg.registered_at) + ". Kill: " + esc(detail.prereg.kill) + "</p><ul>" +
      (detail.prereg.hypotheses || []).map(function (h) { return "<li><b>" + esc(h.id) + "</b> " + esc(h.statement) + ' <span class="sub">prior ' + esc(h.prior) + " ▸ " + esc(h.claim || "exploratory") + "</span></li>"; }).join("") +
      "</ul>" + ((detail.prereg.amendments || []).length ? "<p>Amendments: " + detail.prereg.amendments.map(function (a) { return "#" + a.n + " " + esc(a.text); }).join("; ") + "</p>" : "") + "</details>";
    if ((detail.signals || []).length) out += "<details open><summary>Signals (" + detail.signals.length + ")</summary><ul>" + detail.signals.map(function (s) {
      return "<li>" + badge(s.severity, s.severity) + " <b>" + esc(s.id) + "</b> " + esc(s.title) + ' <span class="sub">' + esc(s.detector) + " ▸ " + esc(s.suggested_move) + " · " + esc(s.state) + "</span></li>"; }).join("") + "</ul></details>";
    var revs = detail.reviews || [];
    if (revs.length) out += "<details open><summary>Reviews (" + revs.length + ")</summary><ul class=\"log\">" + revs.slice().reverse().map(function (r) {
      var pts = r.points || [], answers = r.answers || {}, critic = r.critic_host || (pts.filter(function (x) { return x.host; })[0] || {}).host;
      var verdict = r.state === "closed" ? badge(r.verdict, r.verdict === "pass" ? "supported" : r.verdict === "fail" ? "refuted" : r.verdict) : badge("open", "warn");
      return "<li><b>" + esc(r.id) + "</b> " + esc(r.kind) + " review " + verdict + (critic ? ' <span class="sub">critic on ' + esc(critic) +
        (r.work_host ? ", work on " + esc(r.work_host) : "") + "</span>" : "") + (pts.length ? "<ul>" + pts.map(function (x) {
          return "<li>" + esc(x.id) + (x.blocking ? " (blocking)" : "") + " " + esc(x.text) + ' <span class="sub">' + esc(x.by) + "</span>" +
            (answers[x.id] || []).map(function (a) { return '<div class="sub">Answer: ' + esc(a.text) + " (" + esc(a.by) + ")</div>"; }).join("") + "</li>";
        }).join("") + "</ul>" : "") + (r.why ? '<div class="sub">' + esc(r.verdict) + ": " + esc(r.why) + "</div>" : "") + "</li>";
    }).join("") + "</ul></details>";
    var log = detail.log || [];
    out += "<details><summary>Log (" + (detail.log_total || log.length) + ")</summary><ul class=\"log\">" + log.slice(-CAPS.log).reverse().map(function (e) {
      return "<li><span class=\"sub\">" + when(e.time) + "</span> " + badge(e.kind, "kind") + " " + md(e.text) + (e.by ? ' <span class="sub">' + esc(e.by) + "</span>" : "") + "</li>"; }).join("") +
      "</ul>" + (log.length > CAPS.log ? '<p class="sub">Showing the last ' + CAPS.log + "; LOG.md has them all.</p>" : "") + "</details>";
    if ((c.contributors || []).length) out += '<p class="tail">Contributors: ' + c.contributors.map(function (x) { return esc(x.name) + " (" + esc(x.kind) + ")"; }).join("; ") + "</p>";
    return out;
  }

  // ------------------------------------------------------------ Inbox
  function inbox(state, ctx, filter) {
    ctx = ctx || {}; filter = filter || {};
    var rows = (state.inbox || []).filter(function (h) {
      return (!filter.source || h.source === filter.source) && (!filter.narrative || h.narrative === filter.narrative);
    });
    var srcs = {}; (state.inbox || []).forEach(function (h) { srcs[h.source] = (srcs[h.source] || 0) + 1; });
    var out = header(state, "Inbox");
    var ds = state.decisions || [], runs = runAsks(state), mail = openMail(state).slice().reverse();
    var ord = (state.decider || {}).order || {}, first = ord.order || [], place = function (e) { var i = first.indexOf(e.id); return i < 0 ? 999 : i; };
    runs = runs.slice().sort(function (x, y) { return place(x) - place(y); });
    out += '<div class="title"><h1>Inbox</h1></div>' + whileAway(state, ctx) + section("Needs you (" + needs(state) + ")", needs(state) ?
      ds.slice(0, CAPS.decisions).map(function (d) { return decision(d, ctx); }).join("") +
      (ds.length > CAPS.decisions ? '<p class="sub">+ ' + (ds.length - CAPS.decisions) + " more decisions (lab.py decisions)</p>" : "") +
      (runs.length > 1 && place(runs[0]) < 999 ? '<p class="note">Run <b>' + esc(runs[0].id) + "</b> first. " + md(ord.why) + "</p>" : "") +
      runs.slice(0, CAPS.runs).map(function (e) { return runCard(state, e, ctx); }).join("") +
      (runs.length > CAPS.runs ? '<p class="sub">+ ' + (runs.length - CAPS.runs) + " more to run (lab.py status)</p>" : "") +
      mail.slice(0, CAPS.mail).map(function (m) { return message(m, ctx); }).join("") +
      (mail.length > CAPS.mail ? '<p class="sub">+ ' + (mail.length - CAPS.mail) + " older messages (lab.py mail researcher --read)</p>" : "") :
      '<p class="sub">Nothing needs you. Decisions and messages from the lab\'s agents show up here.</p>');
    out += "<h2>Hunches (" + (state.inbox || []).length + ')</h2><p class="sub">The director sorts these by itself; step in only if you want to.' + (Object.keys(srcs).length > 1 ? " " : "") + Object.keys(srcs).map(function (k) {
      return link(H(state, "inbox?source=" + k), esc(srcs[k] + " " + k)); }).join(" · ") + "</p>";
    if (rows.length) out += '<table class="list"><thead><tr><th>Id</th><th>Hunch</th><th>From</th><th>For</th><th>Score</th><th></th></tr></thead><tbody>' + rows.slice(0, CAPS.inbox).map(function (h) {
      var sc = (h.score || {}).value;
      return '<tr data-cap="inbox"><td><b>' + esc(h.id) + "</b></td><td>" + esc(words(h.text, 30)) + "</td><td>" + esc(h.source) + ((h.parents || []).length ? " ← " + esc(h.parents.join(", ")) : "") +
        "</td><td>" + esc((h.claims || []).join(", ") || h.narrative || "-") + "</td><td>" + (sc != null ? Number(sc).toFixed(2) : "") + "</td><td>" +
        (ctx.live ? btn("Adopt", ["hunch", "adopt", h.id].concat(h.narrative ? ["--narrative", h.narrative] : ["--pool"]), { prompt: "The experiment's title, a question of 15 words at most" }) +
          btn("Park", ["hunch", "park", h.id]) + btn("Reject", ["hunch", "reject", h.id], { prompt: "Why? (kept verbatim)" }) : "") + "</td></tr>";
    }).join("") + "</tbody></table>" + (rows.length > CAPS.inbox ? '<p class="sub">Showing the top ' + CAPS.inbox + " of " + rows.length + " by score. Filter by source to see others.</p>" : "");
    var props = (state.connections || []).filter(function (x) { return x.state === "proposed"; });
    if (props.length) out += section("Proposed links (" + props.length + ")", '<p class="sub">Computed from results in different narratives. Each confirmed link files its hunch here.</p><ul class="rows">' +
      props.slice(0, CAPS.connections).map(function (x) {
        return "<li><b>" + esc(x.id) + "</b> " + link(H(state, String(x.a).split(/[.:]/)[0]), esc(x.a)) + " " + badge(x.type, x.type === "contradicts" ? "bad" : "") + " " +
          link(H(state, String(x.b).split(/[.:]/)[0]), esc(x.b)) + ((x.also || []).length ? " and " + x.also.map(function (e) { return link(H(state, String(e).split(/[.:]/)[0]), esc(e)); }).join(", ") : "") +
          ' <span class="sub">' + esc(x.why) + (x.test ? " Test: " + esc(x.test) : "") + "</span>" +
          (ctx.live ? " " + btn("Confirm", ["connect", x.id, "--confirm"], { prompt: "Why does the link hold?" }) + btn("Reject", ["connect", x.id, "--reject"], { prompt: "Why not?" }) : "") + "</li>";
      }).join("") + "</ul>");
    var c = state.hunch_counts || {};
    out += '<p class="tail">' + Object.keys(c).map(function (k) { return esc(c[k] + " " + k); }).join(" · ") + "</p>";
    if (ctx.live) out += '<p>' + btn("File a hunch", ["hunch", "add"], { prompt: "Your hunch, in your own words" }) + "</p>";
    return out;
  }

  // ------------------------------------------------------------ Map: a graph around one narrative
  function map(state, nid) {
    var by = byId(state.narratives), ids = (state.board || []).concat(state.seeds || []);
    nid = nid || ids[0] || (state.narratives[0] || {}).id;
    var n = by[nid];
    var out = header(state, "Map");
    if (!n) return out + '<p class="empty">No narratives yet.</p>';
    out += '<div class="title"><h1>Map · ' + esc(n.id) + " " + esc(n.title) + "</h1><p>Focus: " + ids.slice(0, 10).map(function (i) {
      return i === nid ? "<b>" + esc(i) + "</b>" : link(H(state, "map/" + i), esc(i)); }).join(" · ") + "</p></div>";
    var claims = n.claims.filter(function (c) { return !c.cut; });
    var ex = byId(state.experiments);
    var W = 900, rowH = 70, H_ = Math.max(claims.length * rowH + 60, 200);
    var s = '<svg class="map" viewBox="0 0 ' + W + " " + H_ + '" role="img" aria-label="Map of ' + esc(n.id) + '">';
    var cx = 360, ny = H_ / 2;
    s += '<g class="node narr"><rect x="20" y="' + (ny - 24) + '" width="200" height="48" rx="6"></rect><text x="30" y="' + (ny - 4) + '">' + esc(n.id) + '</text><text class="sub" x="30" y="' + (ny + 14) + '">' + esc(words(n.title, 5)) + "</text></g>";
    claims.forEach(function (c, i) {
      var y = 40 + i * rowH;
      s += '<path class="edge" d="M220 ' + ny + " C 280 " + ny + ", 280 " + (y + 18) + ", " + cx + " " + (y + 18) + '"></path>';
      s += '<g class="node claim ' + esc(c.status) + '"><rect x="' + cx + '" y="' + y + '" width="230" height="36" rx="6"></rect><text x="' + (cx + 8) + '" y="' + (y + 15) + '">' +
        esc(c.id + " " + (MARK[c.status] || "") + " " + c.status) + '</text><text class="sub" x="' + (cx + 8) + '" y="' + (y + 30) + '">' + esc(words(c.statement, 6)) + "</text></g>";
      (n.by_claim[c.id] || []).slice(0, 5).forEach(function (e, j) {
        var x = 640 + j * 50;
        s += '<line class="edge" x1="' + (cx + 230) + '" y1="' + (y + 18) + '" x2="' + (x + 20) + '" y2="' + (y + 18) + '"></line>';
        s += '<a href="#' + esc(H(state, e.id)) + '"><g class="node exp ' + esc(e.verdict || e.state) + '"><circle cx="' + (x + 20) + '" cy="' + (y + 18) + '" r="16"></circle><text x="' + (x + 20) + '" y="' + (y + 22) + '" text-anchor="middle">' + esc(e.id.slice(1)) + "</text></g></a>";
      });
    });
    s += "</svg>";
    out += s;
    var cons = n.connections || [];
    out += section("Connections out", cons.length ? '<ul class="rows">' + cons.slice(0, CAPS.connections).map(function (x) {
      var other = x.other || (String(x.a).indexOf(n.id) === 0 ? x.b : x.a), oid = String(other).split(/[.:]/)[0];
      return "<li>" + badge(x.type, x.type === "contradicts" ? "bad" : x.type === "supports" ? "supported" : "") + " " + (by[oid] ? link(H(state, "map/" + oid), esc(other)) : esc(other)) + ' <span class="sub">' + esc(x.why) + "</span></li>";
    }).join("") + "</ul>" : '<p class="sub">None recorded.</p>');
    return out;
  }

  // ------------------------------------------------------------ Knowledge
  function knowledge(state, q) {
    var titles = { holds: "What holds", fails: "What failed (don't re-run without a new angle)", open: "Open questions", lesson: "Lessons about method" };
    var all = (state.knowledge || []).filter(function (k) { return !q || (k.claim + " " + k.id).toLowerCase().indexOf(String(q).toLowerCase()) >= 0; });
    var out = header(state, "Knowledge") + '<div class="title"><h1>Knowledge</h1><p>' + all.length + " entries" + (q ? " matching “" + esc(q) + "”" : "") + "</p></div>";
    ["holds", "fails", "open", "lesson"].forEach(function (k) {
      var xs = all.filter(function (e) { return e.kind === k; });
      out += section(titles[k] + " (" + xs.length + ")", xs.length ? '<ul class="rows">' + xs.slice(0, CAPS.knowledge).map(function (e) {
        return '<li data-cap="knowledge"><b>' + esc(e.id) + "</b> " + md(e.claim) + (e.strength ? " <i>" + esc(e.strength) + "</i>" : "") + ' <span class="sub">' +
          (e.exps || []).map(function (x) { return link(H(state, x), esc(x)); }).join(", ") + " · " + day(e.since) + "</span></li>";
      }).join("") + "</ul>" + (xs.length > CAPS.knowledge ? '<p class="sub">+ ' + (xs.length - CAPS.knowledge) + " older; search to find them.</p>" : "") : '<p class="sub">None yet.</p>');
    });
    return out;
  }

  // ------------------------------------------------------------ Timeline: lanes are narratives, milestones only
  function timeline(state, focus) {
    var ms = (state.timeline || []).filter(function (m) { return !focus || m.lane === focus; });
    var out = header(state, "Timeline");
    var r = state.range || {};
    out += '<div class="title"><h1>Timeline' + (focus ? " · " + esc(focus) : "") + "</h1><p>" + (r.first ? when(r.first) + " → " + when(r.last) + " · " : "") +
      esc(ms.length) + " milestones of " + esc(r.events || 0) + " events" + (focus ? " · " + link(H(state, "timeline"), "all lanes") : "") + "</p></div>";
    if (!ms.length) return out + '<p class="empty">Nothing yet.</p>';
    var lanes = [], seen = {};
    ms.forEach(function (m) { if (!seen[m.lane]) { seen[m.lane] = 1; lanes.push(m.lane); } });
    var t0 = Date.parse(ms[0].t), t1 = Date.parse(ms[ms.length - 1].t); if (t1 <= t0) t1 = t0 + 3600e3;
    var W = 900, L = 90, laneH = 26, Hh = lanes.length * laneH + 30;
    var svg = '<svg class="timeline" viewBox="0 0 ' + W + " " + Hh + '" role="img" aria-label="Milestones by narrative">';
    lanes.forEach(function (ln, i) {
      var y = 20 + i * laneH;
      svg += '<text x="4" y="' + (y + 4) + '" class="lane">' + esc(ln) + '</text><line class="laneline" x1="' + L + '" y1="' + y + '" x2="' + (W - 10) + '" y2="' + y + '"></line>';
    });
    ms.forEach(function (m) {
      var x = L + (W - L - 20) * (Date.parse(m.t) - t0) / (t1 - t0), y = 20 + lanes.indexOf(m.lane) * laneH;
      svg += '<circle class="ms ' + esc(m.kind) + '" cx="' + x.toFixed(1) + '" cy="' + y + '" r="5"><title>' + esc(when(m.t) + " " + m.kind + " " + m.target + ": " + m.text) + "</title></circle>";
    });
    svg += '<text x="' + L + '" y="' + (Hh - 4) + '" class="sub">' + esc(when(ms[0].t)) + '</text><text x="' + (W - 10) + '" y="' + (Hh - 4) + '" class="sub" text-anchor="end">' + esc(when(ms[ms.length - 1].t)) + "</text></svg>";
    out += svg;
    out += section("Latest milestones", '<ul class="log">' + ms.slice(-CAPS.timeline).reverse().map(function (m) {
      return "<li><span class=\"sub\">" + when(m.t) + "</span> " + badge(m.kind, "kind") + " " + link(H(state, m.lane === "home" || m.lane === "pool" || m.lane === "other" ? m.target : m.lane), esc(m.target)) + " " + md(m.text) + "</li>";
    }).join("") + "</ul>");
    return out;
  }

  // ------------------------------------------------------------ Operations
  function operations(state, ctx) {
    ctx = ctx || {};
    var o = state.operations || {}, out = header(state, "Operations") + '<div class="title"><h1>Operations</h1></div>';
    var hb = o.heartbeat;
    if (hb) {
      var hbBody = hb.state === "never run" ? '<p class="sub">Not started. <code>lab.py run</code> keeps the lab going: it ticks, polls compute and starts the agents the lab needs.</p>' :
        "<p>" + badge(hb.state, hb.state === "running" ? "supported" : "warn") + (hb.every ? " every " + esc(hb.every) + " minutes" : "") +
        (hb.last_beat ? " · last beat " + when(hb.last_beat) : "") + (hb.next_beat ? " · next " + when(hb.next_beat) : "") + "</p>" +
        ((hb.spawned || []).length ? "<ul>" + hb.spawned.map(function (x) { return "<li>started " + esc(x.name) + ": " + esc(x.why) + "</li>"; }).join("") + "</ul>" : "") +
        ((hb.paused || []).length ? "<p>" + badge("paused", "bad") + " " + esc(hb.paused[0]) + "</p>" : "") +
        ((hb.skipped || []).length ? "<details><summary>Held back (" + hb.skipped.length + ")</summary><ul>" + hb.skipped.map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("") + "</ul></details>" : "") +
        ((hb.errors || []).length ? '<p class="err">' + esc(hb.errors.join("; ")) + "</p>" : "");
      out += section("Heartbeat", hbBody);
    }
    var sp = o.spend;
    if (sp) {
      var td = sp.today || {}, wk = sp.week || {}, cp = sp.caps || {};
      var capTok = cp.home_tokens_per_day || cp.tokens_per_day;
      var spBody = "<p><b>Today</b> " + tok(td.tokens) + " tokens" + (capTok ? " of " + tok(capTok) : "") + (td.usd ? " · " + esc(usd(td.usd)) : "") +
        " · " + esc(td.agent_hours || 0) + " agent-hours in " + esc(td.sessions || 0) + " sessions · " + esc(td.gpu_hours || 0) + " GPU-hours</p>" +
        '<p class="sub">in ' + tok(td.input) + ", out " + tok(td.output) + ", cache read " + tok(td.cache_read) + ", cache write " + tok(td.cache_write) + "</p>" +
        "<p><b>7 days</b> " + tok(wk.tokens) + " tokens" + (wk.usd ? " · " + esc(usd(wk.usd)) : "") + " · " + esc(wk.agent_hours || 0) + " agent-hours · " +
        esc(wk.gpu_hours || 0) + " GPU-hours</p>" + (td.usd || wk.usd ? '<p class="sub">Dollars are what the tokens would cost on the API. With a Claude subscription, use within the plan\'s limits isn\'t billed; extra usage past a limit can be. ' + link(H(state, "usage"), "▸ usage by session") + '</p>' : "") +
        ((sp.over || []).length ? "<p>" + badge("over a cap", "bad") + " " + esc(sp.over.join("; ")) + "</p>" : "");
      var days = (sp.days || []).filter(function (d) { return d.tokens || d.gpu_hours || d.usd; });
      if (days.length) spBody += '<table class="list"><thead><tr><th>Day</th><th>Tokens</th><th>$ list</th><th>Agent-h</th><th>GPU-h</th></tr></thead><tbody>' +
        days.map(function (d) { return "<tr><td>" + esc(d.day) + "</td><td>" + tok(d.tokens) + "</td><td>" + esc((+d.usd || 0).toFixed(2)) + "</td><td>" + esc(d.agent_hours) + "</td><td>" + esc(d.gpu_hours) + "</td></tr>"; }).join("") + "</tbody></table>";
      var bn = sp.by_narrative || {}, bk = Object.keys(bn);
      if (bk.length) spBody += "<details><summary>By narrative (" + bk.length + ")</summary><ul>" + bk.map(function (k) {
        return "<li>" + link(H(state, k), esc(k)) + " " + tok(bn[k].tokens) + " tokens · " + esc(bn[k].gpu_hours) + " GPU-hours</li>"; }).join("") + "</ul></details>";
      var br = sp.by_role || {}, rk = Object.keys(br);
      if (rk.length) spBody += "<details><summary>By role</summary><ul>" + rk.map(function (k) {
        return "<li>" + esc(k) + " " + tok(br[k].tokens) + " tokens in " + esc(br[k].sessions) + " sessions</li>"; }).join("") + "</ul></details>";
      out += section("Spend", spBody);
    }
    var prog = inProgress(state);
    out += section("Experiments in progress (" + prog.length + ")", prog.length ? '<ul class="rows">' + prog.slice(0, CAPS.progress).map(function (e) { return expLine(state, e); }).join("") + "</ul>" : '<p class="sub">None.</p>');
    var sig = (state.signals || []).filter(function (s) { return s.state === "open"; });
    out += section("Signals (" + sig.length + " open)", '<table class="list"><thead><tr><th>Id</th><th>Severity</th><th>Detector</th><th>Target</th><th>Title</th><th>Move</th><th></th></tr></thead><tbody>' +
      sig.slice(0, CAPS.signals).map(function (s) {
        return "<tr><td>" + esc(s.id) + "</td><td>" + badge(s.severity, s.severity) + "</td><td>" + esc(s.detector) + (s.kind === "judged" ? " (judged " + esc(s.confidence) + ")" : "") +
          "</td><td>" + link(H(state, s.target), esc(s.target)) + "</td><td>" + esc(s.title) + "</td><td>" + esc(s.suggested_move) + "</td><td>" +
          (ctx.live ? btn("Dismiss", ["signal", "dismiss", s.id], { prompt: "Why dismiss it? (tunes the detector)" }) : "") + "</td></tr>";
      }).join("") + "</tbody></table>" + (sig.length > CAPS.signals ? '<p class="sub">+ ' + (sig.length - CAPS.signals) + " more (lab.py signal list)</p>" : ""));
    var ag = o.agents || [];
    out += section("Agents (" + ag.length + ")", ag.length ? '<table class="list"><thead><tr><th>Agent</th><th>Role</th><th>Host</th><th>Target</th><th>State</th><th>Last active</th><th>Tokens</th><th></th></tr></thead><tbody>' +
      ag.slice(0, CAPS.agents).map(function (a) {
        return "<tr><td>" + esc(a.name) + "</td><td>" + esc(a.role) + "</td><td>" + esc(a.host || "claude") + (a.host_note ? ' <span class="sub">' + esc(a.host_note) + "</span>" : "") +
          "</td><td>" + esc(a.target) + "</td><td>" + badge(a.state, a.state) + (a.silent_stop ? ' <span class="sub">stopped: quiet inside one reply</span>' : "") + "</td><td>" + when(a.last_active || a.started) + "</td><td>" +
          (a.tokens ? tok(a.tokens) + (a.usd != null ? ' <span class="sub">$' + esc((+a.usd).toFixed(2)) + "</span>" : "") : "") + "</td><td>" +
          (ctx.live && (a.state === "running" || a.state === "idle") ? btn("Stop", ["stop", a.name], { confirm: "Stop " + a.name + "?" }) : "") + "</td></tr>";
      }).join("") + "</tbody></table>" : '<p class="sub">No agents recorded. Start the heartbeat with <code>lab.py run</code>, or one agent with <code>lab.py spawn director ' + esc(hid(state)) + "</code>.</p>");
    var jobs = o.jobs || [];
    out += section("Compute", "<p>" + esc(o.gpus_running || 0) + " GPUs running" + (o.gpu_cap ? " (cap " + esc(o.gpu_cap) + ")" : "") + " · " + esc(o.gpu_hours_week || 0) +
      " GPU-hours this week" + (o.gpu_hours_week_budget ? " of " + esc(o.gpu_hours_week_budget) : "") + "</p>" + (jobs.length ? '<table class="list"><thead><tr><th>Job</th><th>Where</th><th>Experiment</th><th>State</th><th>GPUs</th><th>Elapsed</th><th></th></tr></thead><tbody>' +
      jobs.slice(0, CAPS.jobs).map(function (j) {
        var said = j.hold_reason || j.why || (j.state === "REJECTED" ? j.check : ""), going = /^(CHECK|HELD|PENDING|RUNNING)$/.test(j.state);
        return "<tr><td>" + esc(j.id) + "</td><td>" + esc(j.cluster === "local" ? "this computer" : j.cluster) + "</td><td>" + link(H(state, j.exp), esc(j.exp)) + " s" + esc(j.step) + "</td><td>" +
          badge(JOB[j.state] || String(j.state).toLowerCase(), /FAILED|TIMEOUT|MEMORY|NODE/.test(j.state) ? "bad" : j.state === "COMPLETED" ? "supported" : "") + (said ? ' <span class="sub">' + esc(words(said, 24)) + "</span>" : "") +
          "</td><td>" + esc(j.gpus) + "</td><td>" + esc(j.elapsed || "") + "</td><td>" + (ctx.live && going ? btn("Cancel", ["compute", "cancel", j.id], { confirm: "Cancel " + j.id + "?" }) : "") + "</td></tr>"; }).join("") + "</tbody></table>" : ""));
    var bud = o.budgets || {};
    out += section("Budgets", Object.keys(bud).length ? '<ul class="rows">' + Object.keys(bud).map(function (k) {
      return "<li>" + link(H(state, k), esc(k)) + " " + esc(bud[k].spent) + " GPU-hours" + (bud[k].budget ? " of " + esc(bud[k].budget) : "") + "</li>"; }).join("") + "</ul>" : '<p class="sub">No narrative budgets set.</p>');
    var det = o.detectors || {}, dk = Object.keys(det).sort();
    out += section("Detector health", dk.length ? '<table class="list"><thead><tr><th>Detector</th><th>Firings</th><th>Open</th><th>Acted on</th><th>Dismissed</th></tr></thead><tbody>' +
      dk.map(function (k) { var d = det[k]; return "<tr><td>" + esc(k) + "</td><td>" + esc(d.firings) + "</td><td>" + esc(d.open) + "</td><td>" + esc(d.acted) + "</td><td>" + esc(d.dismissed) + "</td></tr>"; }).join("") + "</tbody></table>" : '<p class="sub">No detector has fired yet.</p>');
    var t = state.trust || {};
    out += section("How the lab's calls have held up", "<p>" + esc(t.decisions_answered || 0) + " decisions answered, " + esc(t.decisions_defaulted || 0) + " resolved by default, " +
      esc(t.defaults_reversed || 0) + " defaults later reversed · the decider answered " + esc(t.decisions_decided || 0) + " and judged " + esc(t.judgements || 0) +
      ", and you overruled " + esc((t.decided_overruled || 0) + (t.judgements_overruled || 0)) + " · " + esc(t.drops_revived || 0) + " drops revived · " + esc(t.critic_blocks || 0) + " critic blocks</p>");
    var leases = o.leases || [];
    if (leases.length) out += "<details><summary>Leases (" + leases.length + ")</summary><ul>" + leases.map(function (l) {
      return "<li>" + esc(l.target) + " · " + esc(l.agent) + " · renewed " + when(l.renewed) + (l.expired ? " " + badge("expired", "warn") : "") + "</li>"; }).join("") + "</ul></details>";
    return out;
  }

  // ------------------------------------------------------------ Usage: who used each 5-hour session
  // One row per session, as a bar of the whole allowance: each experiment (colored by its narrative), the rest of the lab,
  // then what the account did outside the lab. Past the 100% line is extra usage.
  function usage(state, ctx) {
    var u = (state.operations || {}).usage, out = header(state, "Usage") + '<div class="title"><h1>Usage</h1><p>How much of each 5-hour Claude session was used, and by what. GPUs requested and running.</p></div>';
    var ss = u ? (u.sessions || []).slice(0, CAPS.sessions) : [];
    var ex = byId(state.experiments), narr = (state.narratives || []).map(function (n) { return n.id; }).sort(), titles = byId(state.narratives);
    function part(key) { // a stored key -> what it is here
      if (key === "outside") return { id: "outside", order: "~~", cls: "u-out", label: "you", name: "You, outside the lab" };
      var h = key.split(":")[0], t = key.split(":")[1];
      if (h !== hid(state)) return { id: "homes", order: "~2", cls: "u-lab", label: "other homes", name: "Other homes in this lab" };
      if (!/^E/.test(t)) return { id: "lab", order: "~1", cls: "u-lab", label: "lab", name: "Director and other lab work" };
      var n = (ex[t] || {}).narrative || "", i = narr.indexOf(n);
      return { id: t, order: (i < 0 ? "~0" : ("0" + i).slice(-2)) + t, cls: i >= 0 && i < 8 ? "u" + (i + 1) : "u-lab", narr: i >= 0 && i < 8 ? n : "", label: t, name: t + (ex[t] ? " · " + ex[t].title : "") };
    }
    function split(o) { // parts in a fixed order, equal ids added up
      var by = {};
      Object.keys(o || {}).forEach(function (k) { var p = part(k); by[p.id] = by[p.id] || Object.assign({ v: 0 }, p); by[p.id].v += o[k]; });
      return Object.keys(by).map(function (k) { return by[k]; }).sort(function (a, b) { return a.order < b.order ? -1 : 1; });
    }
    function sum(o) { return Object.keys(o || {}).reduce(function (a, k) { return a + o[k]; }, 0); }
    function pct(v) { return (v > 0 && v < 1 ? "under 1" : Math.round(v)) + "%"; }
    function span(s) { return when(s.start) + " to " + when(s.resets).split(", ")[1]; }
    var gpu = u && u.gpus ? gpuUse(state, u.gpus, part, ctx) : "";
    if (u && (u.host === "supervised" || u.host === "codex" && !u.now)) return header(state, "Usage") +
      '<div class="title"><h1>Usage</h1><p>Check account usage in your Codex client. This lab runs in a supervised session.</p></div>' + gpu;
    if (!ss.length) return out + '<p class="empty">No Claude usage reported yet. It fills in once the heartbeat has run agents.</p>' + gpu;
    var max = Math.max.apply(null, [100].concat(ss.map(function (s) { return 100 + sum(s.extra); }))), used = {}, now = u.now || {}, w = now.windows || {};
    out += section("Now", "<p>" + (w.five_hour ? "<b>" + pct(w.five_hour.used * 100) + "</b> of this 5-hour session, resets " + when(w.five_hour.resets) : "No report yet for this 5-hour session") +
      (w.seven_day ? " · <b>" + pct(w.seven_day.used * 100) + "</b> of the week, resets " + when(w.seven_day.resets) : "") + (now.extra ? " " + badge("on extra usage", "bad") : "") + (now.seen ? ' <span class="sub">as reported ' + ago(now.seen) + "</span>" : "") + "</p>" +
      '<p class="sub">' + (u.allow_extra ? "The lab keeps going past the limits, on extra usage (<code>run.allow_extra_usage</code>)." :
        "The lab starts no Claude agents from " + esc(u.pause_at) + "% of the 5-hour limit or " + esc(u.weekly_pause_at != null ? u.weekly_pause_at : u.pause_at) +
        "% of the week, and stops the live ones at " + esc(u.stop_at) + "%. They start again by themselves after the reset.") + "</p>" +
      (u.codex && u.codex.sessions_week ? '<p class="sub">Codex agents: ' + tok(u.codex.tokens_day) + " tokens today, " + tok(u.codex.tokens_week) + " this week in " +
        esc(u.codex.sessions_week) + " sessions. Codex reports no share of its plan: check it in your Codex client.</p>" : "")) + gpu;
    var rows = ss.map(function (s) {
      var lab = 0, outside = 0, more_ = sum(s.extra);
      function seg(p, extra) {
        if (!extra) { if (p.id === "outside") outside += p.v; else lab += p.v; }
        used[p.cls] = p; var width = 100 * p.v / max;
        return '<span class="useg ' + p.cls + (extra ? " uextra" : "") + '" tabindex="0" style="width:' + width.toFixed(2) + '%" data-tip="' + attr([pct(p.v) + (extra ? " on extra usage" : " of the session"), p.name, span(s)]) + '">' +
          (width >= (p.label.length > 4 ? 9 : 4.5) ? "<span>" + esc(p.label) + "</span>" : "") + "</span>";
      }
      var bar = split(s.parts).map(function (p) { return seg(p, false); }).join("");
      var gap = Math.max(0, 100 - sum(s.parts));
      if (more_) bar += '<span class="ufree" style="width:' + (100 * gap / max).toFixed(2) + '%"></span>' + split(s.extra).map(function (p) { return seg(p, true); }).join("");
      s._lab = lab; s._out = outside;
      return '<div class="urow" data-cap="sessions"><div class="uwhen">' + span(s) + '</div><div class="ubar"><div class="utrack" style="width:' + (10000 / max).toFixed(2) + '%"></div>' + bar +
        '</div><div class="uval"><b>' + pct(sum(s.parts)) + "</b>" + (more_ ? '<div class="uover">+ ' + pct(more_) + " extra</div>" : "") + "</div></div>";
    }).join("");
    var key = Object.keys(used).filter(function (c) { return /^u\d/.test(c); }).sort().map(function (c) {
      return '<span class="ukey"><i class="' + c + '"></i>' + link(H(state, used[c].narr), esc(used[c].narr)) + " " + esc((titles[used[c].narr] || {}).title || "") + "</span>"; });
    if (used["u-lab"]) key.push('<span class="ukey"><i class="u-lab"></i>Director and other lab work</span>');
    if (used["u-out"]) key.push('<span class="ukey"><i class="u-out"></i>You, outside the lab</span>');
    if (max > 100) key.push('<span class="ukey"><i class="u-lab uextra"></i>Striped, past the line: extra usage</span>');
    out += section("Each 5-hour session", '<div class="ulegend">' + key.join("") + '</div><div class="uchart">' + rows + '<div class="urow uaxis"><div></div><div class="ubar">' +
      [0, 25, 50, 75, 100].map(function (t) { return '<span style="left:' + (100 * t / max).toFixed(2) + '%">' + t + "%</span>"; }).join("") + "</div><div></div></div></div>" +
      '<p class="sub">Claude reports the total. The split is an estimate: each message recorded on this computer, weighted by its list price. Anything you did on claude.ai or another machine is spread over the rest. Sessions when no agent ran aren\'t shown.</p>' +
      '<details><summary>As a table</summary><table class="list"><thead><tr><th>Session</th><th>Used</th><th>Lab</th><th>You</th><th>Extra usage</th><th>Week so far</th><th>By experiment</th></tr></thead><tbody>' + ss.map(function (s) {
        return "<tr><td>" + span(s) + "</td><td>" + pct(sum(s.parts)) + "</td><td>" + pct(s._lab) + "</td><td>" + pct(s._out) + "</td><td>" + (sum(s.extra) ? pct(sum(s.extra)) + " from " + when(s.extra_from).split(", ")[1] : "-") + "</td><td>" + pct(s.week) + "</td><td>" +
          split(s.parts).filter(function (p) { return p.id !== "outside"; }).map(function (p) { return esc(p.label) + " " + pct(p.v); }).join(", ") + "</td></tr>"; }).join("") + "</tbody></table></details>");
    var tot = {}, cost = {};
    ss.forEach(function (s) {
      [s.parts, s.extra].forEach(function (o) { split(o).forEach(function (p) { tot[p.id] = tot[p.id] || Object.assign({}, p, { v: 0 }); tot[p.id].v += p.v; }); });
      split(s.usd).forEach(function (p) { cost[p.id] = (cost[p.id] || 0) + p.v; }); });
    var order = Object.keys(tot).sort(function (a, b) { return tot[b].v - tot[a].v; }), top = order.length ? tot[order[0]].v : 1;
    out += section("Over these " + ss.length + " session" + (ss.length > 1 ? "s" : ""), '<table class="list"><thead><tr><th>What</th><th>Share of one session</th><th></th><th>$ list</th></tr></thead><tbody>' + order.slice(0, 20).map(function (k) {
      var p = tot[k]; return "<tr><td>" + (/^E/.test(k) ? link(H(state, k), "<b>" + esc(k) + "</b>") + ' <span class="sub">' + esc((ex[k] || {}).title || "") + "</span>" : esc(p.name)) + '</td><td class="nw">' + pct(p.v) +
        '</td><td><span class="umini ' + p.cls + '" style="width:' + (120 * p.v / top).toFixed(0) + 'px"></span></td><td>' + (cost[k] || 0).toFixed(2) + "</td></tr>"; }).join("") + "</tbody></table>",
      link(H(state, "ops"), "tokens by day, role and agent"));
    return out;
  }

  // GPUs the account has asked for on each cluster, and the part that is running: the lab's jobs and the researcher's own.
  // Solid is running, faded is waiting. `part` turns a stored key into what it is on this page.
  function gpuUse(state, g, part, ctx) {
    var cs = g.clusters || [], live = ctx && ctx.live;
    var rules = "<p>On clusters, the lab may use " + (g.max_gpus ? "up to <b>" + esc(g.max_gpus) + "</b> GPUs at once" : "<b>no</b> GPUs") + " " +
      (live ? btn("Change", ["compute", "limit"], { prompt: "The most GPUs the lab may use at once, on all clusters together (0: none)", need: true }) : "") +
      " · Jobs on this computer: <b>" + (g.local_on ? "on" : "off") + "</b> " +
      (live ? btn(g.local_on ? "Turn off" : "Turn on", ["compute", "local", g.local_on ? "off" : "on"], g.local_on ? {} : { confirm: "Let the lab run checked jobs on this computer, in a sandbox, one at a time?" }) : "") + "</p>";
    if (!cs.length) return section("GPUs", rules) + section("GPUs", '<p class="sub">No cluster to watch yet. To count GPUs without letting the lab submit there: <code>lab.py config compute.clusters.&lt;name&gt; \'{"host": "&lt;ssh host&gt;", "submit": false}\'</code></p>');
    var max = Math.max.apply(null, [1].concat(cs.map(function (c) { return Math.max(c.requested, c.cap || 0); })));
    function on(j) { return j.state === "RUNNING" || j.state === "COMPLETING"; }
    function n(v) { return v + " GPU" + (v === 1 ? "" : "s"); }
    var bars = cs.map(function (c) {
      var by = {};
      (c.jobs || []).forEach(function (j) { var p = part(j.who), k = (on(j) ? "0" : "1") + p.order; by[k] = by[k] || { p: p, on: on(j), v: 0 }; by[k].v += j.gpus; });
      var bar = Object.keys(by).sort().map(function (k) {
        var b = by[k], w = 100 * b.v / max;
        return '<span class="useg ' + b.p.cls + (b.on ? "" : " uwait") + '" tabindex="0" style="width:' + w.toFixed(2) + '%" data-tip="' + attr([n(b.v) + (b.on ? " running" : " waiting"), b.p.name, c.cluster]) + '">' +
          (w >= 6 ? "<span>" + esc(b.p.label) + " " + b.v + "</span>" : "") + "</span>"; }).join("");
      var note = c.error ? badge("no answer", "warn") + ' <span class="sub">' + (c.seen ? "last seen " + when(c.seen) : esc(c.error)) + "</span>" : c.watched_only ? '<span class="sub">watched only</span>' : "";
      return '<div class="urow"><div class="uwhen">' + esc(c.cluster === "local" ? "this computer" : c.cluster) + (note ? "<br>" + note : "") + '</div><div class="ubar">' + bar + '</div><div class="uval"><b>' + esc(c.running) + "</b> of " + esc(c.requested) + "</div></div>";
    }).join("");
    var jobs = [].concat.apply([], cs.map(function (c) { return (c.jobs || []).map(function (j) { return Object.assign({ cluster: c.cluster }, j); }); }))
      .sort(function (a, b) { return on(b) - on(a) || b.gpus - a.gpus; });
    var seen = cs.map(function (c) { return c.seen; }).filter(Boolean).sort()[0];
    var out = rules + "<p><b>" + esc(g.running) + "</b> running of <b>" + esc(g.requested) + "</b> requested" + (seen ? ' <span class="sub">seen ' + ago(seen) + "</span>" : "") + "</p>" + '<div class="uchart">' + bars + "</div>" +
      '<p class="sub">Solid is running, faded is waiting in the queue. Every job of your account counts, the lab\'s and your own. A running GPU is one Slurm has handed out; how hard it works isn\'t measured.</p>';
    if (jobs.length) out += "<details" + (jobs.length <= 8 ? " open" : "") + "><summary>Jobs (" + jobs.length + ')</summary><table class="list"><thead><tr><th>Job</th><th>Cluster</th><th>For</th><th>State</th><th>GPUs</th><th>Running for</th></tr></thead><tbody>' +
      jobs.slice(0, CAPS.jobs).map(function (j) { var p = part(j.who); return "<tr><td>" + esc(j.name || j.id) + ' <span class="sub">' + esc(j.id) + "</span></td><td>" + esc(j.cluster) + "</td><td>" + (/^E/.test(p.id) ? link(H(state, p.id), esc(p.id)) : esc(p.label)) + "</td><td>" +
        badge(j.state.toLowerCase(), on(j) ? "supported" : "") + (j.reason ? ' <span class="sub">' + esc(j.reason) + "</span>" : "") + "</td><td>" + esc(j.gpus) + "</td><td>" + (on(j) ? esc(j.elapsed) : "") + "</td></tr>"; }).join("") +
      "</tbody></table>" + (jobs.length > CAPS.jobs ? '<p class="sub">+ ' + (jobs.length - CAPS.jobs) + " more</p>" : "") + "</details>";
    var days = (g.days || []).filter(function (d) { return d.peak_requested; });
    if (days.length) out += '<details><summary>By day</summary><table class="list"><thead><tr><th>Day (UTC)</th><th>GPU-hours, lab</th><th>GPU-hours, you</th><th>Most running at once</th><th>Most requested at once</th></tr></thead><tbody>' + days.map(function (d) {
      var you = (d.hours || {}).outside || 0, all = Object.keys(d.hours || {}).reduce(function (a, k) { return a + d.hours[k]; }, 0);
      return "<tr><td>" + esc(d.day) + "</td><td>" + (all - you).toFixed(1) + "</td><td>" + you.toFixed(1) + "</td><td>" + esc(d.peak_running) + "</td><td>" + esc(d.peak_requested) + "</td></tr>"; }).join("") + "</tbody></table></details>";
    return section("GPUs", out);
  }

  // ------------------------------------------------------------ Paper
  function paper(state, nid, text, ctx) {
    ctx = ctx || {};
    var n = byId(state.narratives)[nid];
    var out = header(state, (n ? link(H(state, nid), esc(nid)) : esc(nid)) + " / paper");
    if (!n) return out + '<p class="empty">No narrative ' + esc(nid) + ".</p>";
    var ch = n.paper_check;
    out += '<div class="title"><h1>Paper · ' + esc(n.title) + "</h1><p>" + badge(n.paper) + " · narrative " + badge(n.stage) + "</p></div>";
    if (ch) {
      var probs = (ch.missing_refs || []).length + (ch.numbers || []).length + (ch.lint || []).length;
      out += section("Checks", "<p>" + (probs ? badge(probs + " problems", "bad") : badge("checks pass", "supported")) + " · review " + (ch.review_passed ? badge("passed", "supported") : badge("not passed", "warn")) +
        " · external evidence " + esc(Math.round(100 * ((ch.attribution || {}).external_share || 0))) + "%</p><ul>" +
        [].concat((ch.missing_refs || []).map(function (x) { return "unresolved " + x; }), ch.numbers || [], ch.lint || []).slice(0, 20).map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("") + "</ul>",
        "checked " + when(ch.checked));
    } else {
      out += '<p class="sub">Not checked yet: <code>lab.py paper check ' + esc(nid) + "</code>.</p>";
    }
    if (ctx.live && n.stage === "standing" && n.paper !== "final") out += "<p>" + btn("Approve the paper", ["paper", "approve", nid], { confirm: "Approve " + nid + "'s paper? This completes the narrative.", primary: true }) + "</p>";
    out += text ? '<article class="paper"><pre>' + esc(text) + "</pre></article>" : '<p class="sub">No build yet.</p>';
    return out;
  }

  function archive(state) {
    var by = byId(state.narratives), ex = byId(state.experiments);
    var out = header(state, "Archive") + '<div class="title"><h1>Archive</h1><p>Done and dropped work, one line each.</p></div>';
    out += section("Narratives", '<ul class="rows">' + (state.closed_narratives || []).map(function (i) {
      var n = by[i]; return "<li>" + link(H(state, i), esc(i)) + " " + badge(n.state) + " " + esc(n.title) + ' <span class="sub">' + esc(words(n.one_line || n.thesis, 16)) + "</span></li>"; }).join("") + "</ul>");
    var arc = state.archive || [];
    out += section("Experiments (" + arc.length + ")", '<ul class="rows">' + arc.slice(0, 100).map(function (i) {
      var e = ex[i]; return "<li>" + link(H(state, i), esc(i)) + " " + badge(e.verdict || e.state, e.verdict === "GO" ? "supported" : e.verdict === "NO-GO" ? "refuted" : e.state) + " " + esc(e.title) + ' <span class="sub">' + esc(words(e.latest, 14)) + "</span></li>"; }).join("") + "</ul>");
    return out;
  }

  var api = { lab: lab, home: home, narrative: narrative, experiment: experiment, inbox: inbox, map: map, knowledge: knowledge,
              timeline: timeline, operations: operations, paper: paper, archive: archive, esc: esc, CAPS: CAPS, when: when, needs: needs, runFile: runFile, usage: usage };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.LabViews = api;
})(this);
