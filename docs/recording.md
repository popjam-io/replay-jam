# Record your first session

Open **Settings** in your Replay Jam dashboard. Add your app's exact origin, such as `http://localhost:3000` or `https://app.example.com`, and save. Paths and wildcards are not accepted. Copy the recorder snippet shown there into your app.

The snippet starts recording when it loads. If your app needs consent before recording, load it only after that decision. Removing a script element does not stop a running recorder. To stop it:

```js
await window.ReplayJam.stop()
```

To send buffered events while continuing to record:

```js
await window.ReplayJam.flush()
```

The recorder sends a batch about every five seconds. Open **Sessions**, select the new recording and play it. When you have finished recording, close it from the dashboard. **Analyze session** also closes the recording before queueing a review. Late uploads to a closed session are rejected, so stop the recorder first.

Each page load starts a new session. This first release follows SPA navigation within a page; it does not stitch separate page loads into one journey. A recording stops after two hours. Offline uploads use a small in-memory retry queue, so delivery during tab closure or a long network outage is best effort.

## Masking

Live capture masks text and input values by default. It blocks images, iframes, canvas and video. Add `data-replay-block` to a region to omit its contents entirely:

```html
<section data-replay-block>Private account details</section>
```

URLs lose query strings, fragments and embedded credentials. Request and response bodies are never recorded. Failed or slow `fetch` calls include only a cleaned URL, method, status and duration. Console messages are not collected.

URL paths, CSS, element IDs and class names can still contain application-specific information. Review your app's recorded output before enabling it broadly. Keep personal information out of those fields, block sensitive regions, and control when recording begins.

The readable text in the public demo belongs to a synthetic fixture app. That demo does not represent live capture's default masking. Masking limits how much the agent can infer; its report should reflect that.

## Library use

The source package is in `packages/recorder`. It builds an ES module and a script bundle. It is not yet published to npm.

```ts
import { startReplay } from './path-to-built-recorder/index.js'

const replay = startReplay({
  endpoint: 'https://your-replay-server.example.com',
  projectKey: 'the-public-capture-key-from-settings',
})

// Later, when recording should end:
await replay.stop()
```

The public capture key can upload from configured origins. It cannot read recordings. Your private dashboard token and model API key belong only on the server.

## Common setup problems

| Symptom | Check |
| --- | --- |
| No session appears | Confirm the script loaded, the capture key matches Settings, and the site's exact origin is allowed. |
| Browser blocks the request | An HTTPS app needs an HTTPS collector. Allow the collector in your site's `connect-src` policy and the script in `script-src`. |
| Recorder stops after an upload error | Check the browser console and server limits. Start a new recording after fixing an invalid key, origin or closed session. |
| Replay is missing images or fonts | External assets are blocked by the player. Layout can differ from the original page. Inline styles are preserved where possible. |
| Analyze is unavailable | Add the model key to the server environment and recreate the container. |
