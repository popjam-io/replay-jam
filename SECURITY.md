# Security and recording privacy

Please report vulnerabilities privately through the repository's security advisory feature. Do not put customer recordings, credentials or sensitive screenshots in public issues.

Replay Jam is single-project software. The dashboard token grants administrator access to all recordings in that instance. Put a remotely accessible instance behind HTTPS, configure its exact public URL, and keep the token private. The default Compose file binds only to localhost.

Public capture keys are intentionally visible in the recorder snippet. They allow recording uploads only. Configure exact permitted site origins and keep the dashboard token separate. Origin checks protect browser use, but they are not proof that an arbitrary HTTP client is trusted; size and rate limits also apply.

The recorder masks text and form inputs by default and blocks images, canvas, video and iframes under its default text masking. Use `data-replay-block` for sensitive page regions, and verify your own pages before enabling capture for other people. The host app controls when recording starts and stops. No request or response bodies are recorded.

The replay player and renderer treat recordings as hostile input. Recorded scripts cannot execute. The renderer blocks external network access by default; enabling assets requires explicit configuration and must not expose internal networks.

With live analysis enabled, selected event text and screenshots are sent to the configured model provider. A self-hosted dashboard does not make an external model call local. Provider credentials remain in the server environment and are never returned by the API.

The public demo at replay.popjam.io uses synthetic recordings. It does not collect visitor sessions or accept uploads. Demo findings are explicitly labeled. Do not upload customer recordings to the repository, public demo or issue tracker.
