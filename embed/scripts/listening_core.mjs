// 「听说模拟」答案文本提取核心（纯函数 + 目录扫描，供 listening_bot.mjs 使用，可单独单元测试）
import fs from "node:fs";
import path from "node:path";

const ENTITIES = { nbsp: " ", amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", ldquo: "“", rdquo: "”", lsquo: "‘", rsquo: "’", hellip: "…", mdash: "—", ndash: "–" };

/** 去掉 HTML 标签/实体并压缩空白 */
export function cleanText(input) {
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
  // 朗读文本里常见的占位/提示符号
  s = s.replace(/[_—–\-]{2,}/g, " ").replace(/[“”"]/g, " ");
  return s.replace(/\s+/g, " ").trim();
}

/** 从单条 content.json 的 info 里取出用于 TTS 的标准答案文本 */
export function extractText(info) {
  if (!info || typeof info !== "object") return "";
  const firstStd = (q) => {
    if (!q) return "";
    if (Array.isArray(q.std) && q.std.length) {
      const std = q.std.find((x) => x && (x.value || x.ai));
      return (std && (std.value || std.ai)) || "";
    }
    return q.answer || q.ai || "";
  };
  if (Array.isArray(info.question) && info.question.length) return cleanText(firstStd(info.question[0]));
  const std = firstStd(info);
  if (std) return cleanText(std);
  return cleanText(info.ai || info.symbol || info.value || "");
}

/**
 * 扫描 <setDir>/content_* 目录，得到：
 *   manifest: { [entityId]: [wavFile, ...] }
 *   entries:  [{ file, text, id, q }]
 */
export function buildEntriesFromDir(setDir) {
  const manifest = {};
  const entries = [];
  let dirs = [];
  try {
    dirs = fs.readdirSync(setDir).filter((d) => /^content_/.test(d)).sort();
  } catch (e) {
    return { manifest, entries };
  }
  for (const d of dirs) {
    const id = d.replace(/^content_/, "");
    let j;
    try {
      j = JSON.parse(fs.readFileSync(path.join(setDir, d, "content.json"), "utf8"));
    } catch (e) {
      continue;
    }
    const info = (j && j.info) || {};
    if (Array.isArray(info.question) && info.question.length) {
      const list = [];
      info.question.forEach((q, i) => {
        const txt = extractText({ question: [q] });
        if (!txt) return;
        const file = id + "_" + (i + 1) + ".wav";
        list.push(file);
        entries.push({ file, text: txt, id, q: i + 1 });
      });
      if (list.length) manifest[id] = list;
    } else {
      const txt = extractText(info);
      if (!txt) continue;
      const file = id + ".wav";
      manifest[id] = [file];
      entries.push({ file, text: txt, id, q: 1 });
    }
  }
  return { manifest, entries };
}

/** 一个 wav 是否已生成且大小合理 */
export function wavReady(file) {
  try {
    return fs.existsSync(file) && fs.statSync(file).size > 1000;
  } catch (e) {
    return false;
  }
}

/** 针对录音步骤（entity_id, 第几次录音）挑选要播放的 wav 文件 */
export function pickWav(manifest, entityId, count) {
  const arr = manifest[entityId] || [];
  if (!arr.length) return entityId + "_" + count + ".wav";
  return arr[count - 1] || arr[arr.length - 1] || arr[0];
}
