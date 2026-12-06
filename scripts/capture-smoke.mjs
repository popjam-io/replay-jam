import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createServer } from 'node:http'
import { mkdtemp, rm } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { randomBytes } from 'node:crypto'
import { chromium } from '../renderer/node_modules/playwright-core/index.mjs'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const temporary = await mkdtemp(path.join(os.tmpdir(), 'replay-jam-capture-'))
const token = randomBytes(24).toString('hex')
const api = 'http://127.0.0.1:8137'
const origin = 'http://127.0.0.1:8138'
const liveReview = process.env.REPLAY_JAM_SMOKE_ANALYZE === '1'
let captureKey = ''
let output = ''
const server = createServer((request, response) => {
  if (request.url === '/save') {
    response.writeHead(500, {'Content-Type':'application/json'})
    response.end('{"error":"fixture failure"}')
    return
  }
  response.writeHead(200, {'Content-Type':'text/html'})
  response.end(`<!doctype html><html><head><title>Fixture secret title</title><style>body{font:18px sans-serif;padding:40px}button{padding:16px}input{display:block;margin:20px 0}h1::after{content:'CSS-SECRET-482'}h1{--label:'VARIABLE-SECRET-48'}h1::before{content:var(--label)}</style></head>
<body><h1>Account settings</h1><p>Customer private name</p><section data-replay-block>BLOCKED-SECRET-482</section><input aria-label="Account name" placeholder="Name"><button id="save">Save settings</button><div id="status"></div>
<script src="${api}/recorder.js" data-project-key="${captureKey}"></script>
<script>document.getElementById('save').onclick=async()=>{await fetch('/save',{method:'POST',body:'request-body-secret'})};</script></body></html>`)
})
const processHandle = spawn(path.join(root,'.venv/bin/python'),['-m','uvicorn','replay_jam.app:app','--host','127.0.0.1','--port','8137'],{
  cwd:root,env:{...process.env,REPLAY_JAM_DATA_DIR:temporary,REPLAY_JAM_ADMIN_TOKEN:token,
    REPLAY_JAM_PUBLIC_URL:api,REPLAY_JAM_WORKER_ENABLED:String(liveReview),REPLAY_JAM_SEED_DEMO:'false',
    REPLAY_JAM_REVIEW_MAX_ATTEMPTS:'1',
    ...(!liveReview ? {GOOGLE_API_KEY:'',GEMINI_API_KEY:'',PYDANTIC_AI_GATEWAY_API_KEY:''} : {})},
  stdio:['ignore','pipe','pipe'],
})
processHandle.stdout.on('data',chunk=>{output+=chunk})
processHandle.stderr.on('data',chunk=>{output+=chunk})
let browser

async function request(url, options={}) {
  const response = await fetch(api+url,{...options,headers:{Authorization:`Bearer ${token}`,'Content-Type':'application/json',...options.headers}})
  if (!response.ok) throw new Error(`${url}: ${response.status} ${await response.text()}`)
  return response.status===204?null:response.json()
}

try {
  for (let attempt=0;attempt<80;attempt++) {
    try { if ((await fetch(api+'/api/health')).ok) break } catch {}
    if (attempt===79) throw new Error('API did not start: '+output)
    await new Promise(resolve=>setTimeout(resolve,250))
  }
  assert.equal((await fetch(api+'/api/sessions')).status,401,'private recordings must require auth')
  await request('/api/config',{method:'PATCH',body:JSON.stringify({allowed_origins:[origin]})})
  captureKey=(await request('/api/config')).project.capture_key
  await new Promise(resolve=>server.listen(8138,'127.0.0.1',resolve))
  browser=await chromium.launch({headless:true})
  const page=await browser.newPage()
  const errors=[]
  page.on('pageerror',error=>errors.push(error.message))
  await page.goto(origin+'/?access_token=URL-SECRET-927#PRIVATE-FRAGMENT')
  await page.waitForFunction(()=>window.ReplayJam?.sessionId)
  await page.getByRole('textbox').fill('INPUT-SECRET-184')
  await page.evaluate(()=>{ document.body.style.backgroundImage='url(/asset.png?token=STYLE-MUTATION-SECRET-19)' })
  await page.getByRole('button',{name:'Save settings'}).click()
  await page.waitForTimeout(500)
  const id=await page.evaluate(async()=>{
    const handle=window.ReplayJam
    await handle.flush()
    await handle.stop()
    return handle.sessionId
  })
  const received=await request(`/api/sessions/${id}/events`)
  const serialized=JSON.stringify(received)
  for (const secret of ['Customer private name','BLOCKED-SECRET-482','INPUT-SECRET-184','URL-SECRET-927','PRIVATE-FRAGMENT','request-body-secret','Fixture secret title','CSS-SECRET-482','VARIABLE-SECRET-48','STYLE-MUTATION-SECRET-19']) {
    assert.ok(!serialized.includes(secret),`capture leaked ${secret}`)
  }
  assert.ok(received.events.some(event=>event.type===2),'full DOM snapshot received')
  assert.ok(received.events.some(event=>event.type===5&&event.data.tag==='logfire.network'&&event.data.payload.status===500),'failed request recorded without bodies')
  assert.deepEqual(errors,[],'recorder must not break host page')
  await request(`/api/sessions/${id}/finish`,{method:'POST'})
  const detail=await request(`/api/sessions/${id}`)
  assert.equal(detail.status,'ready')
  assert.ok(detail.event_count>5)
  assert.ok(detail.timeline.length>0)
  let review = null
  if (liveReview) {
    await request(`/api/sessions/${id}/analyze`,{method:'POST'})
    for (let attempt=0;attempt<210;attempt++) {
      const current=await request(`/api/sessions/${id}`)
      if (current.status==='failed') throw new Error(`Live review failed: ${current.error || current.job?.error}`)
      if (current.status==='reviewed') { review=current.report; break }
      await new Promise(resolve=>setTimeout(resolve,1000))
    }
    assert.ok(review && !review.is_demo,'live review must produce a fresh report')
    assert.ok(review.coverage.frames_shown>0,'review must actually inspect screenshots')
  } else {
    const refused=await fetch(api+`/api/sessions/${id}/analyze`,{method:'POST',headers:{Authorization:`Bearer ${token}`}})
    assert.equal(refused.status,503,'no provider key must not pretend to analyze')
  }
  await request(`/api/sessions/${id}`,{method:'DELETE'})
  assert.equal((await request('/api/sessions')).sessions.length,0)
  console.log(JSON.stringify({passed:true,event_count:detail.event_count,timeline_entries:detail.timeline.length,privacy_checks:10,real_browser:'Chromium',analysis_requested:liveReview,live_review:review ? {model:review.model,cost_usd:review.cost_usd,frames_shown:review.coverage.frames_shown,duration_ms:review.duration_ms}:null,...(!liveReview ? {model_calls:0} : {})}))
} catch (error) {
  console.error(error)
  console.error(output.slice(-4000))
  process.exitCode=1
} finally {
  await browser?.close()
  server.close()
  processHandle.kill('SIGTERM')
  await new Promise(resolve=>processHandle.once('exit',resolve))
  await rm(temporary,{recursive:true,force:true})
}
