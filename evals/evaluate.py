"""Hosted synthetic regression checks through Replay Jam's actual review entry point.

Requires LOGFIRE_TOKEN, LOGFIRE_API_KEY with dataset read/write and query access,
and the standard credentials for --model. No parent checkout is required.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import anyio
import logfire
from logfire.experimental.api_client import DatasetNotFoundError, LogfireAPIClient
from logfire.query_client import AsyncLogfireQueryClient
from pydantic import BaseModel, Field, TypeAdapter
from pydantic_ai import Agent
from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import EvaluationReason, Evaluator, EvaluatorContext
from pydantic_evals.reporting import EvaluationReport

from replay_jam.review import ReviewConfig, review_session
from replay_jam.review.engine import INSTRUCTIONS, MAX_TOTAL_TOKENS, SightCheckError

ROOT = Path(__file__).resolve().parents[1]
NAME = "replay_jam_synthetic_v1"


class ReplayInput(BaseModel):
    fixture: str
    sha256: str


class ReplayResult(BaseModel):
    status: Literal["completed", "sight_failed", "execution_failed"]
    report: dict[str, Any] = Field(default_factory=dict)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    duration_ms: int
    error_type: str | None = None


class ReplayMetadata(BaseModel):
    synthetic: bool = True
    defect: str | None
    kinds: list[str]
    window_start_ms: int = 0
    window_end_ms: int = 0
    source: str = "POPJAM replay_planted_v1; transformed public Replay Jam fixture"


def pinned_dataset() -> Dataset[ReplayInput, ReplayResult, ReplayMetadata]:
    definitions = [
        ("save_500_silent", ["silent_failure", "failed_request"], 8133, 16389),
        ("endless_spinner", ["endless_spinner", "slow_response"], 5827, 21564),
        ("clean_brand_and_concepts", [], 0, 0),
    ]
    return Dataset[ReplayInput, ReplayResult, ReplayMetadata](
        name=NAME,
        cases=[
            Case(
                name=case,
                inputs=ReplayInput(
                    fixture=f"{case}.json",
                    sha256=hashlib.sha256((ROOT / "fixtures" / f"{case}.json").read_bytes()).hexdigest(),
                ),
                metadata=ReplayMetadata(
                    defect=case if kinds else None, kinds=kinds, window_start_ms=start, window_end_ms=end
                ),
            )
            for case, kinds, start, end in definitions
        ],
    )


def hosted_dataset() -> Dataset[ReplayInput, ReplayResult, ReplayMetadata]:
    local = pinned_dataset()
    local.to_file(ROOT / "evals/dataset.json", schema_path=ROOT / "evals/dataset.schema.json")
    with LogfireAPIClient(api_key=os.environ["LOGFIRE_API_KEY"]) as client:
        try:
            hosted = client.get_dataset(NAME, ReplayInput, ReplayResult, ReplayMetadata)
        except DatasetNotFoundError:
            client.push_dataset(
                local,
                description=(
                    "Replay Jam v0.1: two planted synthetic defects and one clean control. "
                    "Not a measure of customer-session accuracy. Fixture hashes and expected windows are pinned."
                ),
            )
            hosted = client.get_dataset(NAME, ReplayInput, ReplayResult, ReplayMetadata)
    if [(c.name, c.inputs, c.metadata) for c in local.cases] != [
        (c.name, c.inputs, c.metadata) for c in hosted.cases
    ]:
        raise RuntimeError(
            "Hosted cohort differs from the repo mirror. Publish a new version instead of overwriting it."
        )
    return hosted


@dataclass
class PlantedBehavior(Evaluator[ReplayInput, ReplayResult, ReplayMetadata]):
    def evaluate(self, ctx: EvaluatorContext[ReplayInput, ReplayResult, ReplayMetadata]):
        output = ctx.output
        metadata = ctx.metadata
        assert metadata is not None
        scores: dict[str, Any] = {
            "execution_completed": output.status == "completed",
            "sight_passed": output.status == "completed"
            and output.report.get("coverage", {}).get("sight", {}).get("ok") is True,
        }
        if output.report.get("cost_usd") is not None:
            scores["cost_usd"] = output.report["cost_usd"]
        # A failed run is an execution/sight failure, never counted as a clean
        # result or a defect miss. The report retains the full attempt denominator.
        if output.status != "completed":
            return scores
        if metadata.defect is None:
            scores["no_false_alarm"] = EvaluationReason(
                value=not output.findings, reason=f"Clean control produced {len(output.findings)} findings."
            )
        else:
            matches = [
                f
                for f in output.findings
                if f["kind"] in metadata.kinds
                and f["t_start_ms"] <= metadata.window_end_ms + 1500
                and f["t_end_ms"] >= metadata.window_start_ms - 1500
            ]
            scores["detected"] = EvaluationReason(
                value=bool(matches),
                reason=f"Expected {metadata.kinds} overlapping {metadata.window_start_ms}..{metadata.window_end_ms} ms (1500 ms slack).",
            )
        return scores


def code_pins() -> dict[str, Any]:
    paths = sorted((ROOT / "src/replay_jam/review").glob("*.py")) + sorted((ROOT / "renderer").glob("*.mjs"))
    paths += [ROOT / "renderer/package-lock.json", Path(__file__)]
    return {
        "source_sha256": {
            str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths
        },
        "prompt_sha256": hashlib.sha256(INSTRUCTIONS.encode()).hexdigest(),
        "pydantic_ai": importlib.metadata.version("pydantic-ai-slim"),
        "pydantic_evals": importlib.metadata.version("pydantic-evals"),
        "logfire": importlib.metadata.version("logfire"),
    }


async def verify_hosted(
    trace_id: str, expected: int, started: datetime, local_cases: list[dict[str, Any]]
) -> dict[str, Any]:
    # Native CLI is optional; this is its authenticated query SDK equivalent.
    async with AsyncLogfireQueryClient(read_token=os.environ["LOGFIRE_API_KEY"]) as client:
        for attempt in range(12):
            response = await client.query_json_rows(
                "SELECT span_name, span_id, end_timestamp, attributes FROM records "
                f"WHERE trace_id = '{trace_id}' AND (span_name = 'evaluate {{name}}' OR span_name = 'case: {{case_name}}')",
                min_timestamp=started - timedelta(minutes=1),
                max_timestamp=datetime.now(UTC) + timedelta(seconds=1),
                limit=50,
            )
            rows = response["rows"]
            cases = [
                row for row in rows if row["span_name"] == "case: {case_name}" and row.get("end_timestamp")
            ]
            roots = [
                row for row in rows if row["span_name"] == "evaluate {name}" and row.get("end_timestamp")
            ]
            if len(cases) == expected and roots:

                def attrs(row):
                    return (
                        json.loads(row["attributes"])
                        if isinstance(row["attributes"], str)
                        else row["attributes"]
                    )

                hosted = {attrs(row)["case_name"]: attrs(row) for row in cases}
                root = attrs(roots[0])["logfire.experiment.metadata"]
                if root["n_cases"] * root.get("repeat", 1) != expected or "averages" not in root:
                    raise RuntimeError("Hosted experiment did not report complete aggregate metadata.")
                for case in local_cases:
                    stored = hosted[case["name"]]
                    actual = stored["output"]
                    local = case["output"]
                    for field in ("status", "error_type", "duration_ms"):
                        if actual.get(field) != local.get(field):
                            raise RuntimeError(f"Hosted {case['name']} has a different {field}.")

                    def findings(value):
                        return [
                            (item["kind"], item["t_start_ms"], item["t_end_ms"]) for item in value["findings"]
                        ]

                    if findings(actual) != findings(local):
                        raise RuntimeError("Hosted findings differ from the local report.")
                    if actual["report"].get("cost_usd") != local["report"].get("cost_usd"):
                        raise RuntimeError("Hosted model costs differ from the local report.")
                    if {key: value["value"] for key, value in stored["assertions"].items()} != {
                        key: value["value"] for key, value in case["assertions"].items()
                    }:
                        raise RuntimeError("Hosted assertions differ from the local report.")
                return {
                    "verified_at": datetime.now(UTC).isoformat(),
                    "completed_case_spans": len(cases),
                    "completed_experiment_spans": len(roots),
                    "matching_local_cases": sorted(hosted),
                    "rows": rows,
                }
            if attempt < 11:
                await anyio.sleep(5)
    raise RuntimeError(f"Hosted experiment was not complete: expected {expected} cases, found {len(cases)}.")


async def run(args: argparse.Namespace) -> None:
    for key in ("LOGFIRE_TOKEN", "LOGFIRE_API_KEY"):
        if not os.environ.get(key):
            raise RuntimeError(f"Set {key} in the private environment before running hosted evals.")
    args.output.mkdir(parents=True, exist_ok=True)
    started = datetime.now(UTC)
    with tempfile.TemporaryDirectory(prefix="replay-jam-eval-") as temporary:
        # Never create a credential file in the release tree.
        logfire.configure(
            token=os.environ["LOGFIRE_TOKEN"],
            send_to_logfire=True,
            console=False,
            service_name="replay-jam-evals",
            environment="synthetic-eval",
            data_dir=temporary,
        )
        Agent.instrument_all()
        dataset = await anyio.to_thread.run_sync(hosted_dataset)
        if args.case:
            dataset.cases = [case for case in dataset.cases if case.name == args.case]
        dataset.evaluators.append(PlantedBehavior())
        pins = code_pins()
        config = ReviewConfig(args.model, ROOT / "renderer", Path(temporary) / "renders", timeout_seconds=180)

        async def task(inputs: ReplayInput) -> ReplayResult:
            if Path(inputs.fixture).name != inputs.fixture:
                raise ValueError("Invalid fixture name")
            data = (ROOT / "fixtures" / inputs.fixture).read_bytes()
            if hashlib.sha256(data).hexdigest() != inputs.sha256:
                raise ValueError("Fixture hash changed")
            started_at = time.monotonic()
            try:
                result = await review_session(json.loads(data)["envelopes"], config)
                return ReplayResult(
                    status="completed",
                    report=result["report"],
                    findings=result["findings"],
                    duration_ms=round((time.monotonic() - started_at) * 1000),
                )
            except Exception as exc:
                return ReplayResult(
                    status="sight_failed" if isinstance(exc, SightCheckError) else "execution_failed",
                    duration_ms=round((time.monotonic() - started_at) * 1000),
                    error_type=type(exc).__name__,
                )

        report = await dataset.evaluate(
            task,
            name=args.name,
            task_name="review_session",
            repeat=args.repeat,
            max_concurrency=1,
            progress=False,
            metadata={
                **pins,
                "model": args.model,
                "repeat": args.repeat,
                "scope": "synthetic regression only",
                "case_filter": args.case,
                "max_frames": config.max_frames,
                "max_requests": config.max_requests,
                "max_total_tokens": MAX_TOTAL_TOKENS,
                "timeout_seconds": config.timeout_seconds,
                "asset_origins": [],
                "started_at": started.isoformat(),
            },
        )
        url = logfire.url_from_eval(report)
        payload = TypeAdapter(EvaluationReport[ReplayInput, ReplayResult, ReplayMetadata]).dump_python(
            report, mode="json"
        )
        payload["experiment_url"] = url
        (args.output / "report.json").write_text(json.dumps(payload, indent=2) + "\n")
        print(url, flush=True)
        logfire.force_flush(timeout_millis=30_000)
        if report.trace_id is None:
            raise RuntimeError("Experiment has no trace ID")
        verified = await verify_hosted(
            report.trace_id, len(dataset.cases) * args.repeat, started, payload["cases"]
        )
        (args.output / "hosted-verification.json").write_text(
            json.dumps(verified, indent=2, default=str) + "\n"
        )
        report.print(include_input=False, include_output=False)
        print(
            json.dumps(
                {"cases": len(report.cases), "failures": len(report.failures), "hosted_verified": True}
            ),
            flush=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="google-gla:gemini-3.8-flash")
    parser.add_argument("--repeat", type=int, choices=range(1, 4), default=2)
    parser.add_argument("--name", default="replay-jam-synthetic")
    parser.add_argument("--case", choices=["save_500_silent", "endless_spinner", "clean_brand_and_concepts"])
    parser.add_argument("--output", type=Path, required=True)
    anyio.run(run, parser.parse_args())


if __name__ == "__main__":
    main()
