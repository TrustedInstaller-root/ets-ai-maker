// 讯飞E听说「听说模拟」练习模式自动答题脚本（VB-Audio 虚拟声卡内录）
// 用法：
//   node listening_bot.mjs               自动打开当前待完成的听说模拟并接管
//   node listening_bot.mjs --attach      接管当前已经打开的练习页面（不重新导航）
//   node listening_bot.mjs --timeout=40  最长运行分钟数（默认 40）
// 特性：
//   - 自动把默认播放/录音切到 VB-Audio Virtual Cable，让 TTS 直接进入录音通道（外放无声）；
//   - 自动识别当前套题 set_id 与 %APPDATA%\ETS\<set_id>\content_*.json，兼容多种题型结构；
//   - 自动为新套题生成标准答案 TTS WAV（music\<set_id>\*.wav），缺失文件自动二次补生成；
//   - 自动跳过放音/等待并在录音时播放对应答案音频，结束后自动恢复 Realtek 扬声器/麦克风；
//   - 进度事件：stdout 输出 @@ PROGRESS {...} / @@ DONE {...}（供启动器解析）。
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawn, spawnSync } from "node:child_process";
import { buildEntriesFromDir, pickWav, wavReady } from "./listening_core.mjs";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, "..");
const TOOLS = path.join(ROOT, "tools");
const MUSIC = path.join(ROOT, "music");
const LOGDIR = path.join(ROOT, "log");
fs.mkdirSync(MUSIC, { recursive: true });
fs.mkdirSync(LOGDIR, { recursive: true });
const SF = "C:\\Program Files (x86)\\ETS\\soundfiles";
const PLAYER = path.join(TOOLS, "ttsplay.exe");

function argValue(name, fallback) {
  const hit = process.argv.find((a) => a.startsWith("--" + name + "="));
  return hit ? hit.slice(name.length + 3) : fallback;
}
const ATTACH = process.argv.includes("--attach");
const MAX_MIN = Math.max(3, parseInt(argValue("timeout", "40"), 10) || 40);
const DEBUG_PORT = parseInt(argValue("port", "10086"), 10) || 10086;
const LOG = path.join(LOGDIR, "listening_bot.log");
try { fs.appendFileSync(LOG, "\r\n==== start " + new Date().toISOString() + " ====\r\n"); } catch (e) {}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function log(...a) {
  const s = new Date().toISOString().slice(11, 23) + " " + a.join(" ");
  console.log(s);
  try { fs.appendFileSync(LOG, s + "\r\n"); } catch (e) {}
}
const emit = (tag, obj) => console.log("@@ " + tag + " " + JSON.stringify(obj));

// ---------- 音频设备 ----------
function runPs(script, timeout = 15000) {
  return spawnSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path.join(TOOLS, script)], { windowsHide: true, encoding: "utf8", timeout });
}
function audioCable() {
  try {
    const r = runPs("audio_to_cable.ps1");
    log("AUDIO -> virtual cable:", (r.stdout || "").trim() || (r.stderr || "").trim().slice(0, 150));
  } catch (e) { log("AUDIO cable err", e.message); }
}
let restored = false;
function audioRestore() {
  if (restored) return;
  restored = true;
  try {
    const r = runPs("audio_to_realtek.ps1");
    log("AUDIO restored:", (r.stdout || "").trim() || (r.stderr || "").trim().slice(0, 150));
  } catch (e) {}
}
process.on("SIGINT", () => { log("SIGINT"); audioRestore(); process.exit(0); });
process.on("SIGTERM", () => { audioRestore(); process.exit(0); });
process.on("exit", () => { audioRestore(); });

function focusETS() {
  const ps = `Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public class BFG { [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h); [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c); [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h); }'; $p=Get-Process ETSShell | Where-Object {$_.MainWindowHandle -ne 0} | Select-Object -First 1; if($p){ [BFG]::ShowWindow($p.MainWindowHandle,9) | Out-Null; [BFG]::BringWindowToTop($p.MainWindowHandle) | Out-Null; [BFG]::SetForegroundWindow($p.MainWindowHandle) | Out-Null }`;
  try { spawnSync("powershell", ["-NoProfile", "-Command", ps], { windowsHide: true, timeout: 8000 }); } catch (e) {}
}

// ---------- 读取当前套题内容并生成 TTS ----------
async function prepareTts(setId) {
  const base = process.env.APPDATA + "\\ETS\\" + setId;
  const t0 = Date.now();
  while (Date.now() - t0 < 25000) {
    if (fs.existsSync(base) && fs.readdirSync(base).some((d) => /^content_/.test(d))) break;
    await sleep(300);
  }
  const { manifest, entries } = buildEntriesFromDir(base);
  const ttsDir = path.join(MUSIC, setId);
  fs.mkdirSync(ttsDir, { recursive: true });
  const missing = [];
  for (const e of entries) {
    const target = path.join(ttsDir, e.file);
    const legacy = path.join(ROOT, "assets", "tts_seed", setId, e.file);
    let ok = wavReady(target);
    if (!ok && wavReady(legacy)) { try { fs.copyFileSync(legacy, target); ok = true; } catch (err) {} }
    if (!ok) missing.push(e);
  }
  log(`SET ${setId}: content_*=${Object.keys(manifest).length} entities, answers=${entries.length}, missingWav=${missing.length}`);
  emit("PROGRESS", { mode: "mock", phase: "tts", setId, done: entries.length - missing.length, total: entries.length });

  const runPlan = (list, extraArgs = [], tag = "AUTO TTS") => {
    if (!list.length) return;
    log(`${tag}: generating`, list.length, "wav files ->", ttsDir);
    const planFile = path.join(LOGDIR, "tts_plan_" + setId + (extraArgs.length ? "_retry" : "") + ".json");
    try { fs.writeFileSync(planFile, JSON.stringify(list, null, 2)); } catch (e) {}
    const args = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path.join(TOOLS, "auto_tts.ps1"), planFile, ttsDir].concat(extraArgs);
    const r = spawnSync("powershell", args, { windowsHide: true, encoding: "utf8", timeout: 300000 });
    log(`${tag} done, status`, r.status, "out:", (r.stdout || "").trim().split(/\r?\n/).slice(-3).join(" | "), (r.stderr || "").trim().slice(0, 200));
  };

  runPlan(missing);
  let still = missing.filter((e) => !wavReady(path.join(ttsDir, e.file)));
  if (still.length) {
    // 二次补生成：放慢语速重试，提升个别特殊文本的合成成功率
    runPlan(still, ["-Rate", "1"], "AUTO TTS RETRY");
    still = still.filter((e) => !wavReady(path.join(ttsDir, e.file)));
  }
  emit("PROGRESS", { mode: "mock", phase: "tts", setId, done: entries.length - still.length, total: entries.length });
  if (still.length) log("WARN TTS missing after generation:", still.map((e) => e.file).join(","));
  else if (entries.length) log("AUTO TTS: all answer wav files ready");
  return { manifest, ttsDir, base, missingCount: still.length };
}

// ---------- CDP ----------
async function connectCdp() {
  const deadline = Date.now() + 15000;
  let lastErr = null;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${DEBUG_PORT}/json`, { signal: AbortSignal.timeout(1500) });
      const list = await res.json();
      const pages = list.filter((x) => x.type === "page" && x.webSocketDebuggerUrl);
      const page = pages.find((x) => /ets|exam|homework/i.test(x.url || "")) || pages[0];
      if (!page) throw new Error("no CEF page; is E听说 running?");
      const ws = new WebSocket(page.webSocketDebuggerUrl);
      let idm = 1;
      const pending = new Map();
      const listeners = [];
      ws.addEventListener("message", (ev) => {
        let m;
        try { m = JSON.parse(ev.data); } catch (e) { return; }
        if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); return; }
        for (const fn of listeners) { try { fn(m); } catch (e) {} }
      });
      await new Promise((res2, rej) => {
        const t = setTimeout(() => rej(new Error("CDP WebSocket 连接超时")), 5000);
        ws.onopen = () => { clearTimeout(t); res2(); };
        ws.onerror = () => { clearTimeout(t); rej(new Error("CDP WebSocket 连接失败")); };
      });
      const send = (method, params = {}) => new Promise((r) => { const i = idm++; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
      const ev = async (expression) => {
        const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
        if (r.result && r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0, 200));
        return r.result && r.result.result ? r.result.result.value : undefined;
      };
      return { ws, send, ev, listeners };
    } catch (e) {
      lastErr = e;
      await sleep(400);
    }
  }
  throw new Error("无法连接 E听说调试端口 " + DEBUG_PORT + "：" + (lastErr && lastErr.message));
}

async function main() {
  const { ws, send, ev, listeners } = await connectCdp();
  await send("Network.enable");
  await send("Runtime.enable");

  // ---------- 运行状态 ----------
  let manifest = {};
  let ttsDir = MUSIC;
  let known = new Set();
  try { known = new Set(fs.readdirSync(SF).filter((f) => f.startsWith("public_") && f.endsWith(".mp3"))); } catch (e) {}
  const stepSeen = new Set();
  const recordCounts = {};
  let pendingWav = null;
  let waitingFile = null;
  let activeOrder = null;
  let pausedNow = false;
  let lastResume = 0;
  let finished = false;
  let steps = 0;
  let records = 0;
  let plays = 0;

  function playWav(wav, why) {
    if (!wav || !wavReady(wav)) { log("WAV MISSING", wav); return; }
    try {
      const ch = spawn(PLAYER, [wav, "70000"], { detached: true, stdio: "ignore", windowsHide: true });
      ch.unref();
      plays++;
      log("PLAY", path.basename(wav), "pid", ch.pid, why || "");
      emit("PROGRESS", { mode: "mock", phase: "exam", steps, records, plays, current: path.basename(wav) });
    } catch (e) { log("PLAY ERR", e.message); }
  }
  function consumePending(why) {
    if (!pendingWav) return false;
    const wav = pendingWav;
    pendingWav = null;
    waitingFile = null;
    playWav(wav, why);
    return true;
  }
  async function skipStep(order) {
    for (let tries = 0; tries < 40; tries++) {
      await sleep(130);
      if (activeOrder !== order) return;
      if (pausedNow) continue;
      let ok = false;
      try { ok = await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='下一步'); if(!b) return false; if(b.disabled||/is-disabled/.test(b.className)) return false; b.click(); return true;})()`); } catch (e) {}
      if (ok) { log("SKIP next ok for", order); return; }
    }
  }
  function onStep(st) {
    if (stepSeen.has(st.order)) return;
    stepSeen.add(st.order);
    activeOrder = st.order;
    steps++;
    log("STEP", st.entity_id, st.filetype, "fn=" + (st.filename || ""), "playtime=" + (st.playtime || ""), "order=" + st.order);
    if (st.filetype === "action.record") {
      const e = st.entity_id;
      const cnt = (recordCounts[e] || 0) + 1;
      recordCounts[e] = cnt;
      records++;
      const file = pickWav(manifest, e, cnt);
      pendingWav = path.join(ttsDir, file);
      log("TARGET WAV", file, "for entity", e, "count", cnt, wavReady(pendingWav) ? "exists" : "MISSING");
      emit("PROGRESS", { mode: "mock", phase: "exam", steps, records, plays });
      if (waitingFile) { log("RECFILE was earlier than STEP, play now"); consumePending("after-step"); }
    } else if (st.filetype === "wait" || st.filetype === "file.audio") {
      emit("PROGRESS", { mode: "mock", phase: "exam", steps, records, plays });
      skipStep(st.order);
    }
  }
  listeners.push((m) => {
    if (m.method === "Network.webSocketFrameSent" || m.method === "Network.webSocketFrameReceived") {
      const s = String((m.params.response && m.params.response.payloadData) || "");
      if (s.includes("[FLOW_PRAC]") && s.includes("exam_step")) {
        const i = s.indexOf("{");
        if (i >= 0) {
          try {
            const st = JSON.parse(s.slice(i));
            if (st && st.log_name === "exam_step") onStep(st);
          } catch (e) {}
        }
      }
    }
  });

  const recTimer = setInterval(() => {
    let files = [];
    try { files = fs.readdirSync(SF).filter((f) => f.startsWith("public_") && f.endsWith(".mp3")); } catch (e) { return; }
    for (const f of files) {
      if (known.has(f)) continue;
      known.add(f);
      log("RECFILE", f);
      if (pendingWav) consumePending("after-file");
      else {
        waitingFile = f;
        setTimeout(() => { if (waitingFile === f) { log("RECFILE no pending wav after 500ms"); waitingFile = null; } }, 500);
      }
    }
  }, 15);

  async function getDom() {
    try {
      return JSON.parse(await ev(`(()=>{const f=document.querySelector('iframe.examIframe'); const d=f&&f.contentDocument; return JSON.stringify({hash:location.hash.slice(0,80), tips:(document.querySelector('.exam-action-tips')||{}).innerText||'', btn:(document.querySelector('.exam-action-bar button')||{}).className||'', hasFrame:!!f, iftxt:(d?d.body.innerText.replace(/\\s+/g,' ').slice(-80):''), tail:document.body.innerText.replace(/\\s+/g,' ').slice(-100)});})()`));
    } catch (e) { return null; }
  }
  async function ensureDashboard() {
    let st = await getDom();
    if (!st) return null;
    if (!/mockExamDetail/.test(st.hash)) {
      await ev(`(async()=>{ location.hash='#/main/homework'; await new Promise(r=>setTimeout(r,1500)); return true; })()`);
      await ev(`(async()=>{ const items=[...document.querySelectorAll('.homework-item')]; const it=items.find(x=>x.innerText.includes('听说模拟'))||items[0]; const b=it?it.querySelector('.overtime.do'):null; if(b){ b.click(); await new Promise(r=>setTimeout(r,2000)); } return true; })()`);
      await ev(`(async()=>{ const s=[...document.querySelectorAll('*')].find(e=>e.children.length===0 && ['开始练习','继续练习'].includes(e.textContent.trim())); if(s){ s.click(); await new Promise(r=>setTimeout(r,2500)); } return true; })()`);
      st = await getDom();
    }
    return st;
  }

  try {
    // ---------- run ----------
    audioCable();
    focusETS();
    await sleep(500);
    if (!ATTACH) {
      log("NOT ATTACH: opening practice dashboard...");
      const st = await ensureDashboard();
      if (!st) throw new Error("cannot read DOM");
      log("DASHBOARD:", st.hash.slice(0, 45), st.hasFrame ? "(already active)" : "(not started)");
    }
    let setId = "";
    try { setId = await ev(`(()=>{try{return new URLSearchParams(location.hash.split('?')[1]||'').get('set_id')||''}catch(e){return ''}})()`); } catch (e) {}
    if (!setId) { log("cannot determine set_id from route:", await ev("location.hash")); throw new Error("无法从路由识别套题编号 set_id"); }
    const prep = await prepareTts(setId);
    manifest = prep.manifest;
    ttsDir = prep.ttsDir;
    if (!ATTACH) {
      const st = await getDom();
      if (st && !st.hasFrame && /mockExamDetail/.test(st.hash)) {
        const clicked = await ev(`(()=>{const b=document.querySelector('button.btn.btn-play'); if(b){b.click(); return true;} return false;})()`);
        log("CLICKED practice start:", clicked);
        await sleep(1200);
      }
    }
    log("BOT READY set_id=" + setId + " answers=" + JSON.stringify(Object.fromEntries(Object.entries(manifest).map(([k, v]) => [k, v.length]))));
    emit("PROGRESS", { mode: "mock", phase: "exam", setId, steps: 0, records: 0, plays: 0 });

    const t0 = Date.now();
    while (Date.now() - t0 < MAX_MIN * 60 * 1000) {
      await sleep(180);
      const dom = await getDom();
      if (!dom) continue;
      if (/mockExamResult/.test(dom.hash)) {
        log("RESULT PAGE", dom.tail);
        finished = true;
        await sleep(900);
        // 结果页若还有「提交/完成」类按钮，自动点击
        try {
          const sub = await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>/提交|完成|交卷|确定/.test(x.textContent.trim()) && !x.disabled && !/is-disabled/.test(x.className) && x.offsetParent!==null); if(b){ b.click(); return b.textContent.trim(); } return '';})()`);
          if (sub) { log("CLICKED result submit:", sub); await sleep(1200); }
        } catch (e) {}
        try { log("FINAL TEXT:", (await ev("document.body.innerText.replace(/\\s+/g,' ').slice(-800)")) || ""); } catch (e) {}
        break;
      }
      pausedNow = dom.tips.includes("暂停中") || dom.btn.includes("btn-play");
      if (pausedNow && Date.now() - lastResume > 1200) {
        lastResume = Date.now();
        focusETS();
        try {
          const ok = await ev(`(()=>{const b=document.querySelector('.exam-action-bar button.btn-play')||document.querySelector('button.btn-play'); if(b){b.click(); return true;} return false;})()`);
          if (ok) log("RESUMED paused practice");
        } catch (e) {}
      }
      // 页面意外回到作业列表：视为结束
      if (!finished && !/mockExamDetail/.test(dom.hash) && Date.now() - lastResume > 3000) {
        if (/main\/homework/.test(dom.hash)) { log("PAGE RETURNED TO HOMEWORK LIST; finish"); finished = true; break; }
      }
    }
    if (!finished) {
      log("bot loop ended without result page");
      try { log("LAST DOM", JSON.stringify(await getDom())); } catch (e) {}
    }
    emit("PROGRESS", { mode: "mock", phase: "exam", steps, records, plays, done: true });
    emit("DONE", { mode: "mock", ok: finished, setId, steps, records, plays });
  } finally {
    clearInterval(recTimer);
    audioRestore();
    try { ws.close(); } catch (e) {}
  }
  await sleep(200);
  process.exit(finished ? 0 : 1);
}

main().catch((e) => {
  log("ERROR: " + (e && e.message ? e.message : e));
  emit("DONE", { mode: "mock", ok: false, error: String((e && e.message) || e) });
  audioRestore();
  setTimeout(() => process.exit(1), 200);
});
