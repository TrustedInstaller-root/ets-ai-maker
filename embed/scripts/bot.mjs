// 讯飞E听说「单词PK」自动答题脚本
// 原理：通过 CEF 调试端口(127.0.0.1:10086)读取页面 DOM，并拦截 /g/homework/struct 接口
//      拿到本轮题库(含正确答案)，归一化后按「精确 → 包含 → 模糊」匹配题目并点击正确选项。
// 用法：node bot.mjs                 自动从主界面开始一轮新的练习
//      node bot.mjs --no-start       只在已经开始的答题中接管（--attach 同义）
//      node bot.mjs --timeout=240    最长运行秒数（默认 240）
//      node bot.mjs --port=10086     CEF 调试端口（默认 10086）
// 进度事件（供启动器解析）：stdout 中输出 @@PROGRESS {...} / @@DONE {...}
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { buildAnswerMap, mergeAnswerMaps, resolveAnswer, normalize } from "./matcher.mjs";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, "..");
const OUT_DIR = path.join(ROOT, "log");
fs.mkdirSync(OUT_DIR, { recursive: true });

function argValue(name, fallback) {
  const hit = process.argv.find((a) => a.startsWith("--" + name + "="));
  return hit ? hit.slice(name.length + 3) : fallback;
}
const NO_START = process.argv.includes("--no-start") || process.argv.includes("--attach");
const DEBUG_PORT = parseInt(argValue("port", "10086"), 10) || 10086;
const MAX_MS = Math.max(30, parseInt(argValue("timeout", "240"), 10) || 240) * 1000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (...a) => console.log(new Date().toISOString().slice(11, 23), ...a);
const emit = (tag, obj) => console.log("@@ " + tag + " " + JSON.stringify(obj));
const norm = normalize;

// ---------- CDP 连接（带重试） ----------
async function connect() {
  const deadline = Date.now() + 12000;
  let lastErr = null;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${DEBUG_PORT}/json`, { signal: AbortSignal.timeout(1500) });
      const list = await res.json();
      const pages = list.filter((x) => x.type === "page" && x.webSocketDebuggerUrl);
      const page = pages.find((x) => /ets|exam|homework/i.test(x.url || "")) || pages[0];
      if (!page) throw new Error("没找到 E听说 的页面目标");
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
        ws.onerror = (e) => { clearTimeout(t); rej(new Error("CDP WebSocket 连接失败")); };
      });
      const send = (method, params = {}) => new Promise((res2) => { const myId = idm++; pending.set(myId, res2); ws.send(JSON.stringify({ id: myId, method, params })); });
      const evaluate = async (expression) => {
        const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
        const rr = r && r.result;
        if (rr && rr.exceptionDetails) throw new Error("JS异常: " + JSON.stringify(rr.exceptionDetails).slice(0, 300));
        return rr && rr.result ? rr.result.value : undefined;
      };
      return { ws, send, evaluate, listeners };
    } catch (e) {
      lastErr = e;
      await sleep(400);
    }
  }
  throw new Error("无法连接 E听说调试端口 " + DEBUG_PORT + "：" + (lastErr && lastErr.message));
}

async function main() {
  const { ws, send, evaluate, listeners } = await connect();
  await send("Network.enable");

  // ---------- 拦截 struct 接口（XHR / Fetch 均捕获，多次响应自动合并） ----------
  const capturedBodies = [];
  let answerMap = null;
  const pendingStruct = new Map();
  listeners.push((m) => {
    if (m.method === "Network.responseReceived" && /\/g\/homework\/struct/.test((m.params.response && m.params.response.url) || "")) {
      pendingStruct.set(m.params.requestId, Date.now());
    } else if (m.method === "Network.loadingFinished" && pendingStruct.has(m.params.requestId)) {
      pendingStruct.delete(m.params.requestId);
      send("Network.getResponseBody", { requestId: m.params.requestId }).then((r) => {
        const body = r && r.result && r.result.body;
        if (!body) return;
        try {
          const am = buildAnswerMap(body);
          if (!am.count) return;
          capturedBodies.push(body);
          answerMap = mergeAnswerMaps(capturedBodies.map((b) => buildAnswerMap(b)));
          log(`题库已获取：${am.count} 题（累计 ${answerMap.entries.length} 条）`);
          try { fs.writeFileSync(path.join(OUT_DIR, "last_struct.json"), body); } catch (e) {}
        } catch (e) {
          log("解析 struct 失败：" + e.message);
        }
      }).catch(() => {});
    } else if (m.method === "Network.loadingFailed" && pendingStruct.has(m.params.requestId)) {
      pendingStruct.delete(m.params.requestId);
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
  if (!NO_START) {
    await evaluate(`(async()=>{ location.hash = '#/main/homework'; await new Promise(r=>setTimeout(r,300)); return true; })()`);
    const okList = await waitFor(`!!document.querySelector('.overtime.do')`, 8000, 150);
    if (!okList) throw new Error("主界面没找到「做练习」按钮");
    await sleep(300);
    log("点击「做练习」…");
    await evaluate(`(()=>{ const e=[...document.querySelectorAll('.overtime.do')][0]; e.click(); return true; })()`);
    const okStart = await waitFor(`[...document.querySelectorAll('*')].some(e=>e.children.length===0 && e.textContent.trim()==='开始练习')`, 8000, 120);
    if (!okStart) throw new Error("没有出现「开始练习」按钮");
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
  } else {
    log("--no-start 模式：直接接管当前答题");
  }

  // 等待 struct 响应到达（最多 4 秒）
  for (let i = 0; i < 40 && !(answerMap && answerMap.entries.length); i++) await sleep(100);
  if (!answerMap || !answerMap.entries.length) {
    // 退而求其次：读取上一次缓存的题库
    try {
      const cached = fs.readFileSync(path.join(OUT_DIR, "last_struct.json"), "utf8");
      answerMap = buildAnswerMap(cached);
      log(`未拦截到 struct 响应，使用缓存题库：${answerMap.count} 题`);
    } catch (e) {
      answerMap = null;
      log("警告：没有题库数据（既未拦截到 struct，也没有缓存）");
    }
  }
  const totalQuestions = (answerMap && (answerMap.count || answerMap.entries.length)) || 0;

  // ---------- 答题主循环 ----------
  const answeredKeys = new Set();
  const logLines = [];
  let answered = 0;
  let lastEmit = 0;
  const startTime = Date.now();

  function emitProgress(prog, force = false) {
    const nowMs = Date.now();
    if (!force && nowMs - lastEmit < 120) return;
    lastEmit = nowMs;
    emit("PROGRESS", { mode: "choice", answered, total: totalQuestions, prog: prog || "", elapsed: nowMs - startTime });
  }

  async function readState() {
    try {
      const s = await evaluate(`(()=>{
        const q = document.querySelector('.question-title');
        const items = [...document.querySelectorAll('.question-items .select-item-content')].map(e=>e.textContent.trim());
        const prog = document.querySelector('.intro-center-progress') ? document.querySelector('.intro-center-progress').textContent.trim() : '';
        const timer = document.querySelector('.intro-center-time div') ? document.querySelector('.intro-center-time div').textContent.trim() : '';
        return JSON.stringify({q: q ? q.textContent.trim() : '', items, prog, timer, hash: location.hash.slice(0,16)});
      })()`);
      return s ? JSON.parse(s) : null;
    } catch (e) {
      return null;
    }
  }

  async function clickOption(index, itemText) {
    const expr = (mode) => `(()=>{
      const els = [...document.querySelectorAll('.question-items .select-item')];
      const target = els.find(e => e.textContent.trim() === ${JSON.stringify(itemText)}) || els[${index}];
      if (!target) return false;
      const el = ${mode === "inner" ? "(target.querySelector('.select-item-content') || target)" : "target"};
      try { el.scrollIntoView({block:'nearest'}); } catch(e) {}
      el.click();
      if (${mode === "event"}) {
        for (const t of ['mousedown','mouseup','click']) el.dispatchEvent(new MouseEvent(t,{bubbles:true,cancelable:true,view:window}));
      }
      return true;
    })()`;
    for (const mode of ["plain", "inner", "event"]) {
      try { if (await evaluate(expr(mode))) return true; } catch (e) {}
      await sleep(30);
    }
    return false;
  }

  let idleTicks = 0;
  while (Date.now() - startTime < MAX_MS) {
    const st = await readState();
    if (!st) { await sleep(80); continue; }
    if (!st.q || st.items.length === 0) {
      idleTicks++;
      if (idleTicks % 80 === 1) log(`等待题目… hash=${st.hash} q=${st.q || "-"} items=${st.items.length}`);
      // 结算/离开答题页
      if (!/pk/i.test(st.hash) && st.hash.length > 2 && answered > 0) break;
      await sleep(60);
      continue;
    }
    idleTicks = 0;
    const key = st.prog + "|" + norm(st.q) + "|" + st.items.map(norm).join("/");
    if (answeredKeys.has(key)) { await sleep(30); continue; }

    const res = resolveAnswer(st.q, st.items, answerMap);
    if (!res) {
      answeredKeys.add(key);
      logLines.push({ t: Date.now() - startTime, prog: st.prog, q: st.q, items: st.items, answer: null, note: "未匹配到答案" });
      log(`⚠ 未匹配：${st.prog} 「${st.q}」 选项=${st.items.join(" / ")}`);
      await sleep(40);
      continue;
    }

    // 点击并校验：点击后最多等 400ms 看题目/选项是否发生变化，否则换点击策略重试
    let ok = false;
    for (let attempt = 0; attempt < 3 && !ok; attempt++) {
      const clicked = await clickOption(res.index, res.text);
      if (!clicked) { await sleep(40); continue; }
      const tWait = Date.now();
      while (Date.now() - tWait < 400) {
        await sleep(25);
        const after = await readState();
        if (!after) break;
        if (after.q !== st.q || after.prog !== st.prog || after.items.map(norm).join("/") !== st.items.map(norm).join("/")) { ok = true; break; }
        try {
          const active = await evaluate(`(()=>{const els=[...document.querySelectorAll('.question-items .select-item')]; return els.some(e=>/active|selected|checked|is-checked|is-select/i.test(e.className));})()`);
          if (active) { ok = true; break; }
        } catch (e) {}
      }
      if (!ok) log(`点击未生效，重试第 ${attempt + 2} 次…`);
    }
    answeredKeys.add(key);
    answered++;
    logLines.push({ t: Date.now() - startTime, prog: st.prog, q: st.q, items: st.items, answer: res.text, letter: "ABCD"[res.index] || "?", clicked: ok, how: res.how, note: ok ? "ok" : "unconfirmed" });
    log(`✓ ${st.prog} 「${st.q}」 → ${res.text} (${"ABCD"[res.index] || "?"}) [${res.how}] 用时${Date.now() - startTime}ms${ok ? "" : " ⚠未确认"}`);
    emitProgress(st.prog, true);
    await sleep(20);
  }

  // ---------- 收尾 ----------
  await sleep(2200);
  let finalText = "";
  try { finalText = await evaluate("document.body.innerText"); } catch (e) {}
  const elapsedMs = Date.now() - startTime;
  const result = {
    finishedAt: new Date().toISOString(),
    answered,
    total: totalQuestions,
    elapsedMs,
    logs: logLines,
    finalTextTail: (finalText || "").slice(-600),
  };
  try { fs.writeFileSync(path.join(OUT_DIR, "last_result.json"), JSON.stringify(result, null, 2)); } catch (e) {}
  log(`答题结束：已作答 ${answered} 题${totalQuestions ? "/" + totalQuestions : ""}，耗时 ${(elapsedMs / 1000).toFixed(1)}s`);
  log("页面尾文：" + (finalText || "").replace(/\s+/g, " ").slice(-260));
  emit("PROGRESS", { mode: "choice", answered, total: totalQuestions, prog: "", elapsed: elapsedMs, done: true });
  emit("DONE", { mode: "choice", ok: answered > 0, answered, total: totalQuestions, elapsed: elapsedMs });
  try { ws.close(); } catch (e) {}
  await sleep(150);
  process.exit(answered > 0 ? 0 : 1);

}

main().catch((e) => {
  log("ERROR: " + (e && e.message ? e.message : e));
  emit("DONE", { mode: "choice", ok: false, error: String((e && e.message) || e) });
  setTimeout(() => process.exit(1), 120);
});
