import time

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app

OWNER, DEVICE = "o" * 40, "d" * 40
AUTH = {"Authorization": "Bearer " + DEVICE}


def sample(t, **changes):
    data = dict(
        dashValid=True,
        airOpeningsKnown=True,
        trunkKnown=True,
        doorsOpen=False,
        windowsOpen=False,
        roofOpen=False,
        trunkOpen=False,
        fuelPct=0,
        rangeKm=500,
        oilTempC=-999,
        tires={"fl": 2.4, "rr": -1, "warn": 0},
        parked=True,
        speedKmh=0,
        odoKm=133.5,
        locked=True,
        private="discard",
    )
    return dict(captured=t, snapshot={**data, **changes})


def enable_trip_recording(c):
    assert c.post("/api/trip-recording", json={"enabled": True}).is_success


@pytest.fixture
def client(tmp_path):
    app = create_app(False, f"sqlite:///{tmp_path}/test.db", OWNER, DEVICE)
    with TestClient(app, base_url="https://testserver") as c:
        yield c


def test_auth(client):
    assert client.get("/api/dashboard", headers=AUTH).status_code == 401
    assert client.post("/api/session", json={"key": DEVICE}).status_code == 401
    assert client.post("/api/session", json={"key": OWNER}).status_code == 200
    assert (
        client.post("/api/snapshots", json=sample(int(time.time()))).status_code == 401
    )
    assert client.post("/api/demo/reset").status_code in (404, 405)
    assert client.get("/api/dashboard").json()["history"] == []
    client.delete("/api/session")
    assert client.get("/api/dashboard").status_code == 401


def test_short_owner_key(tmp_path):
    app = create_app(False, f"sqlite:///{tmp_path}/short.db", "820411", DEVICE)
    with TestClient(app, base_url="https://testserver") as c:
        assert c.post("/api/session", json={"key": DEVICE}).status_code == 401
        assert c.post("/api/session", json={"key": "820411"}).status_code == 200
    for owner, device in (("", DEVICE), (DEVICE, DEVICE), ("820411", "short")):
        with pytest.raises(RuntimeError):
            create_app(False, f"sqlite:///{tmp_path}/bad.db", owner, device)


def test_snapshot(client):
    t = int(time.time())
    client.post("/api/session", json={"key": OWNER})
    enable_trip_recording(client)

    def send(payload):
        return client.post("/api/snapshots", json=payload, headers=AUTH).status_code

    assert send(sample(t + 60)) == 422
    assert send(sample(t - 90000)) == 422
    assert send(sample(t, windowsOpen=True)) == 200
    assert send(sample(t)) == 409
    assert (
        send(
            sample(
                t - 100,
                doorsOpen=True,
                airOpeningsKnown=False,
                trunkKnown=False,
                dashValid=False,
            )
        )
        == 200
    )
    assert send(sample(t - 120, parked=False, speedKmh=32, odoKm=132)) == 200
    result = client.get("/api/dashboard")
    assert result.headers["cache-control"] == "no-store"
    body = result.json()
    latest, old, _ = body["history"]
    assert latest["captured"] == t
    d = latest["data"]
    assert d["locked"] is None and d["fuelPct"] == 0 and d["oilTempC"] is None
    assert d["tires"]["fl"] == 2.4 and d["tires"]["rr"] is None and "private" not in d
    assert all(
        old["data"][k] is None for k in ("doorsOpen", "trunkOpen", "parked", "rangeKm")
    )
    assert body["alerts"] == [dict(time=t, fields=["windowsOpen"])]
    assert body["trips"][0]["km"] == 1.5


def test_demo(tmp_path):
    with TestClient(create_app(True, f"sqlite:///{tmp_path}/demo.db")) as c:
        assert (
            c.post(
                "/api/snapshots", json=sample(int(time.time())), headers=AUTH
            ).status_code
            == 401
        )
        assert c.post("/api/demo/window").is_success
        assert c.get("/api/dashboard").json()["history"][0]["data"]["windowsOpen"]
        assert c.post("/api/demo/reset").is_success
        assert len(c.get("/api/dashboard").json()["trips"]) == 4


def test_relay():
    import httpx
    from backend.relay import forward
    import json

    def local(r):
        assert r.method == "GET" and r.url.path == "/api/car/snapshot"
        assert r.headers["X-Pin"] == "local-only" and "Authorization" not in r.headers
        return httpx.Response(200, json=sample(0)["snapshot"])

    def remote(r):
        assert (
            r.headers["Authorization"] == "Bearer " + DEVICE
            and "X-Pin" not in r.headers
        )
        assert b"private" not in r.content
        assert json.loads(r.content)["snapshot"]["fuelPct"] == 0
        return httpx.Response(200, json={"ok": True})

    with (
        httpx.Client(transport=httpx.MockTransport(local)) as car,
        httpx.Client(transport=httpx.MockTransport(remote)) as cloud,
    ):
        forward(
            car,
            cloud,
            "http://10.174.189.1:8080",
            "https://example.org",
            "local-only",
            DEVICE,
        )


def test_production_read_only(client):
    assert client.post("/api/session", json={"key": OWNER}).is_success
    for idx, known in enumerate((True, False)):
        data = sample(int(time.time()) - 1 + idx, lockKnown=known, locked=False)
        assert client.post("/api/snapshots", headers=AUTH, json=data).is_success
        view = client.get("/api/dashboard").json()
        assert view["controls"] is None
        assert view["history"][0]["data"]["locked"] is (False if known else None)
    assert client.post(
        "/api/simulation", json={"action": "lock", "revision": "a" * 32}
    ).status_code in (404, 405)


def test_simulation(tmp_path):
    with TestClient(create_app(True, f"sqlite:///{tmp_path}/sim.db")) as c:

        def view():
            return c.get("/api/dashboard").json()

        def send(action, rev):
            return c.post(
                "/api/simulation", json={"action": action, "revision": rev}
            ).status_code

        def rev():
            return view()["history"][0]["data"]["revision"]

        for scenario in ("drive", "offline"):
            assert c.post("/api/demo/" + scenario).is_success
            assert view()["controls"]["actions"] == []
            assert send("lock", rev()) == 409
        c.post("/api/demo/window")
        before = rev()
        assert send("unlock", before) == 422
        assert send("lock", before) == 409
        assert send("closeWindows", before) == 200
        assert send("closeWindows", before) == 409
        assert send("lock", before) == 409
        assert view()["controls"]["actions"] == ["lock"]
        assert send("lock", rev()) == 200
        result = view()
        assert result["history"][0]["data"]["locked"] is True
        assert [i["action"] for i in result["controls"]["history"]] == [
            "lock",
            "closeWindows",
        ]
        assert c.post("/api/demo/reset").is_success
        assert view()["controls"]["history"] == []


def test_check_local(monkeypatch, capsys):
    import httpx
    from backend import relay

    seen = []

    def local(r):
        seen.append((r.method, str(r.url)))
        return httpx.Response(200, json=sample(0)["snapshot"])

    transport = httpx.MockTransport(local)
    factory = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: factory(transport=transport, **kwargs)
    )
    monkeypatch.setenv("CAR_PIN", "secret-local")
    monkeypatch.setenv("CAR_IP", "192.168.1.8")
    monkeypatch.delenv("CLOUD_URL", raising=False)
    monkeypatch.delenv("DEVICE_KEY", raising=False)
    monkeypatch.setattr("sys.argv", ["relay", "--check"])
    relay.main()
    assert seen == [("GET", "http://192.168.1.8:8080/api/car/snapshot")]
    output = capsys.readouterr().out
    assert "油量 有读数" in output and "门锁 未知" in output
    assert "secret-local" not in output and "discard" not in output


def test_observe_local(monkeypatch, capsys):
    import httpx
    from backend import relay

    replies = iter(
        [
            sample(0)["snapshot"],
            sample(0, doorsOpen=True)["snapshot"],
            sample(0, airOpeningsKnown=False)["snapshot"],
            sample(0, doorsOpen=False)["snapshot"],
            None,
            sample(0, doorsOpen=True, lockKnown=True, locked=False)["snapshot"],
            sample(0, doorsOpen=False, lockKnown=True, locked=True)["snapshot"],
        ]
    )
    calls = []

    def car(req):
        calls.append((req.method, str(req.url)))
        body = next(replies)
        if body is None:
            raise httpx.ReadTimeout("secret-local")
        return httpx.Response(200, json=body)

    original = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(car), **kwargs),
    )
    monkeypatch.setenv("CAR_PIN", "secret-local")
    monkeypatch.setenv("CAR_IP", "192.168.1.8")
    monkeypatch.setenv("CLOUD_URL", "https://example.org")
    monkeypatch.setenv("DEVICE_KEY", "secret-cloud")
    monkeypatch.setattr("sys.argv", ["relay", "--observe", "7"])
    pauses = []
    monkeypatch.setattr(relay.time, "sleep", pauses.append)
    relay.main()
    assert calls == [("GET", "http://192.168.1.8:8080/api/car/snapshot")] * 7
    assert pauses == [5] * 6
    out = capsys.readouterr().out
    assert "车门 有效 5/7，变化 2 次" in out
    assert "门锁 有效 2/7，变化 1 次" in out
    assert "恢复 车门 开" in out and "油量 0%" in out
    assert all(
        secret not in out for secret in ("secret", "discard", "192.168", "133.5")
    )


@pytest.mark.parametrize("status", [200, 302, 401, 403])
def test_observe_stop(status):
    from backend.relay import observe
    import httpx

    calls = []

    def car(req):
        calls.append(req)
        return httpx.Response(
            status,
            json=sample(0, speedKmh=2)["snapshot"],
            headers={"Location": "https://example.org"},
        )

    with httpx.Client(transport=httpx.MockTransport(car)) as local:
        assert not observe(local, "http://192.168.1.8:8080", "secret", 3, 5)
    assert len(calls) == 1


@pytest.mark.parametrize("speed", [None, 12, -1])
def test_invalid_parking(client, speed):
    data = sample(int(time.time()), speedKmh=speed)
    data["position"] = {"lat": 30, "lon": 120}
    assert client.post("/api/snapshots", json=data, headers=AUTH).is_success
    client.post("/api/session", json={"key": OWNER})
    view = client.get("/api/dashboard").json()
    assert view["history"][0]["data"]["parked"] is None
    assert view["parking"] is None


def test_relay_to_dashboard(client):
    import httpx
    from backend.relay import forward

    # Fixture follows the Java response, including valid zeros and sentinel values.
    java = dict(
        ts=123,
        ready=True,
        dashValid=True,
        airOpeningsKnown=True,
        trunkKnown=False,
        windowsOpen=True,
        doorsOpen=False,
        roofOpen=False,
        trunkOpen=False,
        parked=True,
        speedKmh=0.0,
        fuelPct=0,
        rangeKm=-1,
        oilTempC=-999,
        tires={"fl": 2.4, "fr": -1},
        forgetAlert="private",
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=java))
    ) as local:
        forward(
            local,
            client,
            "http://192.168.1.8:8080",
            "https://testserver",
            "car-pin",
            DEVICE,
        )
    client.post("/api/session", json={"key": OWNER})
    view = client.get("/api/dashboard").json()
    data = view["history"][0]["data"]
    assert data["trunkOpen"] is None and data["doorsOpen"] is False
    assert data["locked"] is None and data["fuelPct"] == 0 and data["rangeKm"] is None
    assert data["tires"]["fr"] is None and data["tires"]["fl"] == 2.4
    assert view["alerts"][0]["fields"] == ["windowsOpen"]
    assert "forgetAlert" not in data and "ts" not in data
    java["speedKmh"] = False
    assert (
        client.post(
            "/api/snapshots",
            headers=AUTH,
            json={"captured": int(time.time()), "snapshot": java},
        ).status_code
        == 422
    )


def test_probe_endpoints(client):
    beat = {"seq": 1, "uptime": 42, "sent": int(time.time()), "snapshot": True, "detail": ""}
    assert client.post("/api/probe/heartbeat", json=beat).status_code == 401
    response = client.post("/api/probe/heartbeat", headers=AUTH, json=beat)
    assert response.status_code == 200 and response.json()["ok"] is True
    now = response.json()["now"]

    snapshot = sample(now, windowsOpen=True)["snapshot"]
    snapshot["lockCandidateCode"] = 7
    assert (
        client.post(
            "/api/probe/snapshot", headers=AUTH, json={"snapshot": {"dashValid": True}}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/probe/snapshot", headers=AUTH, json={"snapshot": snapshot}
        ).status_code
        == 200
    )

    client.post("/api/session", json={"key": OWNER})
    view = client.get("/api/dashboard").json()
    row = view["history"][0]
    assert row["captured"] == now and row["received"] == now
    assert row["data"]["windowsOpen"] is True
    assert "lockCandidateCode" not in row["data"]
    beats = client.get("/api/probe/heartbeats").json()
    assert beats["items"][0]["seq"] == 1
    assert beats["items"][0]["uptime"] == 42
    assert beats["items"][0]["snapshot"] is True
    assert beats["items"][0]["received"] == now


def test_storage_readiness(client, monkeypatch):
    from sqlalchemy.engine import Engine
    from sqlalchemy.exc import OperationalError

    def unavailable(*args, **kwargs):
        raise OperationalError("query", {}, RuntimeError("sensitive storage details"))

    with monkeypatch.context() as failure:
        failure.setattr(Engine, "connect", unavailable)
        error = client.get("/api/ready")
        assert error.status_code == 503
        assert error.json() == {"detail": "Storage unavailable"}
        assert error.headers["cache-control"] == "no-store"
    assert client.get("/api/ready").json() == {"ok": True}


def test_unverified_lock_code_local_only(capsys):
    import httpx
    from backend.relay import collect, check_fields, forward, LocalSnapshot

    raw = sample(0, lockCandidateCode=17)["snapshot"]

    def remote(req):
        assert b"lockCandidateCode" not in req.content
        return httpx.Response(200, json={"ok": True})

    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=raw))
        ) as local,
        httpx.Client(transport=httpx.MockTransport(remote)) as cloud,
    ):
        snap = collect(local, "http://192.168.1.8:8080", "pin")
        assert snap.clean()["locked"] is None
        check_fields(snap)
        assert "未标定，仅本地） 17" in capsys.readouterr().out
        forward(
            local,
            cloud,
            "http://192.168.1.8:8080",
            "https://example.org",
            "pin",
            DEVICE,
        )
    for bad in (True, "17", -1, {}, 2**32):
        assert (
            LocalSnapshot.model_validate(
                {**raw, "lockCandidateCode": bad}
            ).lockCandidateCode
            is None
        )


@pytest.mark.parametrize(
    "status,reason",
    [(403, "access"), (503, "response"), (200, "invalid"), (0, "connection")],
)
def test_failure_feedback(client, status, reason):
    import httpx
    from backend.relay import forward

    now = int(time.time())
    path = "/api/collection-failures"
    assert (
        client.post(path, json={"attempted": now, "reason": "connection"}).status_code
        == 401
    )
    assert (
        client.post(
            path, json={"attempted": now - 110, "reason": "connection"}, headers=AUTH
        ).status_code
        == 422
    )
    assert (
        client.post(
            path, json={"attempted": now, "reason": "private"}, headers=AUTH
        ).status_code
        == 422
    )
    assert client.post("/api/session", json={"key": OWNER}).is_success
    assert client.post("/api/snapshots", headers=AUTH, json=sample(now - 30)).is_success

    def car(request):
        if not status:
            raise httpx.ConnectError("private")
        return httpx.Response(
            status,
            json={
                "dashValid": False,
                "airOpeningsKnown": False,
                "trunkKnown": False,
                "note": "private",
            },
        )

    with (
        httpx.Client(transport=httpx.MockTransport(car)) as local,
        pytest.raises((httpx.HTTPError, ValueError)),
    ):
        forward(
            local,
            client,
            "http://192.168.1.8:8080",
            "https://testserver",
            "private",
            DEVICE,
        )
    result = client.get("/api/dashboard").json()
    failure = result["relay"]["failure"]
    assert failure["reason"] == reason and "private" not in str(failure)
    assert len(result["history"]) == 1 and result["history"][0]["captured"] == now - 30
    period = {"stopped": now - 90, "locked": now - 60, "end": int(time.time())}
    assert client.post("/api/observation", json=period).json()["failedAttempts"] == 1
    assert client.post("/api/snapshots", headers=AUTH, json=sample(now - 10)).is_success
    assert client.get("/api/dashboard").json()["relay"]["failure"]
    assert client.post(
        "/api/snapshots", headers=AUTH, json=sample(int(time.time()) + 1)
    ).is_success
    assert client.get("/api/dashboard").json()["relay"]["failure"] is None


def test_probe_snapshot_driving_gps_is_kept_but_not_selected_as_parking(client):
    now = int(time.time())
    snap = sample(now)["snapshot"]
    snap["position"] = {"lat": 31.2304, "lon": 121.4737}
    first = client.post("/api/probe/snapshot", json={"snapshot": snap}, headers=AUTH)
    assert first.status_code == 200
    first_now = first.json()["now"]
    client.post("/api/session", json={"key": OWNER})
    view = client.get("/api/dashboard").json()
    assert view["parking"]["data"]["position"] == {
        "lat": 31.2304,
        "lon": 121.4737,
        "label": "",
    }

    # The same location on a moving snapshot must never become a parking spot.
    time.sleep(1.05)  # probe snapshot uses server receive-time as its primary key
    moving = sample(now + 1)["snapshot"]
    moving.update(parked=False, speedKmh=30)
    moving["position"] = {"lat": 31.2, "lon": 121.4}
    second = client.post("/api/probe/snapshot", json={"snapshot": moving}, headers=AUTH)
    assert second.status_code == 200
    second_now = second.json()["now"]
    assert second_now > first_now
    view = client.get("/api/dashboard").json()
    assert view["history"][0]["captured"] == second_now
    assert view["history"][0]["data"]["position"] == {
        "lat": 31.2,
        "lon": 121.4,
        "label": "",
    }
    assert view["parking"]["captured"] == first_now


def test_dashboard_amap_config_requires_login(tmp_path):
    app = create_app(
        False,
        f"sqlite:///{tmp_path}/amap.db",
        OWNER,
        DEVICE,
        "test-amap-key",
        "test-amap-security",
    )
    with TestClient(app, base_url="https://testserver") as c:
        assert c.get("/api/dashboard").status_code == 401
        assert c.post("/api/session", json={"key": OWNER}).is_success
        assert c.get("/api/dashboard").json()["amap"] == {
            "key": "test-amap-key",
            "securityCode": "test-amap-security",
        }


def test_amap_referrer_policy(client):
    page = client.get("/")
    assert page.status_code == 200
    assert page.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert client.get("/api/dashboard").headers["referrer-policy"] == "no-referrer"


def test_live_websocket_is_owner_only(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/api/live"):
            pass
    assert exc.value.code == 4401
    assert client.post("/api/session", json={"key": OWNER}).is_success
    token = client.cookies.get("viewer")
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(
            "/api/live",
            headers={"Cookie": "viewer=" + token, "Origin": "https://evil.example"},
        ):
            pass
    assert exc.value.code == 1008


def test_live_websocket_replaces_polling_and_pushes_snapshot(client):
    client.post("/api/session", json={"key": OWNER})
    token = client.cookies.get("viewer")
    with client.websocket_connect(
        "/api/live", headers={"Cookie": "viewer=" + token}
    ) as ws:
        initial = ws.receive_json()
        assert initial["history"] == []
        t = int(time.time())
        assert client.post(
            "/api/snapshots", json=sample(t), headers=AUTH
        ).is_success
        pushed = ws.receive_json()
        assert pushed["history"][0]["captured"] == t
        assert pushed["parking"] is None
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_change_password_persists_and_revokes_other_sessions(tmp_path):
    url = f"sqlite:///{tmp_path}/password.db"
    app = create_app(False, url, OWNER, DEVICE)
    new = "new-owner-pass-123"
    with TestClient(app, base_url="https://testserver") as c:
        assert c.post("/api/session", json={"key": OWNER}).is_success
        first_token = c.cookies.get("viewer")
        assert c.post("/api/session", json={"key": OWNER}).is_success
        assert c.cookies.get("viewer") != first_token
        assert c.post(
            "/api/password",
            json={"current": "wrong", "new": new},
        ).status_code == 400
        assert c.post(
            "/api/password",
            json={"current": OWNER, "new": "short"},
        ).status_code == 422
        assert c.post(
            "/api/password", json={"current": OWNER, "new": new}
        ).is_success
        # The current browser stays logged in, the other session is revoked.
        assert c.get("/api/dashboard").is_success
        assert c.get(
            "/api/dashboard", headers={"Cookie": "viewer=" + first_token}
        ).status_code == 401
        assert c.post("/api/session", json={"key": OWNER}).status_code == 401
        assert c.post("/api/session", json={"key": new}).is_success

    # A fresh app instance reads the persisted hash, not the old env fallback.
    app2 = create_app(False, url, OWNER, DEVICE)
    with TestClient(app2, base_url="https://testserver") as c:
        assert c.post("/api/session", json={"key": OWNER}).status_code == 401
        assert c.post("/api/session", json={"key": new}).is_success


def test_webauthn_register_login_and_remove(tmp_path, monkeypatch):
    import base64
    import json
    from types import SimpleNamespace

    def b64u(value):
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode()

    def client_data(challenge):
        return b64u(
            json.dumps(
                {
                    "challenge": challenge,
                    "origin": "https://testserver",
                    "type": "webauthn.get",
                }
            ).encode()
        )

    app = create_app(
        False,
        f"sqlite:///{tmp_path}/passkey.db",
        OWNER,
        DEVICE,
        public_origin="https://testserver",
    )
    with TestClient(app, base_url="https://testserver") as c:
        assert c.get("/api/webauthn/status").json() == {
            "available": False,
            "count": 0,
        }
        assert c.post("/api/webauthn/register/options").status_code == 401
        assert c.post("/api/session", json={"key": OWNER}).is_success

        options = c.post("/api/webauthn/register/options").json()
        assert options["rp"]["id"] == "testserver"
        assert options["challenge"]

        def fake_verify_registration(**kwargs):
            assert kwargs["require_user_verification"] is True
            return SimpleNamespace(
                credential_id=b"cred-one",
                credential_public_key=b"public-key-bytes",
                sign_count=0,
            )

        monkeypatch.setattr(
            "backend.main.verify_registration_response", fake_verify_registration
        )
        assert c.post(
            "/api/webauthn/register/verify",
            json={
                "id": b64u(b"cred-one"),
                "rawId": b64u(b"cred-one"),
                "type": "public-key",
                "response": {"clientDataJSON": client_data(options["challenge"])},
            },
        ).is_success
        assert c.get("/api/webauthn/status").json()["available"] is True

        c.post("/api/session", json={"key": OWNER})
        opts = c.post("/api/webauthn/login/options").json()
        assert opts["allowCredentials"][0]["id"] == b64u(b"cred-one")
        assert opts["userVerification"] == "required"

        def fake_verify_authentication(**kwargs):
            assert kwargs["credential_public_key"] == b"public-key-bytes"
            assert kwargs["require_user_verification"] is True
            return SimpleNamespace(new_sign_count=1)

        monkeypatch.setattr(
            "backend.main.verify_authentication_response", fake_verify_authentication
        )
        c.delete("/api/session")
        assert c.get("/api/dashboard").status_code == 401
        assert c.post(
            "/api/webauthn/login/verify",
            json={
                "id": b64u(b"cred-one"),
                "rawId": b64u(b"cred-one"),
                "type": "public-key",
                "response": {
                    "clientDataJSON": client_data(opts["challenge"]),
                    "authenticatorData": "AA",
                    "signature": "AA",
                },
            },
        ).is_success
        assert c.get("/api/dashboard").is_success
        assert c.post("/api/webauthn/remove").is_success
        assert c.get("/api/webauthn/status").json()["available"] is False


def test_trip_details_include_speed_fuel_and_samples(client):
    now = int(time.time())
    c = client
    c.post("/api/session", json={"key": OWNER})
    enable_trip_recording(c)
    posts = [
        sample(now - 600, parked=True, speedKmh=0, odoKm=1000, fuelPct=30, rangeKm=300, outsideTempC=10),
        sample(now - 570, parked=False, speedKmh=30, odoKm=1001, fuelPct=30, rangeKm=298, outsideTempC=11),
        sample(now - 540, parked=False, speedKmh=40, odoKm=1003, fuelPct=29, rangeKm=290, outsideTempC=12),
        sample(now - 510, parked=True, speedKmh=0, odoKm=1004, fuelPct=29, rangeKm=285, outsideTempC=11),
    ]
    positions = [(121.0, 37.0), (121.01, 37.01), (121.02, 37.02), (121.03, 37.03)]
    for p, (lon, lat) in zip(posts, positions):
        p["position"] = {"lat": lat, "lon": lon}
        assert c.post("/api/snapshots", json=p, headers=AUTH).is_success
    t = c.get("/api/dashboard").json()["trips"][0]
    assert t["km"] == 3.0 and t["samples"] == 3
    assert t["maxSpeedKmh"] == 40
    assert t["avgSpeedKmh"] == 180.0
    assert t["fuelStartPct"] == 30 and t["fuelEndPct"] == 29
    assert t["fuelUsedPct"] == 1.0 and t["fuelUsedL"] == 0.9
    assert t["avgL100"] is None  # too short for a reliable L/100km estimate
    assert t["outsideMinC"] == 11 and t["outsideMaxC"] == 12
    assert t["maxGapSec"] == 30
    assert t["idleSec"] == 30 and t["idlePct"] == 50.0
    assert t["accelEvents"] == 0 and t["decelEvents"] == 1
    detail = c.get(f"/api/trip/{t['start']}").json()
    assert detail["start"] == t["start"]
    assert detail["startPosition"]["lat"] == 37.0
    assert detail["position"]["lat"] == 37.03
    assert detail["track"][0]["lat"] == 37.0
    assert len(detail["track"]) == 4


def test_fuel_events_are_detected_and_aggregated(client):
    now = int(time.time())
    c = client
    feeds = [
        (now - 7200, 20, 120, 100),
        (now - 3600, 50, 300, 400),
        (now - 1800, 20, 120, 500),
        (now - 60, 80, 600, 900),
    ]
    for index, (ts, fuel, rng, odo) in enumerate(feeds):
        p = sample(ts, fuelPct=fuel, rangeKm=rng, odoKm=odo)
        if index == len(feeds) - 1:
            p["snapshot"].update(parked=False, speedKmh=30)
        assert c.post("/api/snapshots", json=p, headers=AUTH).is_success
    c.post("/api/session", json={"key": OWNER})
    data = c.get("/api/dashboard").json()["fuel"]
    assert [e["at"] for e in data["events"]] == [now - 3600, now - 60]
    assert data["events"][0]["before_pct"] == 20
    assert data["events"][0]["after_pct"] == 50
    assert data["events"][0]["liters_est"] == 27.0
    assert data["events"][1]["distanceKm"] == 500.0
    assert data["events"][1]["avgL100"] == 10.8
    assert data["summary"]["fills"] == 2
    assert data["summary"]["totalLiters"] == 81.0
    assert data["summary"]["avgL100"] == 10.8
    assert data["summary"]["sinceFillKm"] == 0.0
    assert data["tankCapacityL"] == 90.0
    assert data["series"]


def test_alerts_seen_and_tank_capacity_settings(client):
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success
    assert client.post(
        "/api/snapshots",
        json=sample(now, windowsOpen=True),
        headers=AUTH,
    ).is_success
    view = client.get("/api/dashboard").json()
    assert view["alerts"] and view["alertsSeenAt"] == 0
    assert view["fuel"]["tankCapacityL"] == 90.0
    assert client.post("/api/alerts/seen").is_success
    assert client.get("/api/dashboard").json()["alertsSeenAt"] >= now
    assert client.post("/api/tank-capacity", json={"capacityL": 80}).is_success
    assert client.get("/api/dashboard").json()["fuel"]["tankCapacityL"] == 80.0
    assert client.post("/api/tank-capacity", json={"capacityL": 5}).status_code == 422


def test_pwa_shell_cache_policy(tmp_path):
    from fastapi import FastAPI
    from backend.main import CloudStaticFiles

    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc123.js").write_text("asset")
    (tmp_path / "index.html").write_text("shell")
    (tmp_path / "sw.js").write_text("worker")
    (tmp_path / "manifest.webmanifest").write_text("{}")
    app = FastAPI()
    app.mount("/", CloudStaticFiles(directory=tmp_path, html=True))
    with TestClient(app) as c:
        assert c.get("/").headers["cache-control"] == "no-cache"
        assert c.get("/index.html").headers["cache-control"] == "no-cache"
        assert c.get("/sw.js").headers["cache-control"] == "no-cache"
        assert c.get("/manifest.webmanifest").headers["cache-control"] == "no-cache"
        assert (
            c.get("/assets/index-abc123.js").headers["cache-control"]
            == "public, max-age=31536000, immutable"
        )


def test_daily_stats_tire_and_outside_after_battery_removal(client):
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success
    payload = sample(
        now,
        tires={"fl": 2.4, "fr": 2.5, "rl": 2.3, "rr": 2.2},
        outsideTempC=5.0,
    )
    assert client.post("/api/snapshots", json=payload, headers=AUTH).is_success
    view = client.get("/api/dashboard").json()
    latest = view["history"][0]["data"]
    assert "batteryVoltageV" not in latest
    assert "ignition" not in latest
    day = time.strftime("%Y-%m-%d", time.gmtime(now + 8 * 3600))
    row = next(d for d in view["analytics"]["days"] if d["day"] == day)
    assert row["tire"]["fl"] == 2.4
    assert row["tire"]["fr"] == 2.5
    assert row["outsideTempC"] == 5.0
    assert "battery" not in row


def test_trip_records_and_daily_rollup_survive_snapshot_cleanup(tmp_path):
    import sqlite3

    db = tmp_path / "history.db"
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    now = int(time.time())
    with TestClient(app, base_url="https://testserver") as c:
        assert c.post("/api/session", json={"key": OWNER}).is_success
        enable_trip_recording(c)
        posts = [
            sample(now - 600, parked=True, speedKmh=0, odoKm=1000),
            sample(now - 570, parked=False, speedKmh=30, odoKm=1001),
            sample(now - 540, parked=False, speedKmh=40, odoKm=1003),
            sample(now - 510, parked=True, speedKmh=0, odoKm=1004),
        ]
        for p in posts:
            assert c.post("/api/snapshots", json=p, headers=AUTH).is_success
        day = time.strftime("%Y-%m-%d", time.gmtime((now - 510) + 8 * 3600))
        before = c.get("/api/dashboard").json()
        assert before["trips"][0]["km"] == 3.0
        row = next(d for d in before["analytics"]["days"] if d["day"] == day)
        assert row["km"] == 3.0 and row["tripCount"] == 1
        start = before["trips"][0]["start"]

        # Wipe the raw snapshots as if the 8640-row window had rolled over.
        with sqlite3.connect(db) as db_conn:
            db_conn.execute("DELETE FROM snapshots")
        after = c.get("/api/dashboard").json()
        assert after["trips"] == []
        row = next(d for d in after["analytics"]["days"] if d["day"] == day)
        assert row["km"] == 3.0 and row["tripCount"] == 1
        detail = c.get(f"/api/trip/{start}")
        assert detail.status_code == 200 and detail.json()["km"] == 3.0


def test_maintenance_reminder_defaults_and_due_state(client):
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success
    assert client.post("/api/snapshots", json=sample(now, odoKm=12345), headers=AUTH).is_success
    data = client.get("/api/dashboard").json()["maintenance"]
    assert data["lastOdoKm"] is None and data["intervalKm"] == 10000
    assert data["currentOdoKm"] == 12345
    assert client.post("/api/maintenance", json={"lastOdoKm": 12000, "intervalKm": 5000}).is_success
    data = client.get("/api/dashboard").json()["maintenance"]
    assert data["nextOdoKm"] == 17000
    assert data["remainingKm"] == 4655
    assert data["due"] is False and data["soon"] is False
    assert client.post("/api/maintenance", json={"lastOdoKm": 12000, "intervalKm": 100}).status_code == 422
    assert client.post("/api/maintenance", json={"lastOdoKm": 11000, "intervalKm": 1000}).is_success
    data = client.get("/api/dashboard").json()["maintenance"]
    assert data["remainingKm"] == -345 and data["due"] is True


def test_parking_history_uses_persisted_trip_endpoints(client):
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success
    enable_trip_recording(client)
    posts = [
        sample(now - 100, parked=True, odoKm=100, position={"lat": 37.0, "lon": 121.0}),
        sample(now - 70, parked=False, speedKmh=20, odoKm=101, position={"lat": 37.01, "lon": 121.01}),
        sample(now - 40, parked=True, speedKmh=0, odoKm=102, position={"lat": 37.02, "lon": 121.02}),
    ]
    for p in posts:
        assert client.post("/api/snapshots", json=p, headers=AUTH).is_success
    history = client.get("/api/dashboard").json()["parkingHistory"]
    assert history[0]["lat"] == 37.02
    # Same location again is deduped, not repeated in the list.
    assert client.post(
        "/api/snapshots",
        json=sample(now - 30, parked=True, odoKm=102, position={"lat": 37.02, "lon": 121.02}),
        headers=AUTH,
    ).is_success
    again = client.get("/api/dashboard").json()["parkingHistory"]
    assert sum(1 for h in again if abs(h["lat"] - 37.02) < 1e-6) == 1
    # A second completed trip adds its distinct destination with its own end time.
    for p in [
        sample(now - 25, parked=False, speedKmh=20, odoKm=103, position={"lat": 37.03, "lon": 121.03}),
        sample(now - 20, parked=True, speedKmh=0, odoKm=104, position={"lat": 37.04, "lon": 121.04}),
    ]:
        assert client.post("/api/snapshots", json=p, headers=AUTH).is_success
    more = client.get("/api/dashboard").json()["parkingHistory"]
    assert more[0]["lat"] == 37.04 and more[0]["time"] == now - 20
    assert any(abs(h["lat"] - 37.02) < 1e-6 for h in more)


def test_parking_history_soft_delete_hides_only_the_place(tmp_path):
    import sqlite3

    db = tmp_path / "parking-place-delete.db"
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    now = int(time.time())
    with TestClient(app, base_url="https://testserver") as c:
        assert c.post("/api/session", json={"key": OWNER}).is_success
        enable_trip_recording(c)
        posts = [
            sample(now - 120, parked=True, odoKm=100, position={"lat": 37.0, "lon": 121.0}),
            sample(now - 90, parked=False, speedKmh=20, odoKm=101, position={"lat": 37.01, "lon": 121.01}),
            sample(now - 60, parked=True, odoKm=102, position={"lat": 37.02, "lon": 121.02}),
            sample(now - 30, parked=False, speedKmh=20, odoKm=103, position={"lat": 37.03, "lon": 121.03}),
            sample(now - 10, parked=True, odoKm=104, position={"lat": 37.04, "lon": 121.04}),
        ]
        for post in posts:
            assert c.post("/api/snapshots", json=post, headers=AUTH).is_success

        before = c.get("/api/dashboard").json()
        target = before["parkingHistory"][0]
        assert abs(target["lat"] - 37.04) < 1e-6
        trip_starts = [trip["start"] for trip in before["trips"]]
        assert trip_starts

        response = c.request(
            "DELETE",
            "/api/parking-place",
            json={"lat": target["lat"], "lon": target["lon"]},
        )
        assert response.status_code == 200 and response.json()["ok"] is True
        after = c.get("/api/dashboard").json()
        assert not any(
            abs(item["lat"] - 37.04) < 1e-6 and abs(item["lon"] - 121.04) < 1e-6
            for item in after["parkingHistory"]
        )
        assert any(abs(item["lat"] - 37.02) < 1e-6 for item in after["parkingHistory"])
        assert [trip["start"] for trip in after["trips"]] == trip_starts
        assert after["parking"]["data"]["position"]["lat"] == 37.04
        assert after["history"][0]["data"]["position"]["lat"] == 37.04
        assert c.request(
            "DELETE",
            "/api/parking-place",
            json={"lat": target["lat"], "lon": target["lon"]},
        ).is_success
        assert c.request(
            "DELETE", "/api/parking-place", json={"lat": 100, "lon": 0}
        ).status_code == 422

    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT deleted_at FROM parking_place_deletions WHERE place = ?",
            ("37.0400,121.0400",),
        ).fetchone()
        assert row is not None and row[0] is not None
        assert conn.execute("SELECT count(*) FROM snapshots").fetchone()[0] == len(posts)
        assert conn.execute("SELECT count(*) FROM trip_records").fetchone()[0] >= 1


def test_week_summary_mileage_fuel_and_estimated_range(client):
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success
    enable_trip_recording(client)
    posts = [
        sample(now - 180, parked=True, speedKmh=0, odoKm=1000, fuelPct=60, rangeKm=500),
        sample(now - 150, parked=False, speedKmh=50, odoKm=1050, fuelPct=55, rangeKm=450),
        sample(now - 120, parked=False, speedKmh=50, odoKm=1100, fuelPct=50, rangeKm=400),
        sample(now - 90, parked=True, speedKmh=0, odoKm=1100, fuelPct=50, rangeKm=400),
    ]
    for p in posts:
        assert client.post("/api/snapshots", json=p, headers=AUTH).is_success
    week = client.get("/api/dashboard").json()["analytics"]["week"]
    assert week["km"] == 50.0
    assert week["fuelStartPct"] == 60.0 and week["fuelEndPct"] == 50.0
    assert week["fuelUsedL"] == 9.0
    assert week["avgL100"] == 18.0
    assert week["estimatedRangeKm"] == 250


def test_low_fuel_and_tire_crossing_alerts(client):
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success
    good = sample(now - 60, parked=True, fuelPct=30, tires={"fl": 2.4, "fr": 2.4, "rl": 2.4, "rr": 2.4})
    low = sample(now - 30, parked=True, fuelPct=15, tires={"fl": 1.9, "fr": 2.4, "rl": 2.4, "rr": 2.4})
    assert client.post("/api/snapshots", json=good, headers=AUTH).is_success
    assert client.get("/api/dashboard").json()["alerts"] == []
    assert client.post("/api/snapshots", json=low, headers=AUTH).is_success
    alerts = client.get("/api/dashboard").json()["alerts"]
    messages = {a["message"] for a in alerts if a.get("message")}
    assert any("油量偏低" in m for m in messages)
    assert any("左前胎压偏低" in m for m in messages)
    assert all(a["time"] == now - 30 for a in alerts)


def test_tire_trend_and_slow_leak_hint_from_daily_aggregates(tmp_path):
    import json
    import sqlite3
    from datetime import date

    db = tmp_path / "tire.db"
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    now = int(time.time())
    today = date(*time.gmtime(now + 8 * 3600)[:3])
    with TestClient(app, base_url="https://testserver") as c:
        assert c.post("/api/session", json={"key": OWNER}).is_success
        with sqlite3.connect(db) as conn:
            for back, fl in ((2, 2.4), (1, 2.3), (0, 2.2)):
                day = date.fromordinal(today.toordinal() - back).isoformat()
                conn.execute(
                    "insert into daily_stats (day,tire_sum,tire_count,tire_min,outside_sum,"
                    "outside_count,battery_sum,battery_count,battery_min,battery_max,samples,updated_at) "
                    "values (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        day,
                        json.dumps({"fl": fl, "fr": 2.4, "rl": 2.4, "rr": 2.4}),
                        json.dumps({"fl": 1, "fr": 1, "rl": 1, "rr": 1}),
                        json.dumps({"fl": fl, "fr": 2.4, "rl": 2.4, "rr": 2.4}),
                        15.0,
                        1,
                        0.0,
                        0,
                        None,
                        None,
                        1,
                        now,
                    ),
                )
        tire = c.get("/api/dashboard").json()["analytics"]["tire"]
        assert tire["daysWithData"] == 3
        assert tire["wheels"]["fl"]["delta"] == -0.2
        assert tire["wheels"]["fr"]["delta"] == 0.0
        assert tire["suspects"] == ["fl"]


def test_trip_oil_warmup_measurement(client):
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success
    enable_trip_recording(client)
    posts = [
        sample(now - 180, parked=True, speedKmh=0, odoKm=1000, oilTempC=33),
        sample(now - 150, parked=False, speedKmh=20, odoKm=1010, oilTempC=45),
        sample(now - 120, parked=False, speedKmh=40, odoKm=1030, oilTempC=60),
        sample(now - 90, parked=False, speedKmh=45, odoKm=1040, oilTempC=70),
        sample(now - 60, parked=False, speedKmh=30, odoKm=1045, oilTempC=75),
        sample(now - 30, parked=True, speedKmh=0, odoKm=1050, oilTempC=78),
    ]
    for p in posts:
        assert client.post("/api/snapshots", json=p, headers=AUTH).is_success
    trip = client.get("/api/dashboard").json()["trips"][0]
    assert trip["oilStartC"] == 45
    assert trip["oilWarmupSec"] == 60


def test_week_fuel_average_excludes_mileage_before_fuel_tracking(tmp_path):
    import json as _json
    import sqlite3
    from datetime import date, timedelta

    db = tmp_path / "week.db"
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    now = int(time.time())
    with TestClient(app, base_url="https://testserver") as c:
        assert c.post("/api/session", json={"key": OWNER}).is_success
        enable_trip_recording(c)
        # A new-day trip is the first day with a fuel reading: 0.9 L over 4 km.
        posts = [
            sample(now - 150, parked=True, speedKmh=0, odoKm=1000, fuelPct=57, rangeKm=400),
            sample(now - 120, parked=False, speedKmh=20, odoKm=1000, fuelPct=57, rangeKm=400),
            sample(now - 90, parked=True, speedKmh=0, odoKm=1004, fuelPct=56, rangeKm=390),
        ]
        for p in posts:
            assert c.post("/api/snapshots", json=p, headers=AUTH).is_success
        today = date(*time.gmtime(now + 8 * 3600)[:3])
        yday = (today - timedelta(days=1)).isoformat()
        # 今天本地时间过去的秒数；昨天中午总落在本周（周五跑）且早于今天燃油记录。
        local_seconds = (now + 8 * 3600) % 86400
        yday_noon = now - local_seconds - 86400 + 12 * 3600
        for day in (yday,):
            with sqlite3.connect(db) as conn:
                conn.execute(
                    "insert into trip_records(start,end,km,payload,recorded) values(?,?,?,?,?)",
                    (yday_noon, yday_noon + 600, 100.0, _json.dumps({}), now),
                )
        week = c.get("/api/dashboard").json()["analytics"]["week"]
        assert week["km"] == 104.0
        assert week["fuelKm"] == 4.0
        assert week["avgL100"] == 22.5
        assert week["estimatedRangeKm"] == 224


def test_trip_recording_is_opt_in_and_pausable(client):
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success

    def trip(end, odo):
        posts = [
            sample(end - 60, parked=True, speedKmh=0, odoKm=odo),
            sample(end - 40, parked=False, speedKmh=30, odoKm=odo + 1),
            sample(end - 20, parked=False, speedKmh=30, odoKm=odo + 2),
            sample(end, parked=True, speedKmh=0, odoKm=odo + 3),
        ]
        for payload in posts:
            assert client.post("/api/snapshots", json=payload, headers=AUTH).is_success
        return end - 40

    initial = client.get("/api/dashboard").json()
    assert initial["tripRecording"] == {"enabled": False, "since": None}
    assert initial["trips"] == []

    old_start = trip(now - 3600, 1000)
    assert client.get("/api/dashboard").json()["trips"] == []
    assert client.get(f"/api/trip/{old_start}").status_code == 404

    time.sleep(1.05)
    enable_trip_recording(client)
    enabled = client.get("/api/dashboard").json()
    assert enabled["tripRecording"]["enabled"] is True
    assert enabled["tripRecording"]["since"] is not None
    assert enabled["trips"] == []  # explicitly enabling does not backfill old trips
    assert client.get(f"/api/trip/{old_start}").status_code == 404

    new_start = trip(now - 300, 2000)
    recorded = client.get("/api/dashboard").json()
    assert [item["start"] for item in recorded["trips"]] == [new_start]
    assert client.get(f"/api/trip/{new_start}").is_success

    assert client.post("/api/trip-recording", json={"enabled": False}).is_success
    paused = client.get("/api/dashboard").json()
    assert paused["tripRecording"]["enabled"] is False
    assert [item["start"] for item in paused["trips"]] == [new_start]
    paused_start = trip(now - 60, 3000)
    assert [
        item["start"] for item in client.get("/api/dashboard").json()["trips"]
    ] == [new_start]

    time.sleep(1.05)
    enable_trip_recording(client)
    after = client.get("/api/dashboard").json()
    assert [item["start"] for item in after["trips"]] == [new_start]
    assert client.get(f"/api/trip/{paused_start}").status_code == 404


def test_trip_soft_delete_keeps_row_and_hides_it(tmp_path):
    import sqlite3

    db = tmp_path / "deleted-trip.db"
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    now = int(time.time())
    with TestClient(app, base_url="https://testserver") as c:
        assert c.post("/api/session", json={"key": OWNER}).is_success
        enable_trip_recording(c)
        posts = [
            sample(now - 180, parked=True, speedKmh=0, odoKm=1000),
            sample(now - 150, parked=False, speedKmh=30, odoKm=1001),
            sample(now - 120, parked=False, speedKmh=30, odoKm=1002),
            sample(now - 90, parked=True, speedKmh=0, odoKm=1004),
        ]
        for payload in posts:
            assert c.post("/api/snapshots", json=payload, headers=AUTH).is_success

        before = c.get("/api/dashboard").json()
        trip = before["trips"][0]
        day = time.strftime("%Y-%m-%d", time.gmtime((now - 90) + 8 * 3600))
        before_day = next(row for row in before["analytics"]["days"] if row["day"] == day)
        assert before_day["tripCount"] == 1 and before_day["km"] == 3.0

        deleted = c.delete(f"/api/trip/{trip['start']}")
        assert deleted.is_success and deleted.json()["ok"] is True
        after = c.get("/api/dashboard").json()
        assert after["trips"] == []
        after_day = next(row for row in after["analytics"]["days"] if row["day"] == day)
        assert after_day["tripCount"] == 0 and after_day["km"] == 0.0
        assert c.get(f"/api/trip/{trip['start']}").status_code == 404
        assert c.delete(f"/api/trip/{trip['start']}").is_success
        assert c.delete("/api/trip/123").status_code == 404
        assert c.get("/api/dashboard").json()["trips"] == []

    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT deleted_at FROM trip_records WHERE start = ?", (trip["start"],)
        ).fetchone()
    assert row is not None and row[0] is not None


def test_trip_soft_delete_migrates_existing_database(tmp_path):
    import sqlite3

    db = tmp_path / "legacy.db"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE trip_records ("
            "start BIGINT PRIMARY KEY, end BIGINT NOT NULL, km FLOAT NOT NULL, "
            "payload JSON NOT NULL, recorded BIGINT NOT NULL)"
        )
    app = create_app(False, f"sqlite:///{db}", OWNER, DEVICE)
    with TestClient(app, base_url="https://testserver"):
        pass
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(trip_records)")}
    assert "deleted_at" in columns


def test_pwa_icons_use_vw_logo():
    import json
    import struct
    from pathlib import Path

    public = Path(__file__).resolve().parents[1] / "frontend" / "public"
    manifest = json.loads((public / "manifest.webmanifest").read_text())
    icons = {icon["src"]: icon for icon in manifest["icons"]}
    expected = {
        "/vw-192.png": ((192, 192), "any"),
        "/vw-512.png": ((512, 512), "any"),
        "/vw-maskable-512.png": ((512, 512), "maskable"),
    }
    assert set(icons) == set(expected)
    for src, (size, purpose) in expected.items():
        assert icons[src]["sizes"] == f"{size[0]}x{size[1]}"
        assert icons[src]["purpose"] == purpose
        png = (public / src.lstrip("/")).read_bytes()
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", png[16:24]) == size
    assert (public / "vw-180.png").exists()
    html = (public.parent / "index.html").read_text()
    assert 'rel="apple-touch-icon" sizes="180x180" href="/vw-180.png"' in html
    assert 'rel="icon" type="image/svg+xml" href="/vw.svg"' in html


def test_probe_snapshot_batch_uses_original_times_and_dedupes(client):
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success
    enable_trip_recording(client)
    t0 = now - 600
    items = [
        {"captured": t0, "snapshot": sample(t0, parked=False, speedKmh=20, odoKm=100, fuelPct=50)["snapshot"]},
        {"captured": t0 + 60, "snapshot": sample(t0 + 60, parked=False, speedKmh=30, odoKm=102, fuelPct=50)["snapshot"]},
        {"captured": t0 + 120, "snapshot": sample(t0 + 120, parked=True, speedKmh=0, odoKm=104, fuelPct=50)["snapshot"]},
    ]
    r = client.post("/api/probe/snapshots", json={"items": items}, headers=AUTH)
    assert r.status_code == 200 and r.json()["accepted"] == 3
    view = client.get("/api/dashboard").json()
    assert view["history"][0]["captured"] == t0 + 120
    trip = view["trips"][0]
    assert trip["start"] == t0 and trip["end"] == t0 + 120 and trip["km"] == 4.0
    again = client.post("/api/probe/snapshots", json={"items": items[:1]}, headers=AUTH).json()
    assert again["accepted"] == 0 and again["duplicates"] == 1
    old = {"captured": now - 4 * 86400, "snapshot": sample(now - 4 * 86400)["snapshot"]}
    rejected = client.post("/api/probe/snapshots", json={"items": [old]}, headers=AUTH).json()
    assert rejected["accepted"] == 0 and rejected["rejected"] == 1


def test_parking_missing_flags_latest_parked_without_position(client):
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success
    assert client.post("/api/snapshots", json=sample(now - 90, position={"lat": 37.0, "lon": 121.0}), headers=AUTH).is_success
    first = client.get("/api/dashboard").json()
    assert first["parkingMissing"] is None
    # Arrive underground: status says parked but GNSS position is missing.
    assert client.post("/api/snapshots", json=sample(now - 30, parked=True, position=None), headers=AUTH).is_success
    view = client.get("/api/dashboard").json()
    assert view["parking"]["captured"] == now - 90
    assert view["parkingMissing"]["captured"] == now - 30
    assert view["parkingMissing"]["lastLocated"] == now - 90


def test_probe_batch_rebases_unsynced_boot_relative_clock(client):
    # Car has no RTC after boot: snapshot.ts is uptime seconds, e.g. 311834.
    now = int(time.time())
    assert client.post("/api/session", json={"key": OWNER}).is_success
    a = sample(now)["snapshot"]
    b = sample(now)["snapshot"]
    r = client.post(
        "/api/probe/snapshots",
        json={"items": [{"captured": 311834, "snapshot": a}, {"captured": 311864, "snapshot": b}]},
        headers=AUTH,
    )
    assert r.status_code == 200 and r.json()["accepted"] == 2
    view = client.get("/api/dashboard").json()
    assert view["history"][0]["captured"] - view["history"][1]["captured"] == 30
    assert 0 <= view["now"] - view["history"][0]["captured"] <= 3
