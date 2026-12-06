# Replay renderer

The worker invokes `node render.mjs job.json` with validated local rrweb envelopes and a bounded frame plan. The renderer returns a JSON manifest and writes temporary PNG screenshots. It uses `@rrweb/replay` 2.3.1, aligned with the recorder and dashboard player.

```sh
npm ci
npm run install-browser
npm test
```

The renderer child receives only browser-related environment variables; model keys, admin tokens and database URLs are not inherited. Chromium's process sandbox is enabled. Run the container as its non-root application user and allow the operating system facilities needed by Chromium's sandbox. Do not solve a sandbox startup error by disabling it. `REPLAY_CHROMIUM` may point to a compatible system Chromium executable.

Recorded scripts cannot run: rrweb's replay iframe must have a sandbox without `allow-scripts`; startup fails if that invariant changes. Canvas replay is disabled, service workers are blocked, popups are closed and WebSockets are refused.

All replay network requests are blocked by default. An operator may set exact HTTPS asset origins in the review configuration. Only GET images, stylesheets and fonts are eligible, with a 50-request limit and 4 MiB per asset. Every DNS answer must be public, the connection is pinned to a vetted address, redirects are refused, and no captured credentials, cookies or referrers are forwarded. Asset fetches have five-second socket timeouts; the parent review has a bounded total timeout. Private, loopback, link-local, reserved and IPv4-mapped private destinations are rejected even when the hostname was allowlisted.

Assets may still be missing. Screenshots reconstruct the recorded DOM; they do not prove faithful canvas, video, cross-origin embedded content or continuous motion. The reviewer includes these limits in its report.

Tests render only synthetic local recordings. On macOS, a separate command-runner sandbox can prevent Chromium from creating its Mach ports; the integration tests then need permission to start a local browser. This is separate from Chromium's own sandbox, which stays enabled.
