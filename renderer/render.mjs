// Adapted from POPJAM session replay. Copyright 2026 POPJAM. MIT.
// Replays stored session-replay chunks in headless Chromium and writes pictures
// of them (docs/prd-session-replay-agent.md §5.3).
//
//   node render.mjs <job.json>
//
// The job (written by popjam_renderer.replay) names local chunk files, the
// output directory, and what to draw:
//
//   { chunks: [path], out_dir, origin_ms, allow: [host | host/path-prefix],
//     frames: [{ id, t_ms, caption, pointer?: {x, y}, code?, nodes?: [id] }],
//     clips:  [{ id, t0_ms, t1_ms, fps, markers?: [{ code, start_ms, end_ms }] }] }
//
// `t_ms` counts from `origin_ms`, the recording's first event, so times mean the
// same thing here, in the text timeline and in a report.
//
// Keyframes: the replayer is paused at the time, which applies every event up
// to it without playing in real time; the page settles; one PNG is taken at the
// recorded viewport size plus a caption strip below the page area. Clips: the
// range plays in real time and is captured at `fps` as numbered JPEGs, which the
// caller encodes.
//
// The recorded DOM is untrusted. rrweb never runs recorded scripts (its iframe
// is sandboxed), but the page still fetches what the DOM references, so every
// request is refused unless `allow` covers it. Refusals are counted
// in the manifest printed on stdout.
import { readFileSync } from "node:fs"
import { mkdir, readFile, writeFile } from "node:fs/promises"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { gunzipSync } from "node:zlib"
import { chromium } from "playwright-core"
import { allowedAssetUrl, serveAsset } from "./assets.mjs"

// The package's `exports` map hides its dist files and package.json, so read them by path.
const REPLAYER = path.join(path.dirname(fileURLToPath(import.meta.url)), "node_modules/@rrweb/replay")
const STRIP_HEIGHT = 44
const SETTLE_MS = 250
const SETTLE_LIMIT_MS = 4000
const META = 4
const FULL_SNAPSHOT = 2

/** Events that can be replayed, and what was dropped: after a lost chunk, everything up to the next full snapshot. */
export function playableEvents(envelopes) {
  const chunks = new Map()
  for (const envelope of envelopes) {
    const previous = chunks.get(envelope.meta.seq)
    if (previous && JSON.stringify(previous.events) !== JSON.stringify(envelope.events)) throw new Error("Conflicting replay chunk sequence")
    chunks.set(envelope.meta.seq, envelope)
  }
  envelopes = [...chunks.values()].sort((a, b) => a.meta.seq - b.meta.seq)
  const origin = envelopes.reduce((min, chunk) => chunk.events.reduce((at, event) => Math.min(at, event.timestamp), min), Infinity)
  const events = []
  const gaps = []
  let previousSeq = null
  let waitingForSnapshot = true
  let lastTimestamp = null
  for (const envelope of envelopes) {
    const seq = envelope.meta.seq
    if ((previousSeq === null && seq !== 0) || (previousSeq !== null && seq !== previousSeq + 1)) {
      waitingForSnapshot = true
      gaps.push({ after_seq: previousSeq, before_seq: seq, from_ms: lastTimestamp ?? origin, to_ms: null })
    }
    previousSeq = seq
    const list = envelope.events
    for (let index = 0; index < list.length; index += 1) {
      const event = list[index]
      if (waitingForSnapshot) {
        // A full snapshot is preceded by its Meta event (page size and URL).
        const startsSnapshot =
          event.type === FULL_SNAPSHOT || (event.type === META && list[index + 1]?.type === FULL_SNAPSHOT)
        if (!startsSnapshot) continue
        waitingForSnapshot = false
        const open = gaps.at(-1)
        if (open && open.to_ms === null) open.to_ms = event.timestamp
      }
      events.push(event)
      lastTimestamp = event.timestamp
    }
  }
  return { events, gaps }
}

/**
 * Is `url` allowed to load while replaying? Only HTTPS images/styles/fonts from explicitly listed origins.
 * Requests are DNS-checked, IP-pinned and limited; redirects are refused.
 */
export function isAllowedUrl(url, allow) {
  return allowedAssetUrl(url, allow)
}

function playerPage() {
  const script = readFileSync(path.join(REPLAYER, "dist/replay.umd.min.cjs"), "utf8")
  const style = readFileSync(path.join(REPLAYER, "dist/style.min.css"), "utf8")
  return `<!doctype html><html><head><meta charset="utf-8"><style>${style}
    html, body { margin: 0; background: #101014; }
    #stage { position: relative; display: inline-block; overflow: hidden; background: #fff; vertical-align: top; }
    .replayer-wrapper { position: relative; transform-origin: top left; }
    .replayer-wrapper > iframe { border: 0; display: block; }
    #ring { position: absolute; width: 36px; height: 36px; margin: -18px 0 0 -18px; border-radius: 50%;
      border: 3px solid #ff2d6f; box-shadow: 0 0 0 2px #fff; pointer-events: none; display: none; z-index: 10; }
    #badge { position: absolute; top: 10px; right: 10px; padding: 6px 12px; background: #000; color: #ffe600;
      font: 700 26px/1 "DejaVu Sans Mono", "Liberation Mono", monospace; letter-spacing: 3px; display: none; z-index: 11; }
    #strip { height: ${STRIP_HEIGHT}px; box-sizing: border-box; padding: 0 14px; display: flex; align-items: center;
      justify-content: space-between; gap: 16px; background: #101014; color: #f4f4f5;
      font: 15px/1 "DejaVu Sans Mono", "Liberation Mono", monospace; white-space: nowrap; overflow: hidden; }
    #caption { overflow: hidden; text-overflow: ellipsis; }
    #code { color: #ffe600; font-weight: 700; letter-spacing: 3px; }
  </style></head><body>
    <div id="stage"><div id="ring"></div><div id="badge"></div></div>
    <div id="strip"><span id="caption"></span><span id="code"></span></div>
    <script>${script}</script>
  </body></html>`
}

async function settle(page, pending) {
  const deadline = Date.now() + SETTLE_LIMIT_MS
  await page.waitForTimeout(SETTLE_MS)
  while (pending.size > 0 && Date.now() < deadline) await page.waitForTimeout(50)
  await page
    .evaluate(async () => {
      const frame = document.querySelector(".replayer-wrapper > iframe")
      await frame?.contentDocument?.fonts?.ready
    })
    .catch(() => undefined)
}

/**
 * Paused, the replayer freezes CSS animations where they are (rrweb's `pauseAnimation`), and a node it has
 * just inserted is at its first keyframe. An entrance such as `animate-in fade-in-0` starts at opacity 0, so
 * cards, dialogs and menus came out invisible. Finite animations and transitions jump to their end, which is
 * what a person saw a moment later; infinite ones (spinners, pulses) stay as they are.
 */
async function finishAnimations(page) {
  await page
    .evaluate(() => {
      const doc = document.querySelector(".replayer-wrapper > iframe")?.contentDocument
      for (const animation of doc?.getAnimations?.() ?? []) {
        if (animation.effect?.getComputedTiming().endTime === Infinity) continue
        try {
          animation.finish()
        } catch {
          // An animation that cannot finish (playback rate 0) keeps its state.
        }
      }
    })
    .catch(() => undefined)
}

/** The replay iframe's current size, with the strip and the browser viewport fitted to it. */
async function fitToRecording(page) {
  const size = await page.evaluate(() => {
    const frame = document.querySelector(".replayer-wrapper > iframe")
    const width = Math.min(4096, Math.max(1, Number(frame?.getAttribute("width")) || 1280))
    const height = Math.min(4096, Math.max(1, Number(frame?.getAttribute("height")) || 800))
    const stage = document.getElementById("stage")
    stage.style.width = `${width}px`
    stage.style.height = `${height}px`
    document.getElementById("strip").style.width = `${width}px`
    return { width, height }
  })
  const wanted = { width: size.width, height: size.height + STRIP_HEIGHT }
  const current = page.viewportSize()
  if (!current || current.width !== wanted.width || current.height !== wanted.height) await page.setViewportSize(wanted)
  return size
}

async function main() {
  const job = JSON.parse(await readFile(process.argv[2], "utf8"))
  const envelopes = []
  for (const file of job.chunks) envelopes.push(JSON.parse(gunzipSync(await readFile(file))))
  envelopes.sort((a, b) => a.meta.seq - b.meta.seq)
  const { events, gaps } = playableEvents(envelopes)
  const origin = job.origin_ms
  const manifest = {
    replayer: JSON.parse(readFileSync(path.join(REPLAYER, "package.json"), "utf8")).version,
    event_count: events.length,
    gaps: gaps.map((gap) => ({
      after_seq: gap.after_seq,
      before_seq: gap.before_seq,
      from_ms: gap.from_ms === null ? null : gap.from_ms - origin,
      to_ms: gap.to_ms === null ? null : gap.to_ms - origin,
    })),
    playable_from_ms: events.length ? events[0].timestamp - origin : null,
    playable_to_ms: events.length ? events.at(-1).timestamp - origin : null,
    frames: [],
    clips: [],
    skipped: [],
    blocked_requests: 0,
    blocked_hosts: {},
    failed_requests: 0,
  }
  if (events.length < 2) {
    for (const frame of job.frames ?? []) manifest.skipped.push({ id: frame.id, reason: "no playable events" })
    for (const clip of job.clips ?? []) manifest.skipped.push({ id: clip.id, reason: "no playable events" })
    console.log(JSON.stringify(manifest))
    return
  }
  const base = events[0].timestamp
  const end = events.at(-1).timestamp
  const unplayable = (absolute) =>
    absolute < base ||
    absolute > end + 1000 ||
    gaps.some((gap) => gap.from_ms !== null && absolute > gap.from_ms && absolute < (gap.to_ms ?? Infinity))

  await mkdir(job.out_dir, { recursive: true })
  const browser = await chromium.launch({
    executablePath: process.env.REPLAY_CHROMIUM || undefined,
    chromiumSandbox: true,
    args: ["--disable-background-networking", "--disable-component-update", "--no-default-browser-check"],
  })
  try {
    const context = await browser.newContext({
      viewport: { width: 1280, height: 800 + STRIP_HEIGHT },
      deviceScaleFactor: 1,
      serviceWorkers: "block",
      javaScriptEnabled: true,
    })
    const pending = new Set()
    const allow = job.allow ?? []
    let assetRequests = 0
    await context.routeWebSocket("**/*", (socket) => socket.close())
    await context.route("**/*", async (route) => {
      const url = route.request().url()
      if (assetRequests++ < 50 && await serveAsset(route, allow)) return
      manifest.blocked_requests += 1
      let host = "invalid"
      try {
        host = new URL(url).hostname || new URL(url).protocol
      } catch {
        // keep "invalid"
      }
      manifest.blocked_hosts[host] = (manifest.blocked_hosts[host] ?? 0) + 1
      return route.abort("blockedbyclient")
    })
    const page = await context.newPage()
    // Popups have no place in a replay.
    context.on("page", (opened) => void opened.close().catch(() => undefined))
    page.on("request", (request) => pending.add(request))
    page.on("requestfinished", (request) => pending.delete(request))
    page.on("requestfailed", (request) => {
      pending.delete(request)
      if (request.failure()?.errorText !== "net::ERR_BLOCKED_BY_CLIENT") manifest.failed_requests += 1
    })
    await page.setContent(playerPage())
    await page.evaluate((list) => {
      window.__events = list
      window.__player = new rrwebReplay.Replayer(list, {
        root: document.getElementById("stage"),
        skipInactive: false,
        showWarning: false,
        showDebug: false,
        mouseTail: false,
        triggerFocus: false,
        UNSAFE_replayCanvas: false,
        speed: 1,
      })
    }, events)
    const sandbox = await page.evaluate(() => {
      const frame = document.querySelector(".replayer-wrapper > iframe")
      return frame?.hasAttribute("sandbox") ? [...frame.sandbox] : null
    })
    if (sandbox === null || sandbox.includes("allow-scripts")) throw new Error("Unsafe replay iframe sandbox")
    manifest.sandbox_tokens = sandbox

    for (const frame of job.frames ?? []) {
      const absolute = origin + frame.t_ms
      if (unplayable(absolute)) {
        manifest.skipped.push({ id: frame.id, reason: "inside a gap or outside the recording" })
        continue
      }
      await page.evaluate(
        ({ offset, caption, code, pointer }) => {
          window.__player.pause(offset)
          document.getElementById("caption").textContent = caption ?? ""
          document.getElementById("code").textContent = code ?? ""
          document.getElementById("badge").style.display = "none"
          const ring = document.getElementById("ring")
          if (pointer) {
            ring.style.left = `${pointer.x}px`
            ring.style.top = `${pointer.y}px`
            ring.style.display = "block"
          } else {
            ring.style.display = "none"
          }
        },
        { offset: Math.max(0, absolute - base), caption: frame.caption, code: frame.code, pointer: frame.pointer },
      )
      const size = await fitToRecording(page)
      await settle(page, pending)
      // Before measuring nodes too: an entrance's transform changes their boxes.
      await finishAnimations(page)
      const nodes = await page.evaluate(
        ({ ids, viewport }) => {
          const mirror = window.__player.getMirror()
          const result = {}
          for (const id of ids) {
            const node = mirror.getNode(id)
            if (!node || typeof node.getBoundingClientRect !== "function") continue
            const box = node.getBoundingClientRect()
            const visibleWidth = Math.min(box.right, viewport.width) - Math.max(box.left, 0)
            const visibleHeight = Math.min(box.bottom, viewport.height) - Math.max(box.top, 0)
            const area = box.width * box.height
            // What actually paints at the element's centre: an ancestor that clips
            // (overflow hidden) leaves the box inside the viewport but invisible.
            const cx = box.left + box.width / 2
            const cy = box.top + box.height / 2
            const hit = node.ownerDocument.elementFromPoint(cx, cy)
            result[id] = {
              x: Math.round(box.left),
              y: Math.round(box.top),
              width: Math.round(box.width),
              height: Math.round(box.height),
              visible_fraction:
                area > 0 && visibleWidth > 0 && visibleHeight > 0
                  ? Math.round(((visibleWidth * visibleHeight) / area) * 100) / 100
                  : 0,
              hit: Boolean(hit && (hit === node || node.contains(hit))),
            }
          }
          return result
        },
        { ids: frame.nodes ?? [], viewport: size },
      )
      const file = `frame-${frame.id}.png`
      await page.screenshot({
        path: path.join(job.out_dir, file),
        clip: { x: 0, y: 0, width: size.width, height: size.height + STRIP_HEIGHT },
      })
      manifest.frames.push({
        id: frame.id,
        t_ms: frame.t_ms,
        file,
        width: size.width,
        height: size.height + STRIP_HEIGHT,
        page_height: size.height,
        nodes,
      })
    }

    for (const clip of job.clips ?? []) {
      const start = origin + clip.t0_ms
      const stop = origin + clip.t1_ms
      if (unplayable(start) || unplayable(Math.min(stop, end))) {
        manifest.skipped.push({ id: clip.id, reason: "inside a gap or outside the recording" })
        continue
      }
      const fps = clip.fps ?? 5
      const interval = 1000 / fps
      const total = Math.max(1, Math.round((clip.t1_ms - clip.t0_ms) / interval))
      const dir = path.join(job.out_dir, `clip-${clip.id}`)
      await mkdir(dir, { recursive: true })
      await page.evaluate(
        ({ offset }) => {
          document.getElementById("ring").style.display = "none"
          document.getElementById("code").textContent = ""
          window.__player.setConfig({ mouseTail: { duration: 600, strokeStyle: "#ff2d6f" } })
          window.__player.pause(offset)
        },
        { offset: Math.max(0, start - base) },
      )
      const size = await fitToRecording(page)
      await settle(page, pending)
      // What was already on screen at the start shows as it was; entrances during the clip play in real time.
      await finishAnimations(page)
      await page.evaluate(({ offset }) => window.__player.play(offset), { offset: Math.max(0, start - base) })
      const began = Date.now()
      for (let index = 0; index < total; index += 1) {
        const due = began + index * interval
        const wait = due - Date.now()
        if (wait > 0) await page.waitForTimeout(wait)
        const at = clip.t0_ms + index * interval
        const marker = (clip.markers ?? []).find((item) => at >= item.start_ms && at < item.end_ms)
        await page.evaluate(
          ({ caption, code }) => {
            document.getElementById("caption").textContent = caption
            const badge = document.getElementById("badge")
            badge.textContent = code ?? ""
            badge.style.display = code ? "block" : "none"
          },
          { caption: `t=${clock(at)}  clip ${clock(clip.t0_ms)} to ${clock(clip.t1_ms)}`, code: marker?.code ?? null },
        )
        await page.screenshot({
          path: path.join(dir, `${String(index + 1).padStart(6, "0")}.jpg`),
          type: "jpeg",
          quality: 82,
          clip: { x: 0, y: 0, width: size.width, height: size.height + STRIP_HEIGHT },
        })
      }
      await page.evaluate(() => {
        window.__player.pause()
        window.__player.setConfig({ mouseTail: false })
        document.getElementById("badge").style.display = "none"
      })
      manifest.clips.push({
        id: clip.id,
        t0_ms: clip.t0_ms,
        t1_ms: clip.t1_ms,
        fps,
        dir: `clip-${clip.id}`,
        frame_count: total,
        width: size.width,
        height: size.height + STRIP_HEIGHT,
      })
    }
    await context.close()
  } finally {
    await browser.close()
  }
  await writeFile(path.join(job.out_dir, "render.json"), JSON.stringify(manifest))
  console.log(JSON.stringify(manifest))
}

function clock(ms) {
  const seconds = Math.max(0, Math.floor(ms / 1000))
  return `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await main()
}
