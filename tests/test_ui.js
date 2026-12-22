// Page test: render every view from a compiled state, fail on errors, on lists over their caps, and on brief items
// over their word budget. Usage: node tests/test_ui.js <compiled.json> [<exp detail dir>]
"use strict";
const fs = require("fs"), path = require("path");
const V = require(path.join(__dirname, "..", "skills", "lab", "kit", "ui", "views.js"));
const st = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const detDir = process.argv[3];
const ctx = { live: true };
const problems = [];
function count(html, cap) { return (html.match(new RegExp('data-cap="' + cap + '"', "g")) || []).length; }
function check(name, html) {
  ["undefined", "NaN", "[object Object]"].forEach(function (bad) { if (html.indexOf(bad) >= 0) problems.push(name + ": contains " + bad); });
}
const views = {};
views.home = V.home(st, ctx);
const nids = st.narratives.map(n => n.id);
nids.slice(0, 5).forEach(id => { views["narrative " + id] = V.narrative(st, id, ctx); views["paper " + id] = V.paper(st, id, "", ctx); views["map " + id] = V.map(st, id); });
views.inbox = V.inbox(st, ctx);
views.knowledge = V.knowledge(st);
views.timeline = V.timeline(st);
views.ops = V.operations(st, ctx);
views.usage = V.usage(st, ctx);
views.archive = V.archive(st);
if (detDir && fs.existsSync(detDir)) {
  fs.readdirSync(detDir).slice(0, 25).forEach(f => { views["exp " + f] = V.experiment(st, JSON.parse(fs.readFileSync(path.join(detDir, f))), ctx); });
}
Object.keys(views).forEach(k => check(k, views[k]));
const caps = { board: [views.home, V.CAPS.board], running: [views.home, V.CAPS.running], decisions: [views.home, V.CAPS.decisions], inbox: [views.inbox, V.CAPS.inbox], mail: [views.inbox, V.CAPS.mail] };
Object.keys(caps).forEach(k => { const n = count(caps[k][0], k); if (n > caps[k][1]) problems.push(k + ": " + n + " rows, cap " + caps[k][1]); });
const kn = count(views.knowledge, "knowledge"); if (kn > 4 * V.CAPS.knowledge) problems.push("knowledge: " + kn + " rows");
const briefItems = (st.brief || { items: [] }).items;
if (briefItems.length > 5) problems.push("brief: " + briefItems.length + " items");
briefItems.forEach(b => { const w = b.text.split(/\s+/).length; if (w > 26) problems.push("brief item over 25 words: " + b.text); });
const homeKB = Math.round(views.home.length / 1024);
if (homeKB > 60) problems.push("home view is " + homeKB + " KB");
// the inbox shows everything that waits on the researcher, and the tab says how many
const waiting = (st.decisions || []).length + (st.mail || []).filter(m => m.state === "open").length + st.experiments.filter(e => e.run_ask).length;
if (V.needs(st) !== waiting) problems.push("needs: " + V.needs(st) + ", expected " + waiting);
(st.decisions || []).slice(0, V.CAPS.decisions).forEach(d => { if (views.inbox.indexOf("<b>" + d.id + "</b>") < 0) problems.push("the inbox leaves out " + d.id); });
if (waiting && views.home.indexOf('class="count"') < 0) problems.push("no count on the inbox tab");
if (problems.length) { console.error(problems.join("\n")); process.exit(1); }
console.log("page test ok: " + Object.keys(views).length + " views; home " + homeKB + " KB; " + st.experiments.length + " experiments in the state");
