import test from "node:test";
import assert from "node:assert/strict";
import {
  clampTime,
  clock,
  issueText,
  lengthMs,
  offsetMs,
  viewportAt,
} from "./events";
import type { EventData } from "./types";

test("finding times preserve recording origin after the initial chunk is lost", () => {
  const data: EventData = {
    origin_ms: 1000,
    events: [
      { type: 4, timestamp: 5000 },
      { type: 2, timestamp: 5001 },
      { type: 3, timestamp: 21000 },
    ],
    gaps: [[0, 4000], { start_ms: 8000, end_ms: 12000 }],
  };
  assert.equal(offsetMs(data), 4000);
  assert.equal(lengthMs(data), 20000);
  assert.equal(clampTime(data, 0), 4000);
  assert.equal(clampTime(data, 9000), 12000);
  assert.equal(clampTime(data, 50000), 20000);
});
test("viewport follows recorded changes using the shared origin", () => {
  const events = [
    { type: 4, timestamp: 1000, data: { width: 1200, height: 800 } },
    { type: 3, timestamp: 6000, data: { source: 4, width: 390, height: 844 } },
  ];
  assert.deepEqual(viewportAt(events, 1000, 6000, { width: 1, height: 1 }), {
    width: 390,
    height: 844,
  });
  assert.equal(clock(83000), "1:23");
});
test("copied issues retain supplied evidence text and replay deep link", () => {
  const text = issueText(
    {
      title: "Save failed",
      what_happened: "Network failed.",
      repro_steps: [],
      suggested_issue: {
        title: "Fix saving",
        body: "The save request returned 500.",
      },
    },
    "https://replay.example/app/sessions/one?t=8",
  );
  assert.match(text, /^Fix saving\n\nThe save request returned 500\./);
  assert.match(
    text,
    /Replay: https:\/\/replay.example\/app\/sessions\/one\?t=8$/,
  );
});
