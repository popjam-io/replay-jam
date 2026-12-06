# Replay Jam web

Standalone React and Vite interface. The landing page and the private dashboard share the sandboxed rrweb 2.3.1 player. Fonts are bundled locally.

```sh
npm ci
npm run dev
```

The development server proxies `/api` and `/recorder.js` to the local backend on port 8000. Set the backend public URL to the browser's development origin when testing cookie mutations. The default production build is the authenticated, self-hosted dashboard:

```sh
npm run build
```

For the public synthetic demo:

```sh
VITE_DEMO_MODE=true npm run build
npm run preview -- --port 4178
```

Static hosting must rewrite `/app` and `/app/*` to `/index.html`. The demo bundles `../fixtures/manifest.json`, uses saved illustrative reports, and makes no API requests. `VITE_REPOSITORY_URL` can override the repository link at build time.

## Checks

```sh
npm run typecheck
npm run test
npm run test:browser
```

The browser check uses a locally installed Playwright Chromium browser. Install it with `npx playwright-core install chromium-headless-shell` if needed. Run the static demo preview first. Screenshots and results go to `../artifacts/private/`.

For the authenticated self-hosted build, point the same check at a running instance seeded with the synthetic fixtures:

```sh
REPLAY_JAM_WEB_TEST_URL=http://localhost:8000 \
REPLAY_JAM_WEB_ADMIN_TOKEN="$YOUR_TEST_ADMIN_TOKEN" \
npm run test:browser
```

The self-hosted check verifies login, private playback, timestamp seek, feedback, copying issue text and mobile layout. It changes a synthetic finding's feedback to useful and marks sample sessions viewed. It never queues model analysis. The token stays in the test process and the browser login form, and is not included in screenshots or output.

`npm run demo:clip` records a roughly 30-second walkthrough of the static synthetic demo. It requires the demo preview and Playwright's browser/video tooling. The resulting clip stays under `../artifacts/private/` for review.
