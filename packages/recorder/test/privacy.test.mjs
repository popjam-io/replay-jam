import assert from 'node:assert/strict'
import test from 'node:test'
import { cleanUrl, sanitizeEvent, sanitizeCss } from '../src/privacy.ts'

test('credentials, query strings and fragments never leave in event URLs', () => {
  assert.equal(cleanUrl('https://person:secret@example.com/account?token=private#email', 'https://app.test'), 'https://example.com/account')
  assert.equal(cleanUrl('javascript:alert(1)', 'https://app.test'), '')
  assert.equal(cleanUrl('data:text/html,secret', 'https://app.test'), '')
})

test('snapshot and mutation attribute payloads are redacted without changing the source', () => {
  const original = {type:2,timestamp:100,data:{node:{attributes:{value:'private', 'data-user-email':'a@b.test', onclick:'send()',title:'Alice Smith',href:'/profile?token=private',style:'background:url("https://cdn.test/a.png?secret=x")'},childNodes:[]}}}
  const safe = sanitizeEvent(original, 'https://app.test/', true)
  assert.equal(safe.data.node.attributes.title, '***** *****')
  assert.equal(safe.data.node.attributes.href, 'https://app.test/profile')
  assert.equal(safe.data.node.attributes.style, 'background:url("https://cdn.test/a.png")')
  assert.equal('value' in safe.data.node.attributes, false)
  assert.equal('data-user-email' in safe.data.node.attributes, false)
  assert.equal('onclick' in safe.data.node.attributes, false)
  assert.equal(original.data.node.attributes.value, 'private')
})

test('navigation metadata is sanitized too', () => {
  const safe = sanitizeEvent({type:4,timestamp:1,data:{href:'https://app.test/?email=private#secret'}}, 'https://app.test', false)
  assert.equal(safe.data.href,'https://app.test/')
})

test('CSS generated text is removed without discarding layout or following declarations', () => {
  const css = String.raw`.name::before{content: "Private; } name";color:red}.name::after{c\6f ntent:'Secret\\name';display:block}`
  assert.equal(sanitizeCss(css, 'https://app.test/', true), '.name::before{content:none;color:red}.name::after{c\\6f ntent:none;display:block}')
  assert.equal(sanitizeCss(css, 'https://app.test/', false), css)
  assert.equal(sanitizeCss('@import "https://cdn.test/style.css?secret=hidden#token";', 'https://app.test/', true), '@import "https://cdn.test/style.css";')
})

test('incremental stylesheet, style declaration and mutation paths remove generated text', () => {
  for (const data of [
    {adds:[{rule:'.name::before{content:"CSS-PRIVATE"}'}]},
    {set:{property:'content',value:'"CSS-PRIVATE"',priority:'important'}},
    {attributes:[{attributes:{style:{content:['"CSS-PRIVATE"','important'],color:'red'}}}]},
  ]) {
    const safe=sanitizeEvent({type:3,timestamp:1,data},'https://app.test',true)
    assert.ok(!JSON.stringify(safe).includes('CSS-PRIVATE'))
    assert.ok(JSON.stringify(safe).includes('none'))
  }
})

test('CSS variables and style-map URLs are redacted across snapshot and mutation forms', () => {
  assert.equal(sanitizeCss('.name{--label:"Private Person";--color:#fff;color:var(--color)}', 'https://app.test/', true), '.name{--label:"******* ******";--color:#fff;color:var(--color)}')
  for (const data of [
    {set:{property:'background-image',value:'url(/asset.png?token=PRIVATE#fragment)'}},
    {set:{property:'--name',value:'"PRIVATE"'}},
    {attributes:[{attributes:{style:{backgroundImage:['url(/asset.png?token=PRIVATE)',''], '--name':'"PRIVATE"'}}}]},
  ]) {
    const safe = sanitizeEvent({type:3,timestamp:1,data}, 'https://app.test/', true)
    assert.ok(!JSON.stringify(safe).includes('PRIVATE'))
  }
})
