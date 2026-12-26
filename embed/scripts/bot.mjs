// 讯飞E听说「单词PK」自动答题脚本
// 原理：通过 CEF 调试端口(127.0.0.1:10086)读取页面 DOM，并拦截 /g/homework/struct 接口
//      拿到本轮 30 题的题库(含正确答案)，按题目中文提示匹配后直接触发对应选项的点击。
// 用法：node bot.mjs            （会自动从主界面开始一轮新的练习）
//      node bot.mjs --no-start （只在已经开始的答题中接管，不重新开始）
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, "..");
const DEBUG_PORT = 10086;
const OUT_DIR = path.join(ROOT, "log");
fs.mkdirSync(OUT_DIR, { recursive: true });
const NO_START = process.argv.includes("--no-start");
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const log = (...a) => console.log(new Date().toISOString().slice(11, 23), ...a);
const norm = (s) => String(s || "").replace(/\s+/g, "").trim();

// ---------- CDP 连接 ----------
async function connect() {
  const list = await (await fetch(`http://127.0.0.1:${DEBUG_PORT}/json`)).json();
  const page = list.find(x => x.type === "page");
  if (!page) throw new Error("没找到 E听说 的页面目标");
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  let idm = 1;
  const pending = new Map();
  const listeners = [];
  ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); return; }
    for (const fn of listeners) fn(m);
  });
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  const send = (method, params = {}) => { const myId = idm++; return new Promise(res => { pending.set(myId, res); ws.send(JSON.stringify({ id: myId, method, params })); }); };
  const evaluate = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    const rr = r.result;
    if (rr && rr.exceptionDetails) throw new Error("JS异常: " + JSON.stringify(rr.exceptionDetails).slice(0, 300));
    return rr && rr.result ? rr.result.value : undefined;
  };
  return { ws, send, evaluate, listeners };
}

const { ws, send, evaluate, listeners } = await connect();
await send("Network.enable");

// ---------- 拦截 struct 接口 ----------
let structPromise = null;
let structResolve = null;
function armStructCapture() {
  structPromise = new Promise(res => { structResolve = res; });
  return structPromise;
}
listeners.push((m) => {
  if (m.method === "Network.responseReceived" && m.params.type === "XHR" && /\/g\/homework\/struct/.test(m.params.response.url)) {
    armStructCapture();
    structPromise.__rid = m.params.requestId;
  } else if (m.method === "Network.loadingFinished") {
    const p = structPromise;
    if (p && p.__rid === m.params.requestId && structResolve) {
      const resolve = structResolve; structResolve = null;
      send("Network.getResponseBody", { requestId: m.params.requestId }).then(r => {
        try { resolve(r.result.body); } catch (e) { resolve(""); }
      });
    }
  }
});

async function waitFor(expr, timeout = 8000, interval = 100) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeout) {
    try { if (await evaluate(expr)) return true; } catch (e) {}
    await sleep(interval);
  }
  return false;
}

// ---------- 启动一轮练习 ----------
let structBody = null;
if (!NO_START) {
  // 回到主界面
  await evaluate(`(async()=>{ location.hash = '#/main/homework'; await new Promise(r=>setTimeout(r,300)); return true; })()`);
  const okList = await waitFor(`!!document.querySelector('.overtime.do')`, 8000, 150);
  if (!okList) throw new Error("主界面没找到「做练习」按钮");
  await sleep(300);
  armStructCapture();
  log("点击「做练习」…");
  await evaluate(`(()=>{ const e=[...document.querySelectorAll('.overtime.do')][0]; e.click(); return true; })()`);
  const okStart = await waitFor(`[...document.querySelectorAll('*')].some(e=>e.children.length===0 && e.textContent.trim()==='开始练习')`, 8000, 120);
  if (!okStart) throw new Error("没有出现「开始练习」按钮");
  await sleep(200);
  await sleep(2200); // 等详情页稳定、事件监听挂好
  log("点击「开始练习」…");
  for (let attempt = 0; attempt < 3; attempt++) {
    await evaluate(`(()=>{ const s=[...document.querySelectorAll('*')].find(e=>e.children.length===0 && e.textContent.trim()==='开始练习'); if (s) s.click(); return true; })()`);
    const entered = await waitFor(`/pk/i.test(location.hash)`, 2500, 100);
    if (entered) break;
    log("尚未进入答题页，重试点击…");
  }
  await waitFor(`/pk/i.test(location.hash) && !!document.querySelector('.pk')`, 8000, 120);
  log("当前路由: " + await evaluate("location.hash.slice(0,24)"));
  try {
    structBody = await Promise.race([structPromise, sleep(3000).then(() => null)]);
  } catch (e) { structBody = null; }
  if (!structBody) {
    // 万一没抓到（比如已缓存），退而求其次：从当前页面 DOM 无法拿题库，直接读之前保存的
    log("警告：未拦截到 struct 响应，尝试读取缓存文件");
  }
} else {
  log("--no-start 模式：直接接管当前答题");
}

// ---------- 解析题库 ----------
function buildAnswerMap(bodyText) {
  const j = JSON.parse(bodyText);
  let body = j;
  if (Array.isArray(j) && j[0] && j[0].body) body = j[0].body;
  else if (j.body) body = j.body;
  const qs = body.word_question || (body.body && body.body.word_question) || [];
  const map = new Map();
  for (const q of qs) {
    let opts = [];
    try { opts = typeof q.option === "string" ? JSON.parse(q.option) : (q.option || []); } catch (e) {}
    const letter = String(q.answer || "").trim().toUpperCase();
    let answerText = "";
    let answerIndex = -1;
    for (let i = 0; i < opts.length; i++) {
      if (opts[i].option_name === letter) { answerText = opts[i].option_value; answerIndex = i; break; }
    }
    if (!answerText && opts.length) {
      const inx = letter.charCodeAt(0) - 65;
      if (inx >= 0 && inx < opts.length) { answerText = opts[inx].option_value; answerIndex = inx; }
    }
    const entry = { prompt: q.translate, content: q.content, answerText, answerLetter: letter, answerIndex, options: opts.map(o => o.option_value) };
    if (q.translate) map.set("T:" + norm(q.translate), entry);
    if (q.content) map.set("C:" + norm(q.content), entry);
  }
  return { map, count: qs.length };
}

let answerMap = null;
if (structBody) {
  answerMap = buildAnswerMap(structBody);
  log(`题库已获取：${answerMap.count} 题`);
  fs.writeFileSync(OUT_DIR + "\\last_struct.json", structBody);
} else {
  // 读取上一次缓存
  try {
    const cached = fs.readFileSync(OUT_DIR + "\\last_struct.json", "utf8");
    answerMap = buildAnswerMap(cached);
    log(`使用缓存题库：${answerMap.count} 题`);
  } catch (e) {}
}

// ---------- 答题主循环 ----------
const answeredKeys = new Set();
const logLines = [];
let answered = 0;
const startTime = Date.now();

while (Date.now() - startTime < 240000) {
  let state;
  try {
    state = await evaluate(`(()=>{
      const q = document.querySelector('.question-title');
      const items = [...document.querySelectorAll('.question-items .select-item-content')].map(e=>e.textContent.trim());
      const prog = document.querySelector('.intro-center-progress') ? document.querySelector('.intro-center-progress').textContent.trim() : '';
      const timer = document.querySelector('.intro-center-time div') ? document.querySelector('.intro-center-time div').textContent.trim() : '';
      return JSON.stringify({q: q ? q.textContent.trim() : '', items, prog, timer, hash: location.hash.slice(0,16)});
    })()`);
  } catch (e) { await sleep(100); continue; }
  if (!state) { await sleep(100); continue; }
  const st = JSON.parse(state);
  if (!st.q || st.items.length === 0) {
    globalThis.__idle = (globalThis.__idle || 0) + 1;
    if (globalThis.__idle % 80 === 1) log(`等待题目… hash=${st.hash} q=${st.q || "-"} items=${st.items.length}`);
    // 等待 VS 动画结束/结算界面
    if (!/pk/i.test(st.hash) && st.hash.length > 2 && answered > 0) break;
    await sleep(60);
    continue;
  }
  globalThis.__idle = 0;
  const key = st.prog + "|" + norm(st.q);
  if (answeredKeys.has(key)) { await sleep(40); continue; }

  // 匹配答案
  const entry = answerMap ? (answerMap.map.get("T:" + norm(st.q)) || answerMap.map.get("C:" + norm(st.q))) : null;
  let clickIndex = -1;
  let clickText = "";
  if (entry) {
    if (entry.answerText) {
      clickIndex = st.items.findIndex(t => norm(t) === norm(entry.answerText));
      clickText = entry.answerText;
    }
    if (clickIndex < 0 && entry.answerIndex >= 0 && entry.answerIndex < st.items.length) {
      clickIndex = entry.answerIndex;
      clickText = st.items[clickIndex];
    }
  }
  if (clickIndex < 0) {
    // 没匹配上，记录下来，无法作答
    answeredKeys.add(key); // 避免死循环重复尝试；只记一次
    logLines.push({ t: Date.now() - startTime, prog: st.prog, q: st.q, items: st.items, answer: null, note: "未匹配到答案" });
    log(`⚠ 未匹配：${st.prog} 「${st.q}」 选项=${st.items.join(" / ")}`);
    await sleep(60);
    continue;
  }
  // 触发点击
  let clicked = false;
  try {
    clicked = await evaluate(`(()=>{
      const els = [...document.querySelectorAll('.question-items .select-item')];
      const target = els.find(e => e.textContent.trim() === ${JSON.stringify(st.items[clickIndex])});
      const el = target || els[${clickIndex}];
      if (!el) return false;
      el.click();
      return true;
    })()`);
  } catch (e) { log("click err " + e.message); }
  answeredKeys.add(key);
  answered++;
  logLines.push({ t: Date.now() - startTime, prog: st.prog, q: st.q, items: st.items, answer: clickText, letter: "ABCD"[clickIndex], clicked, note: "ok" });
  log(`✓ ${st.prog} 「${st.q}」 → ${clickText} (${"ABCD"[clickIndex]}) 用时${Date.now() - startTime}ms`);
  await sleep(50);
}

// ---------- 收尾 ----------
await sleep(2500);
let finalText = "";
try { finalText = await evaluate("document.body.innerText"); } catch (e) {}
const result = {
  finishedAt: new Date().toISOString(),
  answered,
  elapsedMs: Date.now() - startTime,
  logs: logLines,
  finalTextTail: (finalText || "").slice(-600)
};
fs.writeFileSync(OUT_DIR + "\\last_result.json", JSON.stringify(result, null, 2));
log(`答题结束：已作答 ${answered} 题，耗时 ${((Date.now() - startTime) / 1000).toFixed(1)}s`);
log("页面尾文：" + (finalText || "").replace(/\s+/g, " ").slice(-260));
ws.close();



