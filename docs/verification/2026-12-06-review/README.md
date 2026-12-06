# Replay Jam visual reviewer verification

6 December 2026. Scope: the standalone reviewer on three selected synthetic recordings, each run twice.

The final run completed **6/6 reviews**, accepted visual evidence in **6/6**, detected the planted defect in **4/4 defect attempts**, and returned no findings in **2/2 clean attempts**. There were **0 execution failures, 0 sight/anchoring gate failures and 0 evaluator failures** in this final run.

These six attempts cover only three deliberately selected synthetic cases. The repeats share the same recordings and are not independent samples of customer behavior. They do not estimate customer-session accuracy or support a population confidence interval. There was no held-out cohort, calibrated semantic judge, or human assessment of every sentence in the reports. The deterministic check tests defect kind and time-window overlap; it does not prove that every suggested cause or reproduction step is correct.

[Final hosted experiment](https://logfire-eu.pydantic.dev/popjam/popjam/evals/replay_jam_synthetic_v1/compare?experiment=01a248d5b7ba13ce87ad750ac062a2b2-a781dee381ca44d6) · [Saved results](final/report.json) · [Hosted verification](final/hosted-verification.json) · [Typed dataset mirror](../../../evals/dataset.json)

Hosted links require access to the POPJAM Logfire project. All recordings and local report files in this repository are synthetic and can be inspected without that access.

## Final attempts

| Case and repeat | Result | Frames shown | Model requests | Duration | Estimated model cost |
| --- | --- | ---: | ---: | ---: | ---: |
| save_500_silent [1/2] | silent_failure | 14 | 3 | 32.92 s | $0.031976 |
| save_500_silent [2/2] | silent_failure | 14 | 4 | 36.73 s | $0.032542 |
| endless_spinner [1/2] | endless_spinner | 14 | 6 | 45.84 s | $0.048989 |
| endless_spinner [2/2] | endless_spinner | 11 | 3 | 33.18 s | $0.028832 |
| clean_brand_and_concepts [1/2] | No findings | 12 | 8 | 67.07 s | $0.040178 |
| clean_brand_and_concepts [2/2] | No findings | 12 | 5 | 44.72 s | $0.042133 |

Total estimated model cost: **$0.224651**. Mean review duration: **43.41 seconds**; range **32.92–67.07 seconds**. Durations include reconstruction and agent work, but exclude dataset setup, hosted export and verification. Costs use PydanticAI usage and `genai-prices`, not a billing invoice. The table uses unrounded eval cost metrics; API reports round to six decimals.

The final-run cost excludes the setup/smoke runs below, ad hoc provider/schema diagnostic calls, and the separate capture integration check. Unknown usage stays unknown; it is not counted as free inference.

## What ran

`evals/evaluate.py` fetched `replay_jam_synthetic_v1` from Logfire and verified its typed inputs, metadata and fixture hashes against the repository mirror. The task passed only each fixture's capture envelopes to the same `review_session` used by the API worker. The saved illustrative demo reports were never supplied to the agent.

The path includes Chromium screenshots, a PydanticAI multimodal agent, read-only timeline/frame/element tools, unpredictable codes visible only in screenshots, visible DOM probes, and exact event/frame evidence references. Every accepted finding must cite an actual event and a shown frame near its time range. No LLM judge was used.

The two defect expectations were pinned before the runs: `silent_failure` or `failed_request` around 8,133–16,389 ms for the failed save, and `endless_spinner` or `slow_response` around 5,827–21,564 ms for the pending generation. The deterministic evaluator permits 1,500 ms of overlap slack. The clean control expects zero findings. Failed reviews are counted as execution or sight failures, not as clean results or ordinary defect misses.

Model: `gateway/google:gemini-3.8-flash`. PydanticAI and Pydantic Evals: `2.79.0`. Logfire: `6.2.0`. rrweb: `2.3.1`. Temperature: `0.2`. Maximums: 16 rendered frames, 8 model requests, 200,000 accumulated tokens and 180 seconds per review. Assets: default deny, with no allowed external origins. Source-file SHA-256 values and the exact prompt hash are stored in the experiment metadata; these identify the source snapshot even before the initial release commit exists.

The runner queried the hosted records after export. It confirmed six completed case spans, a completed experiment with aggregate metadata, and exact agreement with local statuses, findings' kinds/times, duration, cost and assertions. The verification snapshot is saved beside the report. The native Logfire CLI was unavailable in the test environment, so this check used the authenticated Logfire Query SDK.

## Setup and smoke history

Earlier failed attempts are retained rather than removed from the validation history. They are separate from the final six-attempt denominator.

| Run | Outcome | Change before the next run |
| --- | --- | --- |
| [Initial model smoke](smoke/report.json) ([hosted](https://logfire-eu.pydantic.dev/popjam/popjam/evals/replay_jam_synthetic_v1/compare?experiment=01a248ccdcfe32da1b95a9f384c086fb-4776bf3d36802cb6)) | 0/3 completed; `ModelNotFoundError` | Replaced retired Gemini 2.5 Flash with stable Gemini 3.8 Flash. |
| [Schema smoke](smoke-3.8/report.json) ([hosted](https://logfire-eu.pydantic.dev/popjam/popjam/evals/replay_jam_synthetic_v1/compare?experiment=01a248ce3875e85536e3a2130f5dedd3-3bdbf76c71e70365)) | 0/3 completed; provider `INVALID_ARGUMENT` | Removed compiler size bounds from the provider schema while retaining every local Pydantic output constraint. |
| [Schema-fixed smoke](smoke-fixed/report.json) ([hosted](https://logfire-eu.pydantic.dev/popjam/popjam/evals/replay_jam_synthetic_v1/compare?experiment=01a248d0a4df3f6bd5798ad5f28d134c-a1d832c289d2d0de)) | Both defects found with sight accepted; clean control exceeded the 100,000-token cap | Stopped resending previously shown frames, raised the bounded token allowance to 200,000, and exposed exact millisecond event IDs in the text timeline. |
| [Clean-control recheck](smoke-clean/report.json) ([hosted](https://logfire-eu.pydantic.dev/popjam/popjam/evals/replay_jam_synthetic_v1/compare?experiment=01a248d461a2f80516050020ebaa0623-f409e67885ccf1a9)) | 1/1 completed, sight accepted, zero findings | Proceeded to the final two-repeat cohort. |

Every row above has a completed hosted experiment and a saved `hosted-verification.json` in its folder. The schema-fixed smoke cost $0.123915 including the token-limit failure, whose API report had no cost but whose instrumented eval recorded usage. The clean-control recheck cost $0.053626. Earlier provider rejections reported no usable cost, so no cost is inferred for them.

Google's [model lifecycle table](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/model-versions) lists Gemini 2.5 Flash's retirement, and the [Gemini 3.8 Flash model page](https://aistudio.google.com/docs/models/gemini-3.8-flash) lists the stable identifier used here. Both were checked on the date of this report.

## Separate integration and security checks

The standalone review suite passed **23 Python tests** and **5 Node tests**. It covers real PNG reconstruction, script-disabled replay frames, blocked recorded image requests, private DNS resolution rejection, missing-chunk recovery, malformed/unsupported events, cyclic DOM mutations, provider-schema bounds retained locally, invented/unseen evidence rejection, failed sight proofs, timeout cleanup, and removal of provider/admin credentials from the renderer environment. Stubbed agent tests verify plumbing and rejection behavior; they are not quality measurements.

A separate real-browser integration check recorded a fresh masked session, uploaded it, finished it, queued it through the worker and completed an actual review using the same gateway model: 13 events, four timeline entries, one shown frame, 19.191 seconds and $0.015611 estimated model cost. This demonstrates the capture-to-review path on that local test flow. It is not part of the six-attempt quality cohort. The Docker image also reconstructed a synthetic frame using sandboxed Linux Chromium; [deployment/runtime checks](../2026-12-06-runtime.md) are tracked separately.

## Reproduce

See [the evaluation instructions](../../../evals/README.md). Provide your own private model and Logfire credentials, install the pinned Python and renderer dependencies, then run:

```sh
uv run python evals/evaluate.py \
  --model gateway/google:gemini-3.8-flash \
  --repeat 2 \
  --name replay-jam-synthetic-recheck \
  --output docs/verification/recheck
```

A changed hosted cohort is rejected. Publish a new dataset version for different fixtures or expectations. Keep synthetic regression evidence separate from future private production-session or held-out studies.
