import time

from fastapi.testclient import TestClient

from backend.main import create_app


def test_locked_window(tmp_path):
    now = int(time.time())
    lock = now - 600
    period = dict(stopped=lock - 60, locked=lock, end=now - 100)
    owner, device = "a" * 40, "b" * 40
    auth = {"Authorization": "Bearer " + device}
    path = "/api/observation"
    with TestClient(
        create_app(False, f"sqlite:///{tmp_path}/test.db", owner, device),
        base_url="https://testserver",
    ) as client:
        assert client.post(path, headers=auth, json=period).status_code == 401
        assert client.post("/api/session", json={"key": owner}).is_success
        for invalid in (
            dict(locked=period["end"]),
            dict(end=now + 300),
            dict(stopped=lock - 86400),
            dict(locked=True),
        ):
            assert client.post(path, json={**period, **invalid}).status_code == 422
        empty = client.post(path, json=period).json()
        assert empty["last"] is None and empty["captured"] == 0
        # Insert in reverse order. Every arrival is later than the observation end.
        for offset, opened in [
            (250, True),
            (120, False),
            (90, None),
            (60, True),
            (30, False),
            (0, True),
            (-15, False),
            (-70, True),
        ]:
            snap = dict(
                dashValid=True,
                airOpeningsKnown=opened is not None,
                trunkKnown=False,
                doorsOpen=opened,
                locked=True,
                fuelPct=0,
            )
            assert client.post(
                "/api/snapshots",
                headers=auth,
                json={"captured": lock + offset, "snapshot": snap},
            ).is_success
        result = client.post(path, json=period)
        assert result.headers["cache-control"] == "no-store"
        data = result.json()
        assert data["beforeLock"] == 1 and data["sameSecond"] == 1
        assert data["captured"] == data["deliveredAfterEnd"] == 5
        assert (
            data["received"] == 0
            and data["first"] == lock + 30
            and data["last"] == lock + 250
        )
        assert data["maxGap"] == 130
        assert data["valid"]["locked"] == 0 and data["valid"]["fuelPct"] == 5
        assert data["changes"]["doorsOpen"] == 1 and data["valid"]["doorsOpen"] == 4
        assert data["comparisons"]["doorsOpen"] == 1
        period["end"] = int(time.time())
        later = client.post(path, json=period).json()
        assert later["received"] == 8 and later["preLockDelivered"] == 3
        assert later["deliveredAfterEnd"] == 0
