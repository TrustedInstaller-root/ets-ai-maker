// 文本归一化与答案匹配算法（纯函数模块，供 bot.mjs 使用，也可单独单元测试）
// 设计目标：
//   1. 全角/半角、大小写、标点、HTML 标签、多余空白全部归一化；
//   2. 精确匹配失败时，依次回退到「包含匹配」与「二元组 Dice 相似度」模糊匹配；
//   3. 选项定位依次回退到「选项文本精确」「选项文本包含」「选项模糊」「答案字母下标」。

const ENTITIES = {
  nbsp: " ", amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", ldquo: "“", rdquo: "”",
  lsquo: "‘", rsquo: "’", hellip: "…", mdash: "—", ndash: "–",
};

/** 去掉 HTML 标签与常见实体，压缩空白 */
export function stripHtml(input) {
  let s = String(input == null ? "" : input);
  s = s.replace(/<\s*(br|BR)\s*\/?>/g, " ").replace(/<[^>]+>/g, " ");
  s = s.replace(/&(#x?[0-9a-fA-F]+|[a-zA-Z]+);/g, (m, body) => {
    if (body[0] === "#") {
      const code = body[1] === "x" || body[1] === "X" ? parseInt(body.slice(2), 16) : parseInt(body.slice(1), 10);
      return Number.isFinite(code) && code > 0 ? String.fromCodePoint(code) : " ";
    }
    const v = ENTITIES[body.toLowerCase()];
    return v !== undefined ? v : " ";
  });
  return s.replace(/\s+/g, " ").trim();
}

/** 全角转半角（含全角空格） */
export function toHalfWidth(input) {
  let out = "";
  for (const ch of String(input == null ? "" : input)) {
    const c = ch.codePointAt(0);
    if (c === 0x3000) out += " ";
    else if (c >= 0xff01 && c <= 0xff5e) out += String.fromCodePoint(c - 0xfee0);
    else out += ch;
  }
  return out;
}

/** 紧凑归一化：小写、去标点与空白，只保留字母/数字/汉字 */
export function normalize(input) {
  const s = toHalfWidth(stripHtml(input)).toLowerCase();
  return s.replace(/[^\p{L}\p{N}]+/gu, "");
}

/** 归一化但保留单词间空格（用于展示或按词匹配） */
export function normalizeLoose(input) {
  const s = toHalfWidth(stripHtml(input)).toLowerCase();
  return s.replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

function bigramCounts(s) {
  const m = new Map();
  if (!s) return m;
  if (s.length === 1) {
    m.set(s, 1);
    return m;
  }
  for (let i = 0; i < s.length - 1; i++) {
    const g = s.slice(i, i + 2);
    m.set(g, (m.get(g) || 0) + 1);
  }
  return m;
}

/** 二元组 Dice 相似度，返回 0~1 */
export function diceCoefficient(a, b) {
  const x = normalize(a);
  const y = normalize(b);
  if (!x || !y) return 0;
  if (x === y) return 1;
  if (x.length < 2 || y.length < 2) return 0;
  const ma = bigramCounts(x);
  const mb = bigramCounts(y);
  let overlap = 0;
  for (const [g, n] of ma) {
    const k = mb.get(g);
    if (k) overlap += Math.min(n, k);
  }
  const total = x.length - 1 + (y.length - 1);
  return total > 0 ? (2 * overlap) / total : 0;
}

/** 解析 /g/homework/struct 响应体，兼容多种外层包装 */
export function parseStructBody(bodyText) {
  let j = typeof bodyText === "string" ? JSON.parse(bodyText) : bodyText;
  let body = j;
  if (Array.isArray(j) && j[0] && j[0].body) body = j[0].body;
  else if (j && j.body) body = j.body;
  const qs = (body && body.word_question) || (body && body.body && body.body.word_question) || [];
  return Array.isArray(qs) ? qs : [];
}

function parseOptions(raw) {
  if (Array.isArray(raw)) return raw;
  if (typeof raw === "string" && raw.trim()) {
    try {
      const v = JSON.parse(raw);
      return Array.isArray(v) ? v : [];
    } catch (e) {
      return [];
    }
  }
  return [];
}

/**
 * 构建答案索引。
 * 返回 { entries, map, count }；entries 便于模糊匹配，map 为 "T:xxx"/"C:xxx" 精确索引。
 */
export function buildAnswerMap(bodyText) {
  const qs = parseStructBody(bodyText);
  const map = new Map();
  const entries = [];
  for (const q of qs) {
    const opts = parseOptions(q.option);
    const letter = String(q.answer == null ? "" : q.answer).trim().toUpperCase();
    let answerText = "";
    let answerIndex = -1;
    for (let i = 0; i < opts.length; i++) {
      if (String(opts[i].option_name || "").trim().toUpperCase() === letter) {
        answerText = String(opts[i].option_value == null ? "" : opts[i].option_value);
        answerIndex = i;
        break;
      }
    }
    if (!answerText && opts.length && /^[A-Z]$/.test(letter)) {
      const idx = letter.charCodeAt(0) - 65;
      if (idx >= 0 && idx < opts.length) {
        answerText = String(opts[idx].option_value == null ? "" : opts[idx].option_value);
        answerIndex = idx;
      }
    }
    const entry = {
      prompt: stripHtml(q.translate || ""),
      content: stripHtml(q.content || ""),
      answerText: stripHtml(answerText),
      answerLetter: letter,
      answerIndex,
      options: opts.map((o) => stripHtml(o && o.option_value)),
      nPrompt: normalize(q.translate || ""),
      nContent: normalize(q.content || ""),
      nAnswer: normalize(answerText),
    };
    if (!entry.nAnswer && answerIndex < 0) continue;
    entries.push(entry);
    if (entry.nPrompt) map.set("T:" + entry.nPrompt, entry);
    if (entry.nContent) map.set("C:" + entry.nContent, entry);
  }
  return { entries, map, count: qs.length };
}

/** 在候选条目中按精确 → 包含 → 模糊的顺序查找题目 */
export function findEntry(question, answerMap, fuzzyThreshold = 0.72) {
  if (!answerMap) return null;
  const nq = normalize(question);
  if (!nq) return null;
  const exact = answerMap.map.get("T:" + nq) || answerMap.map.get("C:" + nq);
  if (exact) return { entry: exact, how: "exact", score: 1 };

  // 包含匹配：题目文本包含题干或题干包含题目文本
  let contain = null;
  for (const e of answerMap.entries) {
    for (const target of [e.nPrompt, e.nContent]) {
      if (!target || target.length < 2) continue;
      const shorter = Math.min(target.length, nq.length);
      const longer = Math.max(target.length, nq.length);
      if (shorter / longer < 0.45) continue;
      if (nq.includes(target) || target.includes(nq)) {
        const score = shorter / longer;
        if (!contain || score > contain.score) contain = { entry: e, how: "contain", score };
      }
    }
  }
  if (contain && contain.score >= 0.45) return contain;

  // 模糊匹配：Dice 相似度
  let best = null;
  for (const e of answerMap.entries) {
    let score = 0;
    if (e.nPrompt) score = Math.max(score, diceCoefficient(nq, e.nPrompt));
    if (e.nContent) score = Math.max(score, diceCoefficient(nq, e.nContent));
    if (!best || score > best.score) best = { entry: e, how: "fuzzy", score };
  }
  if (best && best.score >= fuzzyThreshold) return best;
  return null;
}

/** 在页面选项列表中定位正确选项下标，返回 { index, text, how } 或 null */
export function resolveOption(entry, items, fuzzyThreshold = 0.68) {
  if (!entry || !Array.isArray(items) || !items.length) return null;
  const nItems = items.map((t) => normalize(t));

  if (entry.nAnswer) {
    const exact = nItems.indexOf(entry.nAnswer);
    if (exact >= 0) return { index: exact, text: items[exact], how: "option-exact" };
    // 包含匹配（选项里可能带 "A." 前缀或标点差异）
    let contain = null;
    for (let i = 0; i < nItems.length; i++) {
      const it = nItems[i];
      if (!it) continue;
      const shorter = Math.min(it.length, entry.nAnswer.length);
      const longer = Math.max(it.length, entry.nAnswer.length);
      if (shorter / longer < 0.5) continue;
      if (it.includes(entry.nAnswer) || entry.nAnswer.includes(it)) {
        const score = shorter / longer;
        if (!contain || score > contain.score) contain = { index: i, text: items[i], how: "option-contain", score };
      }
    }
    if (contain) return { index: contain.index, text: contain.text, how: contain.how };
    // 模糊匹配
    let best = null;
    for (let i = 0; i < nItems.length; i++) {
      const score = diceCoefficient(entry.nAnswer, nItems[i]);
      if (!best || score > best.score) best = { index: i, text: items[i], how: "option-fuzzy", score };
    }
    if (best && best.score >= fuzzyThreshold) return { index: best.index, text: best.text, how: best.how };
  }
  if (entry.answerIndex >= 0 && entry.answerIndex < items.length) {
    return { index: entry.answerIndex, text: items[entry.answerIndex], how: "index" };
  }
  return null;
}

/** 综合入口：题目 + 页面选项 → 最终答案 */
export function resolveAnswer(question, items, answerMap) {
  const found = findEntry(question, answerMap);
  if (!found) return null;
  const opt = resolveOption(found.entry, items);
  if (!opt) return null;
  return { ...opt, how: found.how === "exact" ? opt.how : found.how + "+" + opt.how, score: found.score, entry: found.entry };
}

/** 合并多个 struct 响应的答案索引（后到的覆盖先到的） */
export function mergeAnswerMaps(maps) {
  const merged = { entries: [], map: new Map(), count: 0 };
  const seen = new Set();
  for (const m of maps) {
    if (!m) continue;
    merged.count = Math.max(merged.count, m.count || 0);
    for (const e of m.entries) {
      const key = e.nPrompt + "|" + e.nContent + "|" + e.nAnswer;
      if (seen.has(key)) continue;
      seen.add(key);
      merged.entries.push(e);
      if (e.nPrompt) merged.map.set("T:" + e.nPrompt, e);
      if (e.nContent) merged.map.set("C:" + e.nContent, e);
    }
  }
  return merged;
}
