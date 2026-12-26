import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { cleanText, extractText, buildEntriesFromDir, pickWav, wavReady } from "../embed/scripts/listening_core.mjs";

test("cleanText 去标签/实体/空白", () => {
  assert.equal(cleanText("<p>Hello&nbsp; <b>World</b></p>"), "Hello World");
  assert.equal(cleanText("Three years old.</br>"), "Three years old.");
  assert.equal(cleanText("a &amp; b &lt;c&gt;"), "a & b <c>");
});

test("extractText 兼容多种题型结构", () => {
  assert.equal(extractText({ question: [{ std: [{ value: "Three years old.</br>" }] }, { std: [{ value: "x" }] }] }), "Three years old.");
  assert.equal(extractText({ ai: "attack", value: "/əˈtæk/", symbol: "attack" }), "attack");
  assert.equal(extractText({ std: [{ value: "Two months ago, a little cat.</br>" }] }), "Two months ago, a little cat.");
  assert.equal(extractText({ value: "<p>It's a dog.</p><p>It is cute.</p>", ai: "" }), "It's a dog. It is cute.");
  assert.equal(extractText({}), "");
});

test("buildEntriesFromDir 生成清单与条目", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "ets-set-"));
  fs.mkdirSync(path.join(dir, "content_100"), { recursive: true });
  fs.writeFileSync(path.join(dir, "content_100", "content.json"), JSON.stringify({ info: { ai: "attack", value: "/əˈtæk/" } }));
  fs.mkdirSync(path.join(dir, "content_101"), { recursive: true });
  fs.writeFileSync(path.join(dir, "content_101", "content.json"), JSON.stringify({ info: { question: [{ std: [{ value: "Three years old.</br>" }] }, { std: [{ value: "Her dog is three.</br>" }] }] } }));
  fs.mkdirSync(path.join(dir, "content_102"), { recursive: true });
  fs.writeFileSync(path.join(dir, "content_102", "content.json"), "{ broken json");
  const { manifest, entries } = buildEntriesFromDir(dir);
  assert.deepEqual(manifest["100"], ["100.wav"]);
  assert.deepEqual(manifest["101"], ["101_1.wav", "101_2.wav"]);
  assert.equal(entries.length, 3);
  assert.equal(entries[0].text, "attack");
  assert.equal(entries[1].text, "Three years old.");
  assert.equal(pickWav(manifest, "101", 1), "101_1.wav");
  assert.equal(pickWav(manifest, "101", 2), "101_2.wav");
  assert.equal(pickWav(manifest, "999", 1), "999_1.wav");
  assert.equal(wavReady(path.join(dir, "nope.wav")), false);
  fs.rmSync(dir, { recursive: true, force: true });
});

// 用本机真实的 ETS 套题数据做一次冒烟验证（不存在则跳过）
const realBase = process.env.APPDATA ? path.join(process.env.APPDATA, "ETS") : "";
const realSet = realBase && fs.existsSync(path.join(realBase, "684592")) ? path.join(realBase, "684592") : "";
test("真实套题 684592 能完整提取 13 个实体 / 20 条答案", { skip: !realSet }, () => {
  const { manifest, entries } = buildEntriesFromDir(realSet);
  assert.equal(Object.keys(manifest).length, 13);
  assert.equal(entries.length, 20);
  for (const e of entries) assert.ok(e.text.length > 0 && !/<[^>]+>/.test(e.text));
  assert.equal(manifest["740805"].length, 2);
  assert.equal(manifest["740808"].length, 4);
});
