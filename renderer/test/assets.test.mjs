import assert from "node:assert/strict"
import test from "node:test"
import dns from "node:dns/promises"
import { allowedAssetUrl, isPublicAddress, serveAsset } from "../assets.mjs"
import { playableEvents } from "../render.mjs"

test("renderer rejects local, reserved and mapped-private addresses", () => {
  for (const address of ["127.0.0.1", "10.0.0.1", "192.168.1.1", "169.254.169.254", "0.0.0.0", "100.64.0.1", "::1", "fc00::1", "fe80::1", "::ffff:127.0.0.1"]) {
    assert.equal(isPublicAddress(address), false, address)
  }
  assert.equal(isPublicAddress("8.8.8.8"), true)
})

test("assets require exact HTTPS origin and no credentials", () => {
  const allowed = ["https://assets.example.com"]
  assert.equal(allowedAssetUrl("https://assets.example.com/style.css", allowed), true)
  for (const url of ["http://assets.example.com/a", "https://child.assets.example.com/a", "https://assets.example.com.evil.test/a", "https://user:pass@assets.example.com/a", "https://assets.example.com:8443/a", "file:///etc/passwd", "https://127.0.0.1/a"]) {
    assert.equal(allowedAssetUrl(url, allowed), false, url)
  }
  assert.equal(allowedAssetUrl("https://assets.example.com/a", []), false)
})

test("an allowed hostname resolving to a private address is refused", async () => {
  const original = dns.lookup
  dns.lookup = async () => [{ address: "127.0.0.1", family: 4 }]
  let fulfilled = false
  try {
    const route = {
      request: () => ({ method: () => "GET", resourceType: () => "image", url: () => "https://assets.example.com/image.png" }),
      fulfill: async () => { fulfilled = true },
    }
    assert.equal(await serveAsset(route, ["https://assets.example.com"]), false)
    assert.equal(fulfilled, false)
  } finally {
    dns.lookup = original
  }
})

test("missing chunks drop increments until the next complete snapshot", () => {
  const event = (type, timestamp) => ({ type, timestamp, data: {} })
  const output = playableEvents([
    { meta: { seq: 0 }, events: [event(4, 1000), event(2, 1001), event(3, 1500)] },
    { meta: { seq: 2 }, events: [event(3, 2600), event(4, 3000), event(2, 3001)] },
  ])
  assert.deepEqual(output.events.map((row) => row.timestamp), [1000, 1001, 1500, 3000, 3001])
  assert.deepEqual(output.gaps, [{ after_seq: 0, before_seq: 2, from_ms: 1500, to_ms: 3000 }])
})

test("initial missing chunks and retries use the shared recovery clock", () => {
  const chunk = { meta: { seq: 2 }, events: [
    { type: 4, timestamp: 1000, data: {} }, { type: 2, timestamp: 1001, data: {} },
  ] }
  const output = playableEvents([chunk, structuredClone(chunk)])
  assert.equal(output.events.length, 2)
  assert.deepEqual(output.gaps, [{ after_seq: null, before_seq: 2, from_ms: 1000, to_ms: 1000 }])
  const changed = structuredClone(chunk)
  changed.events[0].timestamp += 1
  assert.throws(() => playableEvents([chunk, changed]), /Conflicting/)
})
