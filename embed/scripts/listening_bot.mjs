// 讯飞E听说「听说模拟」练习模式自动答题脚本（外放模式 / VB-Audio 虚拟声卡内录）
// 用法：
//   node listening_bot.mjs            自动打开当前待完成的听说模拟并接管
//   node listening_bot.mjs --attach   接管当前已经打开的练习页面（不重新导航）
// 特性：
//   - 自动把默认播放/录音切到 VB-Audio Virtual Cable，让 TTS 直接进入录音通道（外放无声）；
//   - 自动识别当前套题 set_id 与 %APPDATA%\ETS\<set_id>\content_*.json；
//   - 自动为新套题生成标准答案 TTS WAV（tts\<set_id>\*.wav），然后自动跳过放音/等待并在录音时播放；
//   - 结束或退出时自动把默认播放/录音恢复为 Realtek 扬声器/麦克风。
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawn, spawnSync } from "node:child_process";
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
const ATTACH = process.argv.includes("--attach");
const LOG = path.join(LOGDIR, "listening_bot.log");
try { fs.appendFileSync(LOG, "\r\n==== start " + new Date().toISOString() + " ====\r\n"); } catch {}
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
function log(...a){ const s = new Date().toISOString().slice(11,23) + " " + a.join(" "); console.log(s); try { fs.appendFileSync(LOG, s + "\r\n"); } catch {} }

// ---------- 音频设备 ----------
function audioCable(){
  try { const r = spawnSync("powershell", ["-NoProfile","-ExecutionPolicy","Bypass","-File",path.join(TOOLS,"audio_to_cable.ps1")], {windowsHide:true,encoding:"utf8",timeout:15000}); log("AUDIO -> virtual cable:", (r.stdout||"").trim() || (r.stderr||"").trim().slice(0,150)); } catch(e){ log("AUDIO cable err", e.message); }
}
let restored = false;
function audioRestore(){
  if (restored) return; restored = true;
  try { const r = spawnSync("powershell", ["-NoProfile","-ExecutionPolicy","Bypass","-File",path.join(TOOLS,"audio_to_realtek.ps1")], {windowsHide:true,encoding:"utf8",timeout:15000}); log("AUDIO restored:", (r.stdout||"").trim() || (r.stderr||"").trim().slice(0,150)); } catch(e){}
}
process.on("SIGINT", ()=>{ log("SIGINT"); audioRestore(); process.exit(0); });
process.on("SIGTERM", ()=>{ audioRestore(); process.exit(0); });
process.on("exit", ()=>{ audioRestore(); });

function focusETS(){
  const ps = `Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public class BFG { [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h); [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c); [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h); }'; $p=Get-Process ETSShell | Where-Object {$_.MainWindowHandle -ne 0} | Select-Object -First 1; if($p){ [BFG]::ShowWindow($p.MainWindowHandle,9) | Out-Null; [BFG]::BringWindowToTop($p.MainWindowHandle) | Out-Null; [BFG]::SetForegroundWindow($p.MainWindowHandle) | Out-Null }`;
  try { spawnSync("powershell", ["-NoProfile","-Command",ps], {windowsHide:true, timeout:8000}); } catch(e){}
}

// ---------- 读取当前套题的本地内容并生成 TTS ----------
const cleanText = (s) => String(s || "").replace(/<[^>]+>/g, " ").replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/\s+/g, " ").trim();
function buildEntries(setId){
  const base = process.env.APPDATA + "\\ETS\\" + setId;
  if (!fs.existsSync(base)) return { base, manifest: {}, entries: [] };
  const dirs = fs.readdirSync(base).filter(d=>/^content_/.test(d)).sort();
  const manifest = {}; const entries = [];
  for (const d of dirs) {
    const id = d.replace(/^content_/, "");
    let j; try { j = JSON.parse(fs.readFileSync(base + "\\" + d + "\\content.json", "utf8")); } catch(e) { continue; }
    const info = j.info || {};
    if (Array.isArray(info.question) && info.question.length) {
      manifest[id] = [];
      info.question.forEach((q, i) => {
        const txt = cleanText((q.std && q.std[0] && q.std[0].value) || q.answer || q.ai || q.value || "");
        if (!txt) return;
        const file = id + "_" + (i + 1) + ".wav";
        manifest[id].push(file);
        entries.push({ file, text: txt, id, q: i + 1 });
      });
    } else {
      const txt = cleanText((info.std && info.std[0] && info.std[0].value) || info.ai || info.value || info.symbol || "");
      if (!txt) continue;
      const file = id + ".wav";
      manifest[id] = [file];
      entries.push({ file, text: txt, id, q: 1 });
    }
  }
  return { base, manifest, entries };
}
async function prepareTts(setId){
  const base = process.env.APPDATA + "\\ETS\\" + setId;
  const t0 = Date.now();
  while (Date.now() - t0 < 25000) {
    if (fs.existsSync(base) && fs.readdirSync(base).some(d=>/^content_/.test(d))) break;
    await sleep(300);
  }
  const { base: b, manifest, entries } = buildEntries(setId);
  const ttsDir = path.join(MUSIC, setId);
  fs.mkdirSync(ttsDir, { recursive: true });
  const missing = [];
  for (const e of entries) {
    const target = path.join(ttsDir, e.file);
    const legacy = path.join(ROOT, "assets", "tts_seed", setId, e.file);
    let ok = fs.existsSync(target) && fs.statSync(target).size > 1000;
    if (!ok && fs.existsSync(legacy) && fs.statSync(legacy).size > 1000) { fs.copyFileSync(legacy, target); ok = true; }
    if (!ok) missing.push(e);
  }
  log(`SET ${setId}: content_*=${Object.keys(manifest).length} entities, answers=${entries.length}, missingWav=${missing.length}`);
  if (missing.length) {
    log("AUTO TTS: generating", missing.length, "wav files ->", ttsDir);
    const planFile = path.join(LOGDIR, "tts_plan_" + setId + ".json");
    fs.writeFileSync(planFile, JSON.stringify(missing, null, 2));
    const r = spawnSync("powershell", ["-NoProfile","-ExecutionPolicy","Bypass","-File", path.join(TOOLS, "auto_tts.ps1"), planFile, ttsDir], {windowsHide:true,encoding:"utf8",timeout:300000});
    log("AUTO TTS done, status", r.status, "out:", (r.stdout||"").trim().split(/\r?\n/).slice(-3).join(" | "), (r.stderr||"").trim().slice(0,200));
  } else {
    log("AUTO TTS: all answer wav files already exist");
  }
  const still = entries.filter(e => !(fs.existsSync(path.join(ttsDir,e.file)) && fs.statSync(path.join(ttsDir,e.file)).size > 1000));
  if (still.length) log("WARN TTS missing after generation:", still.map(e=>e.file).join(","));
  return { manifest, ttsDir, base: b };
}

// ---------- CDP ----------
const list = await (await fetch("http://127.0.0.1:10086/json")).json();
const page = list.find(x => x.type === "page");
if (!page) { log("no CEF page; is E听说 running?"); audioRestore(); process.exit(1); }
const ws = new WebSocket(page.webSocketDebuggerUrl);
let idm=1; const pending=new Map();
ws.addEventListener("message", (ev) => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); return; }
  if (m.method === "Network.webSocketFrameSent" || m.method === "Network.webSocketFrameReceived") {
    const s = String(m.params.response.payloadData || "");
    if (s.includes("[FLOW_PRAC]") && s.includes("exam_step")) {
      const i = s.indexOf("{");
      if (i >= 0) { try { const st = JSON.parse(s.slice(i)); if (st && st.log_name === "exam_step") onStep(st); } catch(e) {} }
    }
  }
});
await new Promise((res,rej)=>{ ws.onopen=res; ws.onerror=rej; });
const send = (method, params={}) => { const i=idm++; return new Promise(r=>{ pending.set(i,r); ws.send(JSON.stringify({id:i,method,params})); }); };
async function ev(expression){ const r=await send("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true}); if(r.result && r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0,200)); return r.result && r.result.result ? r.result.result.value : undefined; }
await send("Network.enable"); await send("Runtime.enable");

// ---------- state ----------
let manifest = {};
let ttsDir = MUSIC;
const known = new Set(fs.readdirSync(SF).filter(f=>f.startsWith("public_")&&f.endsWith(".mp3")));
const stepSeen = new Set();
const recordCounts = {};
let pendingWav = null;
let waitingFile = null;
let activeOrder = null;
let pausedNow = false;
let lastResume = 0;
let finished = false;

function playWav(wav, why){
  if (!wav || !fs.existsSync(wav)) { log("WAV MISSING", wav); return; }
  try {
    const ch = spawn(PLAYER, [wav, "70000"], {detached:true, stdio:"ignore", windowsHide:true});
    ch.unref();
    log("PLAY", wav.split("\\").pop(), "pid", ch.pid, why || "");
  } catch(e) { log("PLAY ERR", e.message); }
}
function consumePending(why){
  if (!pendingWav) return false;
  const wav = pendingWav; pendingWav = null; waitingFile = null; playWav(wav, why); return true;
}
async function skipStep(order){
  for (let tries = 0; tries < 40; tries++) {
    await sleep(130);
    if (activeOrder !== order) return;
    if (pausedNow) continue;
    let ok = false;
    try { ok = await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='下一步'); if(!b) return false; if(b.disabled||/is-disabled/.test(b.className)) return false; b.click(); return true;})()`); } catch(e){}
    if (ok) { log("SKIP next ok for", order); return; }
  }
}
function onStep(st){
  if (stepSeen.has(st.order)) return;
  stepSeen.add(st.order);
  activeOrder = st.order;
  log("STEP", st.entity_id, st.filetype, "fn=" + (st.filename || ""), "playtime=" + (st.playtime||""), "order=" + st.order);
  if (st.filetype === "action.record") {
    const e = st.entity_id;
    const cnt = (recordCounts[e] || 0) + 1; recordCounts[e] = cnt;
    const arr = manifest[e] || [];
    let file = arr[cnt - 1] || arr[0] || (e + "_" + cnt + ".wav");
    pendingWav = ttsDir + "\\" + file;
    log("TARGET WAV", file, "for entity", e, "count", cnt, fs.existsSync(pendingWav) ? "exists" : "MISSING");
    if (waitingFile) { log("RECFILE was earlier than STEP, play now"); consumePending("after-step"); }
  } else if (st.filetype === "wait" || st.filetype === "file.audio") {
    skipStep(st.order);
  }
}
setInterval(() => {
  let files = [];
  try { files = fs.readdirSync(SF).filter(f=>f.startsWith("public_")&&f.endsWith(".mp3")); } catch(e){ return; }
  for (const f of files) {
    if (known.has(f)) continue;
    known.add(f);
    log("RECFILE", f);
    if (pendingWav) consumePending("after-file");
    else { waitingFile = f; setTimeout(() => { if (waitingFile === f) { log("RECFILE no pending wav after 500ms"); waitingFile = null; } }, 500); }
  }
}, 15);

async function getDom(){
  try {
    return JSON.parse(await ev(`(()=>{const f=document.querySelector('iframe.examIframe'); const d=f&&f.contentDocument; return JSON.stringify({hash:location.hash.slice(0,80), tips:(document.querySelector('.exam-action-tips')||{}).innerText||'', btn:(document.querySelector('.exam-action-bar button')||{}).className||'', hasFrame:!!f, iftxt:(d?d.body.innerText.replace(/\\s+/g,' ').slice(-80):''), tail:document.body.innerText.replace(/\\s+/g,' ').slice(-100)});})()`));
  } catch(e) { return null; }
}
async function ensureDashboard(){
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

// ---------- run ----------
audioCable();
focusETS();
await sleep(500);
if (!ATTACH) {
  log("NOT ATTACH: opening practice dashboard...");
  let st = await ensureDashboard();
  if (!st) { log("cannot read DOM"); audioRestore(); process.exit(1); }
  log("DASHBOARD:", st.hash.slice(0,45), st.hasFrame ? "(already active)" : "(not started)");
}
let setId = "";
try { setId = await ev(`(()=>{try{return new URLSearchParams(location.hash.split('?')[1]||'').get('set_id')||''}catch(e){return ''}})()`); } catch(e){}
if (!setId) { log("cannot determine set_id from route:", await ev("location.hash")); audioRestore(); process.exit(1); }
const prep = await prepareTts(setId);
manifest = prep.manifest; ttsDir = prep.ttsDir;
if (!ATTACH) {
  const st = await getDom();
  if (st && !st.hasFrame && /mockExamDetail/.test(st.hash)) {
    const clicked = await ev(`(()=>{const b=document.querySelector('button.btn.btn-play'); if(b){b.click(); return true;} return false;})()`);
    log("CLICKED practice start:", clicked);
    await sleep(1200);
  }
}
log("BOT READY set_id=" + setId + " answers=" + JSON.stringify(Object.fromEntries(Object.entries(manifest).map(([k,v])=>[k,v.length]))));

const t0 = Date.now();
while (Date.now() - t0 < 30*60*1000) {
  await sleep(180);
  const dom = await getDom();
  if (!dom) continue;
  if (/mockExamResult/.test(dom.hash)) {
    log("RESULT PAGE", dom.tail);
    finished = true;
    try { log("FINAL TEXT:", (await ev("document.body.innerText.replace(/\\s+/g,' ').slice(-800)")) || ""); } catch(e){}
    break;
  }
  pausedNow = dom.tips.includes("暂停中") || dom.btn.includes("btn-play");
  if (pausedNow && Date.now() - lastResume > 1200) {
    lastResume = Date.now();
    focusETS();
    try { const ok = await ev(`(()=>{const b=document.querySelector('.exam-action-bar button.btn-play')||document.querySelector('button.btn-play'); if(b){b.click(); return true;} return false;})()`); if (ok) log("RESUMED paused practice"); } catch(e){}
  }
  // safety: if page unexpectedly returned to homework list after finishing
  if (!finished && !/mockExamDetail/.test(dom.hash) && Date.now() - lastResume > 3000) {
    if (/main\/homework/.test(dom.hash)) { log("PAGE RETURNED TO HOMEWORK LIST; finish"); break; }
  }
}
if (!finished) { log("bot loop ended without result page"); try { log("LAST DOM", JSON.stringify(await getDom())); } catch(e){} }
audioRestore();
ws.close();
setTimeout(()=>process.exit(0), 200);


