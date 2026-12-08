// Find the OCR words that show a field's value, so the review screen can outline them.
import type { Word } from "./types.ts";

const norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

/** Digits of an amount without separators or a zero decimal part: "1.234.500,00" -> "1234500". */
export function amountDigits(s: string): string {
  const t = s.replace(/[^\d.,-]/g, "");
  const m = /^(.*?)[.,](\d{1,2})$/.exec(t);
  const [whole, frac] = m ? [m[1], m[2]] : [t, ""];
  const digits = whole.replace(/[^\d]/g, "");
  return /^0*$/.test(frac) ? digits : digits + frac;
}

export function matchWords(words: Word[], value: string | null, isAmount: boolean): Word[] {
  if (!value) return [];
  if (isAmount) {
    const want = amountDigits(value);
    if (want.length < 2) return [];
    return words.filter((w) => /\d/.test(w.text) && amountDigits(w.text) === want);
  }
  const whole = norm(value);
  if (!whole) return [];
  const exact = words.filter((w) => norm(w.text) === whole);
  if (exact.length) return exact;
  // Multi-word values (names, addresses): every word that is one of the value's tokens.
  const tokens = new Set(value.split(/\s+/).map(norm).filter((t) => t.length >= 3));
  return words.filter((w) => tokens.has(norm(w.text)));
}
