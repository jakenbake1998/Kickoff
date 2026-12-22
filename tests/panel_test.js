// The Premiere panel's proxy and import logic, run in Node with the page and Premiere stubbed.
//     node tests/panel_test.js            (needs ffmpeg)
const fs = require("fs"), path = require("path"), os = require("os"), cp = require("child_process"), http = require("http");
const ROOT = path.join(__dirname, ".."), T = fs.mkdtempSync(path.join(os.tmpdir(), "kpanel-"));
const SH = (a) => cp.execFileSync("ffmpeg", ["-v", "error", "-y"].concat(a));
const clip = (p, d, tc) => { fs.mkdirSync(path.dirname(p), { recursive: true });
  SH(["-f", "lavfi", "-i", "testsrc=s=320x180:r=24000/1001:d=" + d, "-f", "lavfi", "-i", "aevalsrc=0:d=" + d, "-c:v", "libx264",
    "-preset", "ultrafast", "-c:a", "pcm_s16le", "-timecode", tc, p]); };
const D1 = T + "/drv/Day1/C0001.MOV", D2 = T + "/drv/Day2/C0001.MOV", P1 = T + "/drv/Proxies/C0001_Proxy.mov";
clip(D1, 2, "01:00:00:00"); clip(D2, 4, "02:00:00:00"); clip(P1, 2, "01:00:00:00");
fs.mkdirSync(T + "/home", { recursive: true });
process.env.HOME = T + "/home";
const els = {}, el = (id) => els[id] || (els[id] = { style: {}, classList: { toggle() {} }, dataset: {}, children: [], contentWindow: { postMessage() {} } });
global.document = { getElementById: el, querySelectorAll: () => [], createElement: () => ({}), head: { appendChild() {} }, addEventListener() {} };
global.localStorage = { proxyScope: "all" };
const PROJ = { [D1]: "", [D2]: "" }, imports = [], trashed = [];
global.window = { addEventListener() {}, cep: {}, __adobe_cep__: { evalScript(c, cb) {
  if (c.startsWith("kickoffNoProxy")) return cb(JSON.stringify(Object.keys(PROJ).filter((k) => !PROJ[k])));
  if (c.startsWith("kickoffAll")) return cb(JSON.stringify(Object.entries(PROJ)));
  if (c.startsWith("kickoffImport")) { imports.push(c); return cb("1"); }
  if (c.startsWith("kickoffSync(")) { const o = {};
    JSON.parse(JSON.parse(c.slice(12, -1))).forEach((x) => { if (x.clip in PROJ) { PROJ[x.clip] = PROJ[x.clip] || x.proxy; o[x.clip] = "on"; } });
    return cb(JSON.stringify(o)); }
  cb("Test.prproj"); } } };
global.setInterval = () => {};
const ef = cp.execFile;
cp.execFile = function (a, b, ...r) { if (/osascript/.test(a)) { trashed.push(b[1]); return; } return ef(a, b, ...r); };
let bad = 0;
const say = (ok, what) => { if (!ok) bad++; console.log(ok ? "ok  " : "FAIL", what); };
const h = fs.readFileSync(ROOT + "/mac-app/premiere-panel/index.html", "utf8");
const probeBin = cp.execSync("command -v ffprobe").toString().trim();
let src = h.slice(h.lastIndexOf("<script>", h.indexOf("async function tick")) + 8, h.lastIndexOf("</script>"))
  .replace(/var FFPROBE[^\n]*/, "var FFPROBE = " + JSON.stringify(probeBin) + ";");
src += "\n;run({ D1, D2, P1, get missing() { return missing; }, DIR, SUPPORT, tick, plan, ownProxy, findOnDrive, importXml, startPending, checkFile, adopt, chips: () => $('chips').innerHTML.replace(/<[^>]*>/g, ' ').trim() });";
const idle = (ms) => new Promise((r) => setTimeout(r, ms));
async function run(k) {
  await idle(300); fs.mkdirSync(k.DIR, { recursive: true });
  const made = path.join(k.DIR, "Test (made).json"), put = (jobs) => fs.writeFileSync(made, JSON.stringify({ project: "Test", jobs })), job = () => JSON.parse(fs.readFileSync(made)).jobs[0];
  await k.findOnDrive(); await idle(1500);
  say(PROJ[D1] === P1 && !PROJ[D2], "same clip name on two cards: only the right one gets the proxy");
  say(k.missing.length === 1 && !k.missing[0].bad, "the other card's proxy isn't offered for the Trash");
  const pl = await k.plan(k.missing.slice(), {}, "mac"), j = pl.jobs[0];
  j.replaces = P1;                                    // a job queued by an older panel
  put([Object.assign({}, j, { pid: process.pid })]); await k.tick();
  say(!job().problem && k.missing.length === 0 && /1 waiting/.test(k.chips()), "queued: shows waiting, not refused (" + k.chips() + ")");
  const pf = path.join(path.dirname(j.proxy), "." + path.basename(j.proxy) + ".progress");
  fs.mkdirSync(path.dirname(pf), { recursive: true }); fs.writeFileSync(pf, JSON.stringify({ done: 0.25, elapsed: 65 })); await k.tick();
  say(/1 rendering/.test(k.chips()) && el("pt0").textContent === "25% \u00b7 1:05 elapsed \u00b7 3:15 left", "being made: " + el("pt0").textContent);
  fs.unlinkSync(pf);
  const dead = cp.spawnSync("true").pid;
  put([Object.assign({}, j, { pid: dead })]); await k.tick();
  say(/stopped/.test(job().problem) && k.missing.length === 1 && !k.missing[0].bad, "its maker died: can be created again (" + job().problem + ")");
  put([Object.assign({}, j, { queued: Date.now() - os.uptime() * 1000 - 9e4, pid: process.pid })]); await k.tick();
  say(/restarted/.test(job().problem), "the Mac restarted: " + job().problem);
  let state = "running", code = 200;
  const srv = http.createServer((q, r) => { r.writeHead(code, { "Content-Type": "application/json" }); r.end(JSON.stringify({ state })); });
  await new Promise((r) => srv.listen(0, r));
  const rz = Object.assign({}, j, { where: "rzw", rid: "x", rbase: "http://127.0.0.1:" + srv.address().port });
  put([rz]); await k.tick(); say(!job().problem, "Razer still working: left alone");
  code = 404; await k.tick(); say(/Razer restarted/.test(job().problem), "Razer forgot the job: " + job().problem);
  code = 200; state = "failed"; put([rz]); await k.tick(); say(/Razer stopped/.test(job().problem), "Razer job failed: " + job().problem);
  srv.close(); srv.closeAllConnections && srv.closeAllConnections();
  put([rz]); await k.tick(); say(!job().problem, "Razer not answering: left alone");
  fs.mkdirSync(path.dirname(j.proxy), { recursive: true }); fs.copyFileSync(D2, j.proxy);
  put([Object.assign({}, j, { pid: dead })]); await k.tick();
  say(PROJ[D2] === j.proxy, "finished: attached"); say(!trashed.length, "the attached proxy of the other clip isn't trashed");
  // a clip's own bad proxy still goes
  const own = path.dirname(D2) + "/Proxies/C0001_Proxy_9.mov"; fs.writeFileSync(own, "x");
  put([Object.assign({}, j, { replaces: own })]); await k.tick();
  say(trashed.length === 1 && trashed[0].includes(own), "a clip's own bad proxy goes to the Trash");
  fs.copyFileSync(D2, T + "/drv/Day2/C0001_B.MOV");
  say(!k.ownProxy(T + "/drv/Day2/Proxies/C0001_B_Proxy.mov", D2) && k.ownProxy(own, D2), "C0001_B's proxy isn't C0001's");
  const two = await k.plan([{ clip: T + "/drv/Day1/A.MOV" }, { clip: T + "/drv/Day1/A.MP4" }], {}, "mac");
  say(two.jobs[0].proxy !== two.jobs[1].proxy, "A.MOV and A.MP4 get their own proxies");
  // the same footage synced again: a good proxy isn't made twice
  fs.writeFileSync(path.join(k.SUPPORT, "settings.json"), JSON.stringify({ proxies_pick: { project: "Test", where: "mac", at: 100 } }));
  const d = { project: "Test", made_ts: 100, pending: true, jobs: [{ clip: D2, tc: "02:00:00:00", fps: 23.976, dur: 4 }] };
  await k.startPending(d);
  say(d.jobs.length === 1 && d.jobs[0].verified && !d.jobs[0].where, "synced again: the good proxy is kept");
  const x = T + "/x.xml"; fs.writeFileSync(x, "1"); await k.importXml(x); await k.importXml(x);
  say(imports.length === 1, "the same XML imports once");
  fs.writeFileSync(x, "a new run"); await k.importXml(x); say(imports.length === 2, "a rerun's XML imports again");
  console.log(bad + " failures"); process.exit(bad ? 1 : 0);
}
new Function("require", "process", "run", "D1", "D2", "P1", src)(require, process, run, D1, D2, P1);
