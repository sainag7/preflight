import assert from "node:assert/strict";
import { test } from "node:test";

import { explain, parseItems } from "../lib/api.ts";
import { readEvents } from "../lib/events.ts";
import { highlight, stem } from "../lib/highlight.ts";
import { isCut, people, splitPlace, year } from "../lib/place.ts";

const hits = (text: string, query: string) =>
  highlight(text, query)
    .filter((p) => p.hit)
    .map((p) => p.text);

test("related word forms are marked", () => {
  assert.equal(stem("vibrating"), "vibrat");
  assert.deepEqual(hits("Vibration of the bolts was high.", "vibrating bolt"), [
    "Vibration",
    "bolts",
  ]);
});

test("plain words and short lookalikes are not marked", () => {
  assert.deepEqual(hits("What is the paddle for?", "what is the pad for"), []);
});

test("no text is lost or changed", () => {
  const text = "Motor (SRM) loads: 3.5 g at burnout.";
  assert.equal(
    highlight(text, "motor burnout 3.5")
      .map((p) => p.text)
      .join(""),
    text,
  );
});

test("symbols in a question are harmless", () => {
  assert.deepEqual(hits("C++ (a|b) loads", "loads? (a|b) [x"), ["loads"]);
  assert.deepEqual(highlight("text", "???"), [{ text: "text", hit: false }]);
});

test("review items lose their list markers but not their numbers", () => {
  assert.deepEqual(parseItems("1. Fin flutter\n\n - Bolt loads \n\u2022 GPS\n2024 motor mount\n10) O-rings"), [
    "Fin flutter",
    "Bolt loads",
    "GPS",
    "2024 motor mount",
    "O-rings",
  ]);
});

test("places put the clause first", () => {
  assert.deepEqual(splitPlace("clauses 4.1 to 4.3, PDF p. 17", "4 Loads"), {
    main: "4.1 to 4.3",
    detail: "PDF p. 17",
  });
  assert.deepEqual(splitPlace("PDF pp. 12 to 13", null), { main: "PDF pp. 12 to 13", detail: null });
  assert.deepEqual(splitPlace(null, "Abstract"), { main: "Abstract", detail: null });
});

test("bylines", () => {
  assert.equal(people(["A", "B", "C"]), "A and 2 others");
  assert.equal(people(["A", "B"]), "A and B");
  assert.equal(people(["Burkhardt, Wendel M.", "Li, A."]), "Wendel M. Burkhardt and A. Li");
  assert.equal(people(["Smith, J., Jr."]), "Smith, J., Jr.");
  assert.equal(people([]), null);
  assert.equal(year("2014-08-06"), "2014");
});

test("each failure says what to do", () => {
  assert.match(explain(503), /few seconds/);
  assert.match(explain(422), /500 characters/);
  assert.match(explain(502), /started/);
});

test("a passage that stops mid-sentence is marked", () => {
  assert.equal(isCut("volume between the"), true);
  assert.equal(isCut("It held."), false);
});

test("events are read whole, however the network cuts them", async () => {
  const bytes = new TextEncoder().encode('data: {"t":"5 \u00b0C"}\n\ndata: {"t":"b"}\n\n');
  for (const size of [1, 7, bytes.length]) {
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        for (let at = 0; at < bytes.length; at += size) {
          controller.enqueue(bytes.slice(at, at + size));
        }
        controller.close();
      },
    });
    const found: string[] = [];
    for await (const data of readEvents(body)) found.push(JSON.parse(data).t);
    assert.deepEqual(found, ["5 \u00b0C", "b"]);
  }
});
