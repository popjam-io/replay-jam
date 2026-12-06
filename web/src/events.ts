import type { EventData, ReplayEvent } from "./types";

// The API has already dropped dependent events after missing chunks. These helpers
// preserve its origin rather than treating the first remaining snapshot as time zero.
export function offsetMs(data: EventData): number {
  return Math.max(
    0,
    (data.events[0]?.timestamp ?? data.origin_ms) - data.origin_ms,
  );
}
export function lengthMs(data: EventData): number {
  return Math.max(
    0,
    (data.events.at(-1)?.timestamp ?? data.origin_ms) - data.origin_ms,
  );
}
export function gapBounds(gap: EventData["gaps"][number]): [number, number] {
  if (Array.isArray(gap)) return gap;
  const start = gap.start_ms ?? gap.from_ms ?? 0;
  return [start, gap.end_ms ?? gap.to_ms ?? start];
}
export function clampTime(data: EventData, time: number): number {
  let target = Math.min(Math.max(offsetMs(data), time), lengthMs(data));
  for (const gap of data.gaps) {
    const [start, end] = gapBounds(gap);
    if (target >= start && target < end) target = end;
  }
  return Math.min(target, lengthMs(data));
}
export function viewportAt(
  events: ReplayEvent[],
  origin: number,
  time: number,
  fallback: { width: number; height: number },
) {
  let current = fallback;
  for (const event of events) {
    if (event.timestamp - origin > time) break;
    const data = event.data as Record<string, unknown> | undefined;
    if (!data || (event.type !== 4 && !(event.type === 3 && data.source === 4)))
      continue;
    if (
      typeof data.width === "number" &&
      typeof data.height === "number" &&
      data.width > 0 &&
      data.height > 0
    ) {
      current = { width: data.width, height: data.height };
    }
  }
  return current;
}
export function clock(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
export function safeUrl(value: string): string {
  try {
    const url = new URL(value);
    return `${url.host}${url.pathname}`;
  } catch {
    return value.split(/[?#]/)[0] ?? "";
  }
}
export function issueText(
  finding: {
    title: string;
    what_happened: string;
    repro_steps: string[];
    suggested_issue: { title: string; body: string } | null;
  },
  url: string,
): string {
  const title = finding.suggested_issue?.title || finding.title;
  const body =
    finding.suggested_issue?.body ||
    [
      finding.what_happened,
      "",
      "Steps to reproduce",
      ...finding.repro_steps.map((step, i) => `${i + 1}. ${step}`),
    ].join("\n");
  return `${title}\n\n${body}\n\nReplay: ${url}`;
}
