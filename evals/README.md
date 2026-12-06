# Synthetic reviewer checks

This fixed cohort has two planted problems and one clean control. It comes from the three public fixture recordings, with file hashes and expected time windows stored in `dataset.json`. It is a regression check, not a held-out estimate of accuracy on customer sessions.

The runner uses `review_session`, including the real Chromium renderer, multimodal PydanticAI tools, sight gate, evidence anchors, limits and cleanup. The saved illustrative demo reports are never passed to the reviewer. Deterministic evaluators check the expected kind and time window, no findings on the clean control, and accepted visual verification. There is no model judge.

Install the development dependencies and renderer first. Set `LOGFIRE_TOKEN` and `LOGFIRE_API_KEY` privately, plus credentials for the selected model. The API key needs dataset read/write and query access. Logfire is only needed for these hosted checks; the self-hosted application does not require it.

```sh
uv sync --group dev
cd renderer && npm ci && npx playwright-core install chromium-headless-shell && cd ..
uv run python evals/evaluate.py \
  --model google-gla:gemini-3.8-flash \
  --repeat 2 \
  --name replay-jam-synthetic \
  --output docs/verification/local-run
```

For Pydantic AI Gateway, select `gateway/google:gemini-3.8-flash` and set `PYDANTIC_AI_GATEWAY_API_KEY`. Run `--repeat 1` as a smoke check before a larger paid experiment.

A new `replay_jam_synthetic_v1` hosted dataset is created if absent. Existing cases must match the pinned mirror; the runner refuses to overwrite a changed cohort. Each experiment stores source hashes, prompt hash, model, package versions, settings and repeat count. It saves results and queries the hosted spans to verify that all expected case spans and the completed experiment arrived. Tokens, credential files and screenshots are never saved in the release tree.

Execution failures and sight failures are counted separately from detection misses. They are not clean results. Unknown costs stay unknown. Keep all failed setup and smoke runs when publishing a report, and describe exclusions and the small cohort's uncertainty.
