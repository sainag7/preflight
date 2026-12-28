// Marks the words of a question inside a passage. A visual aid only: ranking happens on the server.

const PLAIN = new Set(
  ("a about after all an and any are as at be been but by can could do does for from had has have " +
    "how i if in into is it its my need not of on or our out should so than that the their them " +
    "then there these they this to too use was we were what when where which who why will with " +
    "would you your").split(" "),
);

export type Piece = { text: string; hit: boolean };

/** "vibrating" and "vibration" share "vibrat". Crude, and enough to catch the eye. */
export function stem(word: string): string {
  for (const end of ["ations", "ation", "ings", "ing", "ions", "ion", "ies", "ed", "es", "s", "e"]) {
    if (word.endsWith(end) && word.length - end.length >= 4) return word.slice(0, -end.length);
  }
  return word;
}

export function highlight(text: string, query: string): Piece[] {
  const words = query.toLowerCase().match(/[a-z0-9]+/g) ?? [];
  const stems = [...new Set(words.filter((w) => w.length > 2 && !PLAIN.has(w)).map(stem))];
  if (stems.length === 0) return [{ text, hit: false }];
  // Short words must match whole, or "pad" would light up "paddle".
  const parts = stems.map((s) => (s.length < 4 ? `${s}s?\\b` : `${s}[a-z]*`));
  const pattern = new RegExp(`\\b(?:${parts.join("|")})`, "gi");
  const pieces: Piece[] = [];
  let at = 0;
  for (const match of text.matchAll(pattern)) {
    if (match.index > at) pieces.push({ text: text.slice(at, match.index), hit: false });
    pieces.push({ text: match[0], hit: true });
    at = match.index + match[0].length;
  }
  if (at < text.length) pieces.push({ text: text.slice(at), hit: false });
  return pieces;
}
