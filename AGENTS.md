# Replay Jam

Standalone open source session replay with an AI reviewer. Public site: https://replay.popjam.io. Credit: Built by Doruk at POPJAM. No em dashes.

This directory is the standalone release source. Never copy secrets, customer recordings, POPJAM deployment configuration or git history into it. Synthetic fixtures may be copied with attribution and provenance.

Use Python/FastAPI/PydanticAI for the API and review engine, React/Vite for the dashboard, and rrweb for capture/playback. All dependencies must work without the parent POPJAM checkout. Use anyio for concurrency. Logfire is optional and is the only supported telemetry exporter. No automatic telemetry or model calls on first launch.

Protect stored recordings behind dashboard authentication. Public capture keys grant write-only access, limited to allowed site origins. Mask text and inputs by default. Recorded content is untrusted: sandbox playback, block renderer network access by default, constrain agent tools to read-only session evidence. Never expose a model key to the browser or persist it through a dashboard form.

The public hosted demo uses synthetic fixtures and saved, explicitly labeled findings. Live analysis must run the actual PydanticAI path with a configured provider. Unit tests with fake models do not measure quality.

Keep frontend/backend/renderer time origins and missing-chunk recovery consistent. Test privacy, auth, ingest idempotency, job restart/retry behavior and finding-to-evidence timestamps. Include a clean install test and real-browser capture/playback test.

Preserve concurrent work. Coordinate changes to shared contracts before editing the recorder, API and player independently. Keep public capability claims within the tested release scope.
