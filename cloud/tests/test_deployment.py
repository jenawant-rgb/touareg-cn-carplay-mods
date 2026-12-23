"""Opt-in production-path test with a private local PostgreSQL cluster and TLS."""

import os
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

from backend.relay import forward

pytestmark = pytest.mark.skipif(
    os.environ.get("GARAGE_TEST_PG") != "1",
    reason="set GARAGE_TEST_PG=1 for local PostgreSQL + TLS",
)
ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def cluster(work):
    # No inherited database URL, TCP listener, or user credentials.
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    data = work / "pg"

    def run(*cmd):
        subprocess.run(cmd, env=env, check=True, stdout=subprocess.DEVNULL, timeout=40)

    run(
        "initdb",
        "-D",
        str(data),
        "--auth-local=peer",
        "--auth-host=reject",
        "--locale=C",
        "-E",
        "UTF8",
    )
    ctl = ("pg_ctl", "-D", str(data), "-w", "-t", "20")
    run(
        *ctl,
        "-l",
        str(work / "pg.log"),
        "-o",
        f"-c listen_addresses='' -k {work}",
        "start",
    )
    try:
        yield f"postgresql+psycopg:///postgres?host={work}"
    finally:
        run(*ctl, "stop", "-m", "fast")


@contextmanager
def serve(work, db, owner, device):
    cert, key = work / "cert.pem", work / "key.pem"
    env = dict(
        {k: v for k, v in os.environ.items() if not k.startswith(("PG", "UVICORN_"))},
        DATABASE_URL=db,
        OWNER_KEY=owner,
        DEVICE_KEY=device,
        DEMO="0",
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        origin = f"https://127.0.0.1:{sock.getsockname()[1]}"
        fd = sock.fileno()
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.main:app",
                "--factory",
                "--fd",
                str(fd),
                "--ssl-certfile",
                str(cert),
                "--ssl-keyfile",
                str(key),
                "--no-access-log",
            ],
            cwd=ROOT,
            env=env,
            pass_fds=(fd,),
        )
        try:
            with httpx.Client(
                base_url=origin,
                verify=ssl.create_default_context(cafile=str(cert)),
                trust_env=False,
                timeout=3,
            ) as c:
                for _ in range(100):
                    if proc.poll() is not None:
                        pytest.fail("Local API exited during startup")
                    try:
                        if c.get("/api/ready").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.1)
                else:
                    pytest.fail("Local HTTPS service did not become ready")
                yield c, origin
        finally:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def test_private_deployment():
    for command in ("initdb", "pg_ctl", "openssl"):
        assert shutil.which(command), f"Missing {command}"
    assert (ROOT / "frontend/dist/index.html").exists(), "Build frontend first"
    owner, device = secrets.token_hex(32), secrets.token_hex(32)
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="garage-") as tmp:
        work = Path(tmp)
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=localhost",
                "-addext",
                "subjectAltName=IP:127.0.0.1",
                "-keyout",
                str(work / "key.pem"),
                "-out",
                str(work / "cert.pem"),
            ],
            check=True,
            stderr=subprocess.DEVNULL,
        )
        with cluster(work) as db:
            with serve(work, db, owner, device) as (c, origin):
                assert "<title>云·途锐</title>" in c.get("/").text
                manifest = c.get("/manifest.webmanifest").json()
                assert manifest["name"] == manifest["short_name"] == "云·途锐"
                assert c.get("/api/ready").json() == {"ok": True}
                auth = {"Authorization": "Bearer " + device}
                assert c.get("/api/dashboard", headers=auth).status_code == 401
                assert c.post("/api/session", json={"key": device}).status_code == 401
                login = c.post("/api/session", json={"key": owner})
                assert login.is_success
                cookie = login.headers["set-cookie"].lower()
                assert all(
                    flag in cookie for flag in ("secure", "httponly", "samesite=strict")
                )
                old = c.cookies["viewer"]
                assert c.get("/api/dashboard").json()["freshness"] == "empty"
                snap = dict(
                    dashValid=True,
                    airOpeningsKnown=True,
                    trunkKnown=True,
                    parked=True,
                    windowsOpen=True,
                    doorsOpen=False,
                    speedKmh=0,
                    fuelPct=15,
                )
                delayed = {"captured": int(time.time()) - 300, "snapshot": snap}
                assert c.post("/api/snapshots", json=delayed).status_code == 401
                assert c.post("/api/snapshots", headers=auth, json=delayed).is_success
                assert (
                    c.post("/api/snapshots", headers=auth, json=delayed).status_code
                    == 409
                )
                assert c.get("/api/dashboard").json()["freshness"] == "stale"
                with httpx.Client(
                    transport=httpx.MockTransport(
                        lambda _: httpx.Response(
                            200, json={**snap, "windowsOpen": False}
                        )
                    )
                ) as vehicle:
                    forward(
                        vehicle,
                        c,
                        "http://192.168.1.8:8080",
                        origin,
                        "test-only",
                        device,
                    )
                response = c.get("/api/dashboard")
                assert response.headers["cache-control"] == "no-store"
                assert response.json()["freshness"] == "recent"
                assert response.json()["controls"] is None
                check_time = int(time.time())
                observation = c.post(
                    "/api/observation",
                    json={
                        "stopped": check_time - 350,
                        "locked": check_time - 120,
                        "end": check_time,
                    },
                ).json()
                assert observation["captured"] == 1
                assert observation["received"] == 2
                assert observation["preLockDelivered"] == 1
                assert c.post("/api/simulation", json={}).status_code in (404, 405)
            with serve(work, db, owner, device) as (c, _):
                assert (
                    c.get(
                        "/api/dashboard", headers={"Cookie": "viewer=" + old}
                    ).status_code
                    == 401
                )
                assert c.post("/api/session", json={"key": owner}).is_success
                view = c.get("/api/dashboard").json()
                assert [r["data"]["windowsOpen"] for r in view["history"]] == [
                    False,
                    True,
                ]
                assert view["alerts"] == [
                    {"time": delayed["captured"], "fields": ["windowsOpen"]}
                ]
                assert c.delete("/api/session").is_success
                assert c.get("/api/dashboard").status_code == 401
