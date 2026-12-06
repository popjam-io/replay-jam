# Self-host Replay Jam

The default installation is one app container with a persistent Docker volume. It serves the dashboard, capture API and recorder script, and runs one review worker. SQLite is the default database. Playback works without model credentials.

```sh
git clone https://github.com/popjam-io/replay-jam.git
cd replay-jam
./start.sh
```

The first build downloads Python, Node and Chromium. Open `http://localhost:8000/app` and sign in with `REPLAY_JAM_ADMIN_TOKEN` from `.env`. The setup script displays that token when run in an interactive terminal. Keep it private. The three bundled sessions and their saved reports are synthetic examples.

If port 8000 is occupied, set `REPLAY_JAM_PORT` and `REPLAY_JAM_PUBLIC_URL` in `.env`, for example `8100` and `http://localhost:8100`, then run `docker compose up -d`.

## Enable AI review

Set `GOOGLE_API_KEY` in `.env`, then run:

```sh
docker compose up -d
```

The default model is `google-gla:gemini-3.8-flash`. Selected session text and screenshots are sent to Google when you explicitly analyze a session. Google bills your API account. Replay Jam does not send an API key to the browser or start model reviews just because you installed it.

Each review has bounded model calls and a timeout. The default limit is 20 review requests per day. Settings lets you change that limit and retention. A review that fails is visible in the dashboard and may retry up to three attempts; a request limit is not a dollar cap. Reports show model cost when price information is available. That estimate excludes your server and rendering costs.

## Use it with a deployed app

The Compose file binds only to localhost. Run it on a server and put an HTTPS reverse proxy in front of port 8000. Set `REPLAY_JAM_PUBLIC_URL` to the exact HTTPS dashboard origin before starting it, then use that same origin when signing in. The public URL determines secure cookie and same-origin checks.

Your proxy needs to forward `/api/*`, `/recorder.js` and dashboard routes. A 2 MB request-body limit and a 30-second upload timeout are sufficient for the default recorder. Review requests queue a job and return immediately, so the proxy does not need to hold a request open while the model runs.

Keep the dashboard token long and unique. Do not expose the data volume as static files. Rotate the token by changing `.env` and recreating the container; this invalidates existing dashboard sessions. The default deployment has one shared administrator token, with no teams or individual user accounts.

The public `replay.popjam.io` site is a static synthetic demo. It is not your recording endpoint.

## Data and maintenance

The `replay-data` volume contains the database and replay chunks. Default retention is 14 days. Deleting a session removes its stored events and findings. An active analysis cannot recreate a deleted session.

Stop without deleting recordings:

```sh
docker compose down
```

For a consistent backup, stop the container and back up the entire volume. Test restoration into a separate installation. Keep backups private and apply your own retention policy to them.

Update the source, then rebuild:

```sh
git pull --ff-only
docker compose up --build -d
```

Read release notes before an upgrade. This initial release creates its own schema; it does not migrate POPJAM tables or import private POPJAM recordings.

## Runtime boundaries

Run one app process and one worker per SQLite data directory. Do not add Uvicorn workers or share that directory between replicas. The optional `postgres` Python extra accepts a Postgres database URL, but PostgreSQL runtime behavior has not been verified for this release. It does not make the filesystem chunk store shared or enable a multi-worker deployment.

Chromium runs as an unprivileged user with its own sandbox. Compose includes a pinned Moby seccomp profile with the user namespace permissions recommended by Playwright. Do not remove the sandbox to make a review pass. If your host forbids user namespaces, recording and playback can still work, but visual reviews need a compatible host.

The renderer denies external network access by default. Playback treats a recording as untrusted content, including its text. The agent has read-only tools for the recording and cannot file issues or act in your app. **Copy issue** copies text for a person to review and submit.
