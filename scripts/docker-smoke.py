"""Verify the actual Compose image with a temporary private volume and no model key."""

import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
started = time.monotonic()
token = secrets.token_hex(24)
origin = "http://localhost:8142"


def request(route, *, method="GET", body=None, authenticated=True):
    headers = {"Content-Type": "application/json"}
    if authenticated:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        origin + route,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers=headers,
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        data = response.read()
        return json.loads(data) if data else None


with tempfile.TemporaryDirectory(prefix="replay-jam-compose-") as temporary:
    directory = Path(temporary)
    env_file = directory / ".env"
    env_file.write_text(
        f"REPLAY_JAM_ADMIN_TOKEN={token}\nREPLAY_JAM_PORT=8142\n"
        f"REPLAY_JAM_PUBLIC_URL={origin}\nGOOGLE_API_KEY=\n"
    )
    env_file.chmod(0o600)
    override = directory / "override.yaml"
    override.write_text("services:\n  replay-jam:\n    image: replay-jam:local\n")
    compose = [
        "docker", "compose", "--project-name", f"replay-jam-verify-{secrets.token_hex(3)}",
        "--env-file", str(env_file), "-f", str(ROOT / "compose.yaml"), "-f", str(override),
    ]
    env = {**os.environ, "GOOGLE_API_KEY": "", "GEMINI_API_KEY": ""}
    # Shell environment overrides Compose env files; don't inherit unrelated credentials/settings.
    for name in list(env):
        if name.startswith("REPLAY_JAM_"):
            env.pop(name)

    def run(*args, input=None):
        result = subprocess.run(compose + list(args), cwd=ROOT, env=env, input=input,
                                text=True, capture_output=True, timeout=180)
        if result.returncode:
            raise RuntimeError((result.stdout + result.stderr).replace(token, "[redacted]"))
        return result.stdout

    try:
        run("up", "--no-build", "-d", "--wait", "--wait-timeout", "60")
        assert request("/api/health", authenticated=False)["status"] == "ok"
        try:
            request("/api/sessions", authenticated=False)
            raise AssertionError("private API accepted an unauthenticated request")
        except urllib.error.HTTPError as error:
            assert error.code == 401
        config = request("/api/config")
        assert not config["model_configured"]
        sessions = request("/api/sessions")["sessions"]
        assert len(sessions) == 3 and all(item["is_demo"] for item in sessions)
        assert request(f"/api/sessions/{sessions[0]['id']}/events")["events"]
        for path in ["/", "/app", "/app/settings", "/recorder.js"]:
            with urllib.request.urlopen(origin + path, timeout=10) as response:
                assert response.status == 200 and len(response.read()) > 100

        # Render the same synthetic frame through the shipped Linux/Chromium runtime.
        render = run("exec", "-T", "replay-jam", "/app/.venv/bin/python", "-", input='''
import json, tempfile
from pathlib import Path
import anyio
from replay_jam.review import ReviewConfig, load_replay
from replay_jam.review.engine import render_frames
from replay_jam.review.keyframes import FramePlan
fixture=json.loads(Path("fixtures/save_500_silent.json").read_text())
with tempfile.TemporaryDirectory() as temporary:
    directory=Path(temporary)
    config=ReviewConfig(renderer_dir=Path("renderer"),work_dir=directory,model="unused")
    async def render():
        return await render_frames(fixture["envelopes"], config, directory,
            [FramePlan(t_ms=8500,caption="Synthetic Docker verification",priority=1,code="RJ42")],
            load_replay(fixture["envelopes"])["origin_ms"])
    result=anyio.run(render)
    assert len(result.frames)==1
    assert (directory/result.frames[0].file).read_bytes().startswith(b"\\x89PNG")
    print(json.dumps({"frames":len(result.frames),"sandbox":"enabled","model_calls":0}))
''')
        assert json.loads(render)["frames"] == 1
        request("/api/config", method="PATCH", body={"name": "Persistence check"})
        run("restart")
        for _attempt in range(60):
            try:
                if request("/api/health", authenticated=False)["status"] == "ok":
                    break
            except (urllib.error.URLError, ConnectionError):
                time.sleep(0.25)
        assert request("/api/config")["project"]["name"] == "Persistence check"
        assert len(request("/api/sessions")["sessions"]) == 3
        if "--browser" in sys.argv:
            browser_env = {**env, "REPLAY_JAM_WEB_TEST_URL": origin, "REPLAY_JAM_WEB_ADMIN_TOKEN": token}
            check = subprocess.run(["npm", "--prefix", "web", "run", "test:browser"],
                                   cwd=ROOT, env=browser_env, text=True, capture_output=True, timeout=180)
            if check.returncode:
                raise RuntimeError((check.stdout + check.stderr).replace(token, "[redacted]"))
        print(json.dumps({"passed": True, "image": "replay-jam:local", "samples": 3,
                          "linux_chromium_frames": 1, "restart_persistence": True,
                          "browser_verified": "--browser" in sys.argv,
                          "model_calls": 0, "elapsed_seconds": round(time.monotonic() - started, 1)}))
    finally:
        run("down", "--volumes", "--remove-orphans")
