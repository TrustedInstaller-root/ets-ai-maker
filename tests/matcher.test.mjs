import test from "node:test";
import assert from "node:assert/strict";
import { normalize, stripHtml, toHalfWidth, diceCoefficient, buildAnswerMap, mergeAnswerMaps, resolveAnswer, findEntry, resolveOption } from "../embed/scripts/matcher.mjs";

const struct = JSON.stringify({
  body: {
    word_question: [
      {
        translate: "苹果", content: "apple", answer: "B",
        option: JSON.stringify([
          { option_name: "A", option_value: "banana" },
          { option_name: "B", option_value: "apple" },
          { option_name: "C", option_value: "orange" },
          { option_name: "D", option_value: "pear" },
        ]),
      },
      {
        translate: "美丽的", content: "beautiful", answer: "A",
        option: [{ option_name: "A", option_value: "beautiful" }, { option_name: "B", option_value: "ugly" }, { option_name: "C", option_value: "handsome" }, { option_name: "D", option_value: "pretty" }],
      },
      {
        translate: "放弃", content: "give up", answer: "C",
        option: JSON.stringify([
          { option_name: "A", option_value: "give in" }, { option_name: "B", option_value: "give out" },
          { option_name: "C", option_value: "give up" }, { option_name: "D", option_value: "give away" },
        ]),
      },
    ],
  },
});

test("normalize 去标点/全角/大小写/HTML", () => {
  assert.equal(normalize("  ＡＢＣ，def! "), "abcdef");
  assert.equal(normalize("<p>Hello&nbsp;<b>World</b></p>"), "helloworld");
  assert.equal(stripHtml("Three years old.</br>"), "Three years old.");
  assert.equal(toHalfWidth("１２３　Ａ"), "123 A");
});

test("diceCoefficient 相似度范围", () => {
  assert.equal(diceCoefficient("apple", "apple"), 1);
  assert.ok(diceCoefficient("apple", "apples") > 0.7);
  assert.ok(diceCoefficient("apple", "banana") < 0.3);
});

test("buildAnswerMap 解析题库", () => {
  const am = buildAnswerMap(struct);
  assert.equal(am.count, 3);
  assert.equal(am.entries.length, 3);
  const e = am.entries[0];
  assert.equal(e.answerText, "apple");
  assert.equal(e.answerIndex, 1);
  assert.equal(e.answerLetter, "B");
});

test("resolveAnswer 精确匹配（中文提示 / 英文内容）", () => {
  const am = buildAnswerMap(struct);
  let r = resolveAnswer("苹果", ["banana", "apple", "orange", "pear"], am);
  assert.equal(r.index, 1);
  assert.equal(r.how, "option-exact");
  r = resolveAnswer("beautiful", ["beautiful", "ugly", "handsome", "pretty"], am);
  assert.equal(r.index, 0);
  r = resolveAnswer("GIVE UP", ["give in", "give out", "give up", "give away"], am);
  assert.equal(r.index, 2);
});

test("resolveAnswer 选项带前缀/标点差异时仍能命中", () => {
  const am = buildAnswerMap(struct);
  const r = resolveAnswer("苹果", ["A. banana", "B. Apple!", "C. orange", "D. pear"], am);
  assert.equal(r.index, 1);
  assert.match(r.how, /option-(contain|fuzzy)/);
});

test("resolveAnswer 题干有噪声时走包含/模糊匹配", () => {
  const am = buildAnswerMap(struct);
  let r = resolveAnswer("美丽的（形容词）", ["beautiful", "ugly", "handsome", "pretty"], am);
  assert.equal(r.index, 0);
  r = resolveAnswer("beautifull", ["beautiful", "ugly", "handsome", "pretty"], am); // 拼写误差
  assert.equal(r.index, 0);
});

test("resolveAnswer 无匹配返回 null", () => {
  const am = buildAnswerMap(struct);
  assert.equal(resolveAnswer("完全无关的题目 xyz", ["a", "b", "c", "d"], am), null);
  assert.equal(resolveAnswer("苹果", ["x"], am), null); // 选项数量不足且无法匹配
  assert.equal(resolveAnswer("苹果", ["x", "y"], am).how, "index"); // 选项对不上时按答案字母下标回退
});

test("mergeAnswerMaps 合并多份题库并去重", () => {
  const a = buildAnswerMap(struct);
  const b = buildAnswerMap(JSON.stringify([{ body: { word_question: [{ translate: "香蕉", answer: "A", option: [{ option_name: "A", option_value: "banana" }, { option_name: "B", option_value: "apple" }] }] } }]));
  const m = mergeAnswerMaps([a, b, a]);
  assert.equal(m.entries.length, 4);
  assert.equal(m.count, 3);
  assert.equal(resolveAnswer("香蕉", ["banana", "apple"], m).index, 0);
});

test("findEntry / resolveOption 直接调用", () => {
  const am = buildAnswerMap(struct);
  const f = findEntry("apple", am);
  assert.equal(f.how, "exact");
  const o = resolveOption(f.entry, ["banana", "apple", "orange", "pear"]);
  assert.equal(o.index, 1);
});
