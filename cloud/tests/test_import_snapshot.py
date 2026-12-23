import importlib
from datetime import datetime, timezone
from pathlib import Path
import sys
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import import_snapshot as imp
from backend.main import create_app


def exported(tmp_path, monkeypatch, age=180):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "tools/shortcuts")
    )
    module = importlib.import_module("build_snapshot_export")
    actions = module.workflow()["WFWorkflowActions"]
    names = [
        a["WFWorkflowActionIdentifier"].removeprefix("is.workflow.actions.")
        for a in actions
    ]
    assert names == ["date", "format.date", "downloadurl", "detect.dictionary"] + [
        "getvalueforkey"
    ] * 14 + ["gettext", "setitemname", "documentpicker.save", "exit"]
    args = [a["WFWorkflowActionParameters"] for a in actions]
    assert (
        args[2]["WFHTTPMethod"] == "GET"
        and args[2]["WFURL"] == "http://touareg.local:6001/snapshot"
    )
    assert args[-2]["WFAskWhereToSave"] and not args[-2]["WFSaveFileOverwrite"]
    assert args[-2]["WFInput"]["Value"]["OutputUUID"] == args[-3]["UUID"]
    assert args[-3]["WFInput"]["Value"]["OutputUUID"] == args[-4]["UUID"]
    assert tuple(a["WFDictionaryKey"] for a in args[4:-4]) == imp.KEYS[1:]
    t = int(time.time()) - age
    values = {args[1]["UUID"]: datetime.fromtimestamp(t, timezone.utc).isoformat()}
    numbers = [
        "1",
        "false",
        "是",
        "false",
        "0",
        "0",
        "1",
        "1",
        "0",
        "-1",
        "0",
        "20345.1",
        "19.5",
        "",
    ]
    values.update({a["UUID"]: n for a, n in zip(args[4:-4], numbers, strict=True)})
    template = args[-4]["WFTextActionText"]["Value"]
    text = template["string"]
    for pos, ref in sorted(
        template["attachmentsByRange"].items(),
        key=lambda pair: int(pair[0][1:].split(",")[0]),
        reverse=True,
    ):
        offset = int(pos[1:].split(",")[0])
        assert text[offset] == "\ufffc"
        text = text[:offset] + values[ref["OutputUUID"]] + text[offset + 1 :]
    path = tmp_path / "export.txt"
    path.write_text(text, encoding="utf-8-sig")
    return path, t


def test_round_trip(tmp_path, monkeypatch, capsys):
    path, t = exported(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["import_snapshot", str(path)])
    monkeypatch.setenv("CLOUD_URL", "https://testserver")
    monkeypatch.setenv("DEVICE_KEY", "d" * 40)
    calls = []
    with TestClient(
        create_app(False, f"sqlite:///{tmp_path}/data.db", "o" * 40, "d" * 40),
        base_url="https://testserver",
    ) as client:

        class Adapter:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def post(self, url, **kwargs):
                calls.append(url)
                return client.post(url, **kwargs)

        monkeypatch.setattr(httpx, "Client", lambda **kw: Adapter())
        imp.main()
        assert not calls
        assert "仅本地预览" in capsys.readouterr().out
        sys.argv.append("--upload")
        imp.main()
        assert calls == ["https://testserver/api/snapshots"]
        client.post("/api/session", json={"key": "o" * 40})
        dashboard = client.get("/api/dashboard").json()
        assert dashboard["freshness"] == "stale"
        row = dashboard["history"][0]
        assert row["captured"] == t
        d = row["data"]
        assert d["doorsOpen"] is None and d["trunkOpen"] is True
        assert d["locked"] is None and d["position"] is None
        assert d["fuelPct"] == 0 and d["rangeKm"] is None
        with pytest.raises(SystemExit):
            imp.main()
        assert "409" in capsys.readouterr().err


def test_reject_file(tmp_path, monkeypatch):
    path, _ = exported(tmp_path, monkeypatch, age=90000)
    monkeypatch.setattr(sys, "argv", ["import_snapshot", str(path), "--upload"])
    monkeypatch.setattr(httpx, "Client", lambda **kw: pytest.fail("unexpected network"))
    with pytest.raises(SystemExit):
        imp.main()
    original = path.read_text()
    for bad in [
        original + "\nVIN=private",
        original.replace("dashValid=1", "dashValid=???"),
        original.replace("+00:00", ""),
        "x" * 4097,
        original.replace("speedKmh=0", "speedKmh=NaN"),
    ]:
        path.write_text(bad)
        with pytest.raises(ValueError):
            imp.parse_file(path)
