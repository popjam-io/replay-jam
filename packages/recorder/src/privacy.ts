export type ReplayEvent = { type: number; timestamp: number; data: Record<string, unknown> }

export function cleanUrl(value: string, base: string): string {
  try {
    const url = new URL(value, base)
    if (!['http:', 'https:'].includes(url.protocol)) return ''
    url.username = ''
    url.password = ''
    url.search = ''
    url.hash = ''
    return url.href
  } catch { return '' }
}

const urlAttributes = new Set(['href', 'src', 'action', 'poster', 'xlink:href'])
const textAttributes = new Set(['title', 'alt', 'placeholder', 'aria-label', 'aria-description', 'aria-valuetext', 'aria-roledescription'])
const mask = (text: string) => text.replace(/\S/g, '*')

const decodeCss = (text: string) => text.replace(/\\([0-9a-f]{1,6}\s?|[^\r\n\f])/gi, (_all, escape: string) => {
  const hex = escape.trim()
  return /^[0-9a-f]{1,6}$/i.test(hex) ? String.fromCodePoint(Math.min(parseInt(hex, 16), 0x10ffff) || 0xfffd) : escape
})
const maskCssStrings = (text: string) => text.replace(/"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/g, (value) => value[0] + mask(decodeCss(value.slice(1, -1))) + value.at(-1))

/** CSS-generated text bypasses DOM text masking. Preserve rules, remove their content values. */
export function sanitizeCss(text: string, base: string, maskText: boolean): string {
  let result = text
  if (maskText) {
    const property = /(^|[;{])(\s*(?:(?:\/\*[\s\S]*?\*\/)\s*)*)((?:\\[a-f0-9]{1,6}\s?|\\[^\r\n\f]|[-\w])+)\s*:/gi
    const replacements: {start: number; end: number; value: string}[] = []
    let match: RegExpExecArray | null
    while ((match = property.exec(text))) {
      const name = decodeCss(match[3]!).toLowerCase()
      if (name !== 'content' && !name.startsWith('--')) continue
      const start = property.lastIndex
      let end = start, depth = 0, quote = ''
      for (; end < text.length; end++) {
        const character = text[end]!
        if (character === '\\') { end++; continue }
        if (quote) { if (character === quote) quote = ''; continue }
        if (character === '"' || character === "'") { quote = character; continue }
        if (character === '/' && text[end + 1] === '*') {
          const close = text.indexOf('*/', end + 2)
          end = close < 0 ? text.length : close + 1
          continue
        }
        if (character === '(' || character === '[') depth++
        if (character === ')' || character === ']') depth = Math.max(0, depth - 1)
        if (!depth && (character === ';' || character === '}')) break
      }
      replacements.push({start, end, value: name === 'content' ? 'none' : maskCssStrings(text.slice(start, end))})
      property.lastIndex = end
    }
    for (const {start, end, value} of replacements.reverse()) result = result.slice(0, start) + value + result.slice(end)
  }
  return result.replace(/url\(\s*(['"]?)(.*?)\1\s*\)/gi, (_all, _quote, url: string) => {
    const safe = cleanUrl(decodeCss(url), base)
    return safe ? `url("${safe}")` : 'none'
  }).replace(/(@import\s+)(['"])(.*?)\2/gi, (_all, prefix, _quote, url: string) => `${prefix}"${cleanUrl(decodeCss(url), base)}"`)
}

function sanitizeDeclaration(name: string, value: string, base: string, maskText: boolean): string {
  const property = decodeCss(name).toLowerCase()
  if (maskText && property === 'content') return 'none'
  const text = maskText && property.startsWith('--') ? maskCssStrings(value) : value
  return sanitizeCss(text, base, false)
}

/** Redact DOM attributes and URLs beyond rrweb's text/input masking. */
export function sanitizeEvent(event: ReplayEvent, base: string, maskText: boolean): ReplayEvent {
  function walk(value: unknown, key = ''): unknown {
    if (Array.isArray(value)) return value.map((item) => walk(item, key))
    if (!value || typeof value !== 'object') return value
    const source = value as Record<string, unknown>
    const result: Record<string, unknown> = {}
    // rrweb CSSStyleDeclaration changes use {property, value}, outside snapshot attributes.
    if (typeof source.property === 'string' && typeof source.value === 'string') {
      return {...source, value: sanitizeDeclaration(source.property, source.value, base, maskText)}
    }
    for (const [name, item] of Object.entries(source)) {
      if (key === 'style' && (typeof item === 'string' || Array.isArray(item))) {
        result[name] = Array.isArray(item) ? [sanitizeDeclaration(name, String(item[0]), base, maskText), item[1]] : sanitizeDeclaration(name, item, base, maskText)
        continue
      }
      if (key === 'attributes') {
        // Avoid hidden values and app-specific data identifiers in snapshots.
        if (name.startsWith('data-') || name.startsWith('on') || ['value', 'srcdoc', 'srcset'].includes(name)) continue
        if (typeof item === 'string' && urlAttributes.has(name)) {
          result[name] = cleanUrl(item, base)
          continue
        }
        if (typeof item === 'string' && textAttributes.has(name) && maskText) {
          result[name] = mask(item)
          continue
        }
      }
      if (typeof item === 'string' && ['href', 'url'].includes(name)) {
        result[name] = cleanUrl(item, base)
      } else if (typeof item === 'string' && ['_cssText', 'style', 'textContent', 'rule', 'cssText'].includes(name)) {
        result[name] = sanitizeCss(item, base, maskText)
      } else result[name] = walk(item, name)
    }
    return result
  }
  return walk(event) as ReplayEvent
}
