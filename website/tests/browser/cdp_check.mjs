// Browser check of a built site over the Chrome DevTools Protocol. No network, no server: pages load from file://.
// Usage: node cdp_check.mjs <chrome.exe> <site_dir> <out_dir>
// Produces: screenshots/<page>_<width>.png, browser-report.json (overflow, console errors, keyboard path,
// ?lang= redirect, legacy anchors). Node 22+ (built-in WebSocket). Exit 1 if any check fails.
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, mkdtempSync, rmSync } from "node:fs";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";
import { pathToFileURL } from "node:url";

const [chrome, siteDir, outDir] = process.argv.slice(2);
if (!chrome || !siteDir || !outDir) { console.error("usage: node cdp_check.mjs <chrome> <site> <out>"); process.exit(2); }
const WIDTHS = [320, 375, 768, 1024, 1440, 1920];
const PAGES = ["index", "index_sv", "research", "research_sv", "publications", "data-tools", "methodology", "about",
  "forecasts", "forecasts_sv", "programmes/fieldshift"];
const ANCHORS = ["welcome", "start", "waterfall", "brief", "systems", "demshift", "stories", "voteshift", "scorecard",
  "research", "domains", "lab", "library", "for-you", "open-science", "publications", "reading", "glossary", "book",
  "institute", "about", "replicate", "lab-exp2"];
const url = (p) => pathToFileURL(resolve(siteDir, p)).href;
mkdirSync(join(outDir, "screenshots"), { recursive: true });

const profile = mkdtempSync(join(tmpdir(), "fsri-cdp-"));
const args = ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`,
  "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-background-networking",
  "--disable-component-update", "--disable-sync", "--hide-scrollbars", "--force-color-profile=srgb",
  "--host-resolver-rules=MAP * ~NOTFOUND"];
// Linux CI runners (Ubuntu 24.04 AppArmor) refuse Chrome's user-namespace sandbox, and /dev/shm is small in
// containers. The pages are local static files and all network access is blocked, so the sandbox adds nothing.
if (process.platform === "linux") args.push("--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu");
const startMs = Number(process.env.FSRI_CHROME_START_TIMEOUT_MS || 60000);
const proc = spawn(chrome, [...args, "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const wsUrl = await new Promise((ok, bad) => {
  let buf = "", ready = false;
  const tail = () => buf.slice(-1500);
  const t = setTimeout(() => { proc.kill(); bad(new Error(`chrome did not start within ${startMs} ms (${chrome}); stderr: ${tail()}`)); }, startMs);
  proc.on("error", (e) => { clearTimeout(t); bad(new Error(`chrome could not be launched (${chrome}): ${e.message}`)); });
  proc.on("exit", (code, sig) => { if (!ready) { clearTimeout(t); bad(new Error(`chrome exited before DevTools was ready (code ${code}, signal ${sig}); stderr: ${tail()}`)); } });
  proc.stderr.on("data", (d) => {
    if (ready) return;
    buf += d; const m = buf.match(/DevTools listening on (ws:\/\/\S+)/);
    if (m) { ready = true; clearTimeout(t); ok(m[1]); }
  });
}).catch((e) => { console.error(String(e.message || e)); process.exit(3); });
const port = new URL(wsUrl).port;
const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((ok) => ws.addEventListener("open", ok, { once: true }));
let seq = 0; const pending = new Map(); const listeners = [];
ws.addEventListener("message", (ev) => {
  const msg = JSON.parse(ev.data);
  if (msg.id && pending.has(msg.id)) { const { ok, bad } = pending.get(msg.id); pending.delete(msg.id); msg.error ? bad(new Error(JSON.stringify(msg.error))) : ok(msg.result); }
  else listeners.forEach((l) => l(msg));
});
const send = (method, params = {}) => new Promise((ok, bad) => { const id = ++seq; pending.set(id, { ok, bad }); ws.send(JSON.stringify({ id, method, params })); });
const evalJS = async (expr) => (await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true })).result.value;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const errors = [];
listeners.push((m) => {
  if (m.method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(m.params.type)) errors.push({ page: current, text: m.params.args.map((a) => a.value ?? a.description).join(" ") });
  if (m.method === "Log.entryAdded" && ["error", "warning"].includes(m.params.entry.level)) errors.push({ page: current, text: m.params.entry.text, url: m.params.entry.url });
  if (m.method === "Runtime.exceptionThrown") errors.push({ page: current, text: m.params.exceptionDetails.text });
});
let current = "";
await send("Page.enable"); await send("Runtime.enable"); await send("Log.enable");
async function load(href, width = 1440) {
  await send("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: width < 768 });
  const done = new Promise((ok) => { const l = (m) => { if (m.method === "Page.loadEventFired") { listeners.splice(listeners.indexOf(l), 1); ok(); } }; listeners.push(l); });
  await send("Page.navigate", { url: href }); await Promise.race([done, sleep(8000)]); await sleep(150);
}
const report = { widths: WIDTHS, pages: {}, keyboard: {}, lang_redirect: {}, anchors: {}, errors, failures: [] };
const fail = (m) => report.failures.push(m);

for (const p of PAGES) {
  report.pages[p] = {};
  for (const w of WIDTHS) {
    current = `${p}@${w}`;
    await load(url(`${p}.html`), w);
    const m = await evalJS(`({sw: document.documentElement.scrollWidth, iw: window.innerWidth, h: document.documentElement.scrollHeight,
      h1: document.querySelectorAll('h1').length, lang: document.documentElement.lang,
      wide: [...document.querySelectorAll('body *')].filter(e => { const r = e.getBoundingClientRect(); return r.right > window.innerWidth + 1 && getComputedStyle(e).position !== 'fixed' && !e.closest('.table-wrap'); }).slice(0,5).map(e => e.tagName + '.' + e.className)})`);
    const height = Math.min(m.h, 12000);
    await send("Emulation.setDeviceMetricsOverride", { width: w, height, deviceScaleFactor: 1, mobile: w < 768 });
    await sleep(100);
    const shot = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
    const file = `${p.replace("/", "__")}_${w}.png`;
    writeFileSync(join(outDir, "screenshots", file), Buffer.from(shot.data, "base64"));
    report.pages[p][w] = { ...m, screenshot: `screenshots/${file}`, truncated: m.h > 12000 };
    if (m.sw > m.iw) fail(`${p}@${w}: horizontal overflow ${m.sw} > ${m.iw} (${m.wide.join(", ")})`);
    if (m.h1 !== 1) fail(`${p}@${w}: ${m.h1} h1 elements`);
  }
}

// Keyboard path on the start page (desktop) and the mobile menu.
current = "keyboard";
await load(url("index.html"), 1440);
const path = [];
for (let i = 0; i < 14; i++) {
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
  path.push(await evalJS(`(() => { const e = document.activeElement; const s = getComputedStyle(e);
    return { tag: e.tagName, text: (e.innerText || e.getAttribute('aria-label') || '').trim().slice(0, 60), visible: e.getBoundingClientRect().width > 0,
      outline: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0 }; })()`));
}
report.keyboard.desktop_path = path;
if (!/skip|hoppa/i.test(path[0].text)) fail(`first Tab stop is not the skip link: ${path[0].text}`);
if (path.some((p) => p.visible && !p.outline)) fail("a focused element has no visible outline");
await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
await load(url("index.html"), 1440);
await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
await sleep(100);
// The target is the <main> element (id "main" on generated pages, "top" on the kept start page, FSRI-B20).
report.keyboard.skip_link_target = await evalJS("document.activeElement.tagName === 'MAIN' ? 'main' : (document.activeElement.id || document.activeElement.tagName)");
if (report.keyboard.skip_link_target !== "main") fail(`skip link moves focus to ${report.keyboard.skip_link_target}, not main`);

// The mobile menu is an engine component. The kept live start page (FSRI-B20) has a scrolling section bar
// instead, so the menu is checked on a generated page.
await load(url("research.html"), 375);
const menu = {};
menu.toggle_visible = await evalJS("getComputedStyle(document.querySelector('.nav-toggle')).display !== 'none'");
menu.nav_hidden_before = await evalJS("getComputedStyle(document.getElementById('site-nav')).display === 'none'");
await evalJS("document.querySelector('.nav-toggle').focus()");
await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
await sleep(100);
menu.expanded_after_enter = await evalJS("document.querySelector('.nav-toggle').getAttribute('aria-expanded')");
menu.nav_visible_after_enter = await evalJS("getComputedStyle(document.getElementById('site-nav')).display !== 'none'");
await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
await sleep(100);
menu.expanded_after_escape = await evalJS("document.querySelector('.nav-toggle').getAttribute('aria-expanded')");
menu.focus_after_escape = await evalJS("document.activeElement.className");
report.keyboard.mobile_menu = menu;
if (!(menu.toggle_visible && menu.nav_hidden_before && menu.expanded_after_enter === "true" && menu.nav_visible_after_enter
  && menu.expanded_after_escape === "false")) fail(`mobile menu keyboard behaviour: ${JSON.stringify(menu)}`);

// Historical ?lang= links keep working, including the anchor.
for (const [from, want, expect] of [["index.html", "sv", "index_sv.html"], ["index_sv.html", "en", "index.html"],
  ["index.html", "en", "index.html"], ["research.html", "sv", "research_sv.html"]]) {
  current = `lang ${from}?lang=${want}`;
  await load(url(from) + `?lang=${want}#voteshift`);
  await sleep(300);
  const loc = await evalJS("location.pathname.split('/').pop() + location.hash");
  report.lang_redirect[`${from}?lang=${want}#voteshift`] = loc;
  if (loc !== `${expect}#voteshift`) fail(`?lang=${want} on ${from} ended at ${loc}`);
}
for (const p of ["index.html", "index_sv.html"]) {
  await load(url(p));
  const missing = await evalJS(`${JSON.stringify(ANCHORS)}.filter(a => !document.getElementById(a))`);
  report.anchors[p] = { checked: ANCHORS.length, missing };
  if (missing.length) fail(`${p}: legacy anchors missing ${missing}`);
}
if (errors.length) fail(`${errors.length} console errors or warnings`);
writeFileSync(join(outDir, "browser-report.json"), JSON.stringify(report, null, 1) + "\n");
ws.close(); proc.kill();
await sleep(300); try { rmSync(profile, { recursive: true, force: true }); } catch {}
console.log(JSON.stringify({ failures: report.failures, errors: errors.length }, null, 1));
process.exit(report.failures.length ? 1 : 0);
