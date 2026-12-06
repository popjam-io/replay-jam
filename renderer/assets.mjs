// Fetch explicitly allowed replay assets without exposing the renderer network.
import dns from "node:dns/promises"
import https from "node:https"
import ipaddr from "ipaddr.js"

const MAX_ASSET_BYTES = 4 * 1024 * 1024
const RESOURCE_TYPES = new Set(["image", "stylesheet", "font"])

export function isPublicAddress(address) {
  try {
    return ipaddr.process(address).range() === "unicast"
  } catch {
    return false
  }
}

export function allowedAssetUrl(value, origins) {
  try {
    const url = new URL(value)
    if (url.protocol !== "https:" || url.username || url.password || (url.port && url.port !== "443")) return false
    if (url.hostname === "localhost" || url.hostname.endsWith(".localhost")) return false
    const numeric = url.hostname.replace(/^\[|\]$/g, "")
    if (ipaddr.isValid(numeric) && !isPublicAddress(numeric)) return false
    return origins.some((origin) => {
      try {
        const allowed = new URL(origin)
        return allowed.protocol === "https:" && allowed.origin === url.origin &&
          !allowed.username && !allowed.password && (allowed.pathname === "/" || allowed.pathname === "")
      } catch {
        return false
      }
    })
  } catch {
    return false
  }
}

async function fetchPinned(url) {
  const hostname = url.hostname.replace(/^\[|\]$/g, "")
  const addresses = await dns.lookup(hostname, { all: true })
  if (!addresses.length || addresses.some((entry) => !isPublicAddress(entry.address))) throw new Error("Private asset address")
  const address = addresses[0]
  // Pin the validated address in the TCP connection. A later DNS answer cannot
  // redirect this request into the private network. Keep the original TLS name.
  return new Promise((resolve, reject) => {
    const request = https.get(url, {
      lookup: (_host, options, callback) => {
        if (typeof options === "object" && options.all) callback(null, [address])
        else callback(null, address.address, address.family)
      },
      timeout: 5000,
      headers: { "User-Agent": "ReplayJamRenderer/0.1", Accept: "image/*,text/css,font/*,application/font-woff,*/*;q=0.1" },
    }, (response) => {
      if (response.statusCode !== 200) {
        response.resume()
        reject(new Error("Asset response rejected"))
        return
      }
      const chunks = []
      let size = 0
      response.on("data", (chunk) => {
        size += chunk.length
        if (size > MAX_ASSET_BYTES) request.destroy(new Error("Asset too large"))
        else chunks.push(chunk)
      })
      response.on("error", reject)
      response.on("end", () => resolve({
        status: 200,
        contentType: String(response.headers["content-type"] || "application/octet-stream"),
        body: Buffer.concat(chunks),
        headers: { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
      }))
    })
    request.on("timeout", () => request.destroy(new Error("Asset timed out")))
    request.on("error", reject)
  })
}

export async function serveAsset(route, origins) {
  const request = route.request()
  if (request.method() !== "GET" || !RESOURCE_TYPES.has(request.resourceType()) || !allowedAssetUrl(request.url(), origins)) return false
  try {
    const response = await fetchPinned(new URL(request.url()))
    await route.fulfill(response)
    return true
  } catch {
    return false
  }
}
