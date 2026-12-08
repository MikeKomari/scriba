import { test } from "node:test";
import assert from "node:assert/strict";
import { amountDigits, matchWords } from "./highlight.ts";
import { money } from "./format.ts";
import type { Word } from "./types.ts";

const w = (text: string): Word => ({ page: 1, text, box: [0, 0, 0.1, 0.1] });

test("amount digits ignore separators and zero decimals", () => {
  assert.equal(amountDigits("Rp 1.234.500,00"), "1234500");
  assert.equal(amountDigits("1,234,500.00"), "1234500");
  assert.equal(amountDigits("1234500"), "1234500");
  assert.equal(amountDigits("12.50"), "1250");
});

test("amounts match whatever separators the page uses", () => {
  const words = [w("Total"), w("1.234.500"), w("234.500")];
  assert.deepEqual(matchWords(words, "1234500", true).map((x) => x.text), ["1.234.500"]);
});

test("text matches exact word first, then tokens", () => {
  const words = [w("INV-001"), w("PT"), w("Sinar"), w("Jaya"), w("Lain")];
  assert.deepEqual(matchWords(words, "inv-001", false).map((x) => x.text), ["INV-001"]);
  assert.deepEqual(matchWords(words, "PT Sinar Jaya", false).map((x) => x.text), ["Sinar", "Jaya"]);
  assert.deepEqual(matchWords(words, null, false), []);
});

test("money groups thousands on the string", () => {
  assert.equal(money("1234567.50", "IDR"), "IDR 1,234,567.50");
  assert.equal(money("-1000"), "-1,000");
  assert.equal(money(null), "—");
  assert.equal(money("12345678901234567890.01"), "12,345,678,901,234,567,890.01");
});
