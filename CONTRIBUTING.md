# Contributing

Replay Jam comes from POPJAM's internal replay tooling. The most useful contributions improve the first setup, playback fidelity or the quality of evidence attached to a finding.

Start with a reproducible issue. For playback bugs, use a minimal synthetic recording with no private data. For review quality, include the model/configuration and explain what the evidence supports. A screenshot or recording can contain private text even when the bug seems harmless.

Use the development commands in the README. Run the API tests, recorder tests, UI typecheck and production build before proposing a change. A change to recording or playback must also pass the real-browser capture/playback test. Keep rrweb versions aligned between recorder, player and renderer.

Never add secrets or customer recordings. Keep model-dependent tests opt-in. Mocked model tests prove application behavior only; quality comparisons must record the cohort, model, prompt/code version, repeats, failures, cost and uncertainty.

Please keep changes focused and explain the user-visible result. Use plain language in UI copy and preserve the credit: Built by Doruk at POPJAM.
