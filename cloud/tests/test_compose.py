"""Opt-in Docker Compose acceptance test. Creates and removes a unique test stack."""

import json
import os
import secrets
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = """
import os, time, httpx, sys
with httpx.Client(base_url="http://127.0.0.1:8787", trust_env=False) as client:
    phase = sys.argv[1]
    ready = client.get("/api/ready")
    if phase == "outage":
        assert ready.status_code == 503
        sys.exit(0)
    assert ready.json() == {"ok": True}
    assert os.getuid() == 10001
    assert "<title>云·途锐</title>" in client.get("/").text
    manifest = client.get("/manifest.webmanifest").json()
    assert manifest["name"] == manifest["short_name"] == "云·途锐"
    assert client.get("/api/dashboard").status_code == 401
    auth = {"Authorization": "Bearer " + os.environ["DEVICE_KEY"]}
    login = client.post("/api/session", json={"key":os.environ["OWNER_KEY"]})
    assert login.is_success
    # Direct internal HTTP only. HTTPS cookie behavior is covered in test_deployment.
    cookie = {"Cookie": "viewer=" + login.cookies["viewer"]}
    def read():
        view = client.get("/api/dashboard", headers=cookie).json()
        assert view["demo"] is False and view["controls"] is None
        return view
    if phase == "insert":
        assert read()["freshness"] == "empty"
        payload = {"captured":int(time.time())-150, "snapshot":dict(
            dashValid=True, airOpeningsKnown=True, trunkKnown=True, windowsOpen=True,
            parked=True, speedKmh=0, fuelPct=38)}
        assert client.post("/api/snapshots", headers=auth, json=payload).is_success
        assert client.post("/api/snapshots", headers=auth, json=payload).status_code == 409
    view=read()
    assert view["freshness"] == "stale" and len(view["history"]) == 1
    assert view["history"][0]["data"]["fuelPct"] == 38
    assert view["alerts"][0]["fields"] == ["windowsOpen"]
"""


@pytest.mark.skipif(
    os.getenv("GARAGE_TEST_COMPOSE") != "1", reason="explicit local Docker test only"
)
def test_container_stack(tmp_path):
    project = "garagecheck" + secrets.token_hex(8)
    env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
    for key in ("OWNER_KEY", "DEVICE_KEY", "DB_PASS"):
        env[key] = secrets.token_hex(32)
    override = tmp_path / "isolated.yaml"
    override.write_text("""services:
  web:
    ports: !reset []
    restart: "no"
  db:
    restart: "no"
networks:
  default:
    internal: true
""")
    command = [
        "docker",
        "compose",
        "--env-file",
        os.devnull,
        "-p",
        project,
        "-f",
        "compose.yaml",
        "-f",
        str(override),
    ]

    def compose(*args, stdin=None):
        return subprocess.run(
            [*command, *args],
            cwd=ROOT,
            env=env,
            check=True,
            input=stdin,
            stdout=subprocess.PIPE,
            text=True,
            timeout=300,
        ).stdout

    def probe(phase):
        compose("exec", "-T", "web", "python", "-", phase, stdin=CHECK)

    config = json.loads(compose("config", "--format", "json"))
    if (
        config["name"] != project
        or config["volumes"]["garage_data"]["name"] != project + "_garage_data"
        or not config["networks"]["default"]["internal"]
        or any(s.get("ports") for s in config["services"].values())
    ):
        pytest.fail("Expected isolated Compose configuration")
    start = ("up", "-d", "--wait", "--wait-timeout", "90")
    try:
        compose(*start, "--build")
        version = compose("exec", "-T", "db", "postgres", "--version")
        assert " 16." in version
        probe("insert")
        compose("stop", "db")
        probe("outage")
        compose(*start)
        probe("recovered")
        # Recreate both services, keeping only this test project's database volume.
        compose(*start, "--force-recreate")
        probe("recreated")
        compose(
            "exec",
            "-T",
            "db",
            "pg_dump",
            "-U",
            "garage",
            "-Fc",
            "-f",
            "/tmp/check.dump",
            "garage",
        )
        compose("exec", "-T", "db", "createdb", "-U", "garage", "restore_check")
        compose(
            "exec",
            "-T",
            "db",
            "pg_restore",
            "-U",
            "garage",
            "-d",
            "restore_check",
            "--exit-on-error",
            "/tmp/check.dump",
        )
        assert (
            compose(
                "exec",
                "-T",
                "db",
                "psql",
                "-U",
                "garage",
                "-d",
                "restore_check",
                "-Atc",
                "SELECT count(*) FROM snapshots WHERE data->>'fuelPct' = '38.0'",
            ).strip()
            == "1"
        )
    finally:
        compose("down", "--volumes", "--rmi", "local")
