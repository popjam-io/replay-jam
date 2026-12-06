# Replay Jam

**Find where people get stuck. Replay the evidence.**

Open source session replay with an AI reviewer. Record browser sessions, review possible bugs and confusing flows, and jump from a finding to the moment it describes.

Built by [Doruk](https://github.com/dorukgezici) at [POPJAM](https://popjam.io/?utm_source=replay-jam&utm_medium=readme&utm_campaign=open-source). Built with [PydanticAI](https://ai.pydantic.dev).

[Try the demo](https://replay.popjam.io) · [30-second walkthrough](docs/assets/replay-jam-demo.mp4) · [Run it yourself](#local-setup)

[![A finding beside its replay, with an exact timestamp and copyable issue](docs/assets/replay-jam-preview.png)](https://replay.popjam.io)

The demo needs no signup or model key. It uses synthetic recordings and clearly labeled saved example reports. It does not record visitors.

## The review loop

1. Add the recorder to your app. Sessions stay in your installation, with text and inputs masked by default.
2. Play a recording or ask the agent to analyze it. The reviewer inspects the event timeline and actual screenshots.
3. Click a finding's timestamp, check the evidence, and copy an issue to file yourself.

The first release includes a private dashboard, a capture API, an rrweb recorder and player, a PydanticAI reviewer, persistent jobs, retention and deletion. It runs as one process with SQLite and a local data volume. Multi-user accounts, managed hosting and automatic issue filing are outside this release.

## Local setup

Requires Git and Docker with Compose. The first build downloads the browser runtime.

```sh
git clone https://github.com/popjam-io/replay-jam.git
cd replay-jam
./start.sh
```

Open **http://localhost:8000/app** after startup. The script generates a private dashboard token in `.env` and displays it in an interactive terminal. Sign in, try the sample sessions, then open **Settings** to add your site's origin and copy its recorder snippet. No model key is needed to record or play sessions.

## Model setup

To analyze a session, add `GOOGLE_API_KEY` to `.env`, restart with `docker compose up -d`, and use **Analyze session**. The default model is `google-gla:gemini-3.8-flash`. Selected event text and screenshots are sent to the configured model provider. Model usage is charged by that provider. No key is sent to the browser.

See [recording your first session](docs/recording.md), [self-hosting](docs/self-hosting.md), and [how the reviewer works](docs/how-review-works.md).

## What the tests cover

Tests cover capture privacy, private API access, chunk validation, sandboxed rendering, persistent jobs and deletion. Browser checks exercise real recording, timestamp seeking, issue copying and desktop/mobile layouts. The Docker smoke test checks startup, persistence and an actual Chromium render in the image.

The [live evaluation](docs/verification/2026-12-06-review/README.md) runs the actual reviewer on pinned synthetic recordings. Saved demo reports and tests using fake models are separate from those measured runs. A small synthetic cohort does not establish accuracy on customer sessions.

## Development

```sh
uv sync
cd renderer && npm ci && npx playwright-core install chromium-headless-shell && cd ..
cd packages/recorder && npm ci && npm run build && cd ../..
cd web && npm ci && npm run build && cd ..
REPLAY_JAM_ADMIN_TOKEN=choose-a-long-local-token uv run uvicorn replay_jam.app:app --port 8000
```

Run backend tests with `uv run pytest`, the recorder tests with `npm test --prefix packages/recorder`, and the web checks with `npm run typecheck --prefix web` and `npm run build --prefix web`.

## Privacy and trust

Text and inputs are masked by default. You control recording initialization and should start it at the right point in your consent flow. Use `data-replay-block` on regions that must never be recorded. Request bodies and response bodies are not captured.

The dashboard is private. A public capture key can upload recordings from your configured origins but cannot read them. Recordings are untrusted input: playback is sandboxed and the renderer blocks external network access by default.

The agent can miss problems or flag intentional behavior. Every finding has evidence for a person to check. Example reports are labeled as examples, and tests with fake models are kept separate from measured agent quality.

## License

MIT. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
