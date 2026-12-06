import { record } from '@rrweb/record'
import { cleanUrl, sanitizeEvent, type ReplayEvent } from './privacy'

export { cleanUrl, sanitizeEvent } from './privacy'

export interface ReplayOptions {
  endpoint: string
  projectKey: string
  maskAllText?: boolean
  maskAllInputs?: boolean
  blockSelector?: string
  flushIntervalMs?: number
  captureNetwork?: boolean
  onError?: (error: Error) => void
}

export interface ReplayHandle {
  readonly sessionId: string
  flush(): Promise<void>
  stop(): Promise<void>
}

type Packet = { seq: number; body: string }
const MAX_PACKET_BYTES = 900_000
const MAX_PENDING_PACKETS = 8
const MAX_SESSION_MS = 2 * 60 * 60 * 1000
let active: ReplayHandle | null = null

/** Start after the site's consent decision. Calling stop halts all capture. */
export function startReplay(options: ReplayOptions): ReplayHandle {
  if (typeof window === 'undefined') throw new Error('Replay Jam runs in a browser.')
  if (active) throw new Error('Replay Jam is already recording this page.')
  const endpointUrl = new URL(options.endpoint)
  if (endpointUrl.protocol !== 'https:' && !(endpointUrl.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(endpointUrl.hostname))) {
    throw new Error('Use HTTPS for the collector, or HTTP on localhost during development.')
  }
  if (!options.projectKey) throw new Error('A project capture key is required.')
  const endpoint = endpointUrl.href.replace(/\/$/, '')
  const sessionId = crypto.randomUUID()
  const maskText = options.maskAllText !== false
  const initialUrl = cleanUrl(location.href, location.href)
  const originalFetch = window.fetch
  const send = originalFetch.bind(window)
  const originalPush = history.pushState
  const originalReplace = history.replaceState
  let events: ReplayEvent[] = []
  const packets: Packet[] = []
  let seq = 0
  let stopped = false
  let pumping: Promise<void> | null = null
  let stopRecord: (() => void) | undefined
  let timer: ReturnType<typeof setInterval> | undefined
  let limitTimer: ReturnType<typeof setTimeout> | undefined
  let fetchWrapper: typeof window.fetch | undefined
  let pushWrapper: typeof history.pushState | undefined
  let replaceWrapper: typeof history.replaceState | undefined
  const fail = (error: unknown) => options.onError?.(error instanceof Error ? error : new Error(String(error)))

  const custom = (tag: string, payload: Record<string, unknown>) => {
    if (!stopped) record.addCustomEvent(tag, payload)
  }

  function haltCapture() {
    if (stopped) return
    stopped = true
    stopRecord?.()
    if (timer) clearInterval(timer)
    if (limitTimer) clearTimeout(limitTimer)
    window.removeEventListener('pagehide', pagehide)
    window.removeEventListener('popstate', navigation)
    if (window.fetch === fetchWrapper) window.fetch = originalFetch
    if (history.pushState === pushWrapper) history.pushState = originalPush
    if (history.replaceState === replaceWrapper) history.replaceState = originalReplace
    active = null
  }

  function enqueue() {
    if (!events.length) return
    if (packets.length >= MAX_PENDING_PACKETS) {
      haltCapture()
      throw new Error('Replay upload queue is full. Recording stopped to preserve playback integrity.')
    }
    const batch = events
    const body = JSON.stringify({
      version: 1,
      meta: {seq, firstTimestamp: batch[0]!.timestamp, lastTimestamp: batch.at(-1)!.timestamp,
        eventCount: batch.length, url: initialUrl, title: new URL(initialUrl).pathname,
        viewport: {width: innerWidth, height: innerHeight}},
      events: batch,
    })
    if (new TextEncoder().encode(body).length > MAX_PACKET_BYTES) {
      haltCapture()
      throw new Error('Replay snapshot exceeds the upload limit. Block large page regions and start a new session.')
    }
    packets.push({seq, body})
    seq += 1
    events = []
  }

  async function flush(): Promise<void> {
    enqueue()
    if (pumping) return pumping
    pumping = (async () => {
      while (packets.length) {
        const packet = packets[0]!
        const response = await send(`${endpoint}/api/capture/${sessionId}?seq=${packet.seq}`, {
          method: 'POST', credentials: 'omit',
          headers: {'Content-Type': 'application/json', 'X-Replay-Key': options.projectKey},
          body: packet.body, signal: AbortSignal.timeout(15_000),
          keepalive: new TextEncoder().encode(packet.body).length < 60_000,
        })
        if (!response.ok) {
          if (response.status < 500 && ![408, 425, 429].includes(response.status)) haltCapture()
          throw new Error(`Replay upload failed (${response.status}).`)
        }
        packets.shift()
      }
    })().finally(() => { pumping = null })
    return pumping
  }

  function pagehide() { void flush().catch(fail) }
  function navigation() { custom('logfire.navigation', {url: cleanUrl(location.href, initialUrl), kind: 'push'}) }

  try {
    stopRecord = record({
      emit(raw) {
        const event = sanitizeEvent(raw as ReplayEvent, location.href, maskText)
        events.push(event)
        if (events.length >= 1000) void flush().catch(fail)
      },
      maskAllInputs: options.maskAllInputs !== false,
      maskTextSelector: maskText ? '*' : '[data-replay-mask]',
      maskTextFn: (text) => text.replace(/\S/g, '*'),
      maskInputFn: (text) => '*'.repeat(text.length),
      blockSelector: `${options.blockSelector ?? '[data-replay-block]'},iframe,canvas,video${maskText ? ',img' : ''}`,
      recordCanvas: false,
      inlineImages: false,
      collectFonts: false,
      inlineStylesheet: true,
      slimDOMOptions: 'all',
      recordCrossOriginIframes: false,
      sampling: {mousemove: 100, scroll: 250, input: 'last'},
      checkoutEveryNms: 60_000,
    })
    if (!stopRecord) throw new Error('The recorder could not start on this document.')

    if (options.captureNetwork !== false) {
      fetchWrapper = async function (...args: Parameters<typeof fetch>) {
        const started = performance.now()
        const request = args[0]
        const url = cleanUrl(request instanceof Request ? request.url : String(request), location.href)
        const method = args[1]?.method ?? (request instanceof Request ? request.method : 'GET')
        try {
          const response = await originalFetch.apply(window, args)
          const durationMs = Math.round(performance.now() - started)
          if (response.status >= 400 || durationMs >= 1000) custom('logfire.network', {url,method,status:response.status,durationMs,failed:!response.ok})
          return response
        } catch (error) {
          custom('logfire.network', {url,method,status:0,durationMs:Math.round(performance.now()-started),failed:true})
          throw error
        }
      }
      window.fetch = fetchWrapper
    }
    pushWrapper = function (...args: Parameters<typeof history.pushState>) { originalPush.apply(history, args); navigation() }
    replaceWrapper = function (...args: Parameters<typeof history.replaceState>) { originalReplace.apply(history, args); navigation() }
    history.pushState = pushWrapper
    history.replaceState = replaceWrapper
    window.addEventListener('popstate', navigation)
    window.addEventListener('pagehide', pagehide)
    timer = setInterval(() => { void flush().catch(fail) }, Math.max(1000, options.flushIntervalMs ?? 5000))
    limitTimer = setTimeout(() => { haltCapture(); void flush().catch(fail) }, MAX_SESSION_MS)
  } catch (error) {
    haltCapture()
    throw error
  }

  active = {sessionId, flush, async stop() { haltCapture(); await flush() }}
  return active
}
