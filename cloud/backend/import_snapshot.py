"""Review a structured iPhone snapshot offline. Upload only with --upload."""

import argparse
from datetime import datetime
import os
from pathlib import Path
import re
import time

import httpx

from .main import Snapshot
from .relay import FIELDS, describe, validate_server

FLAGS = ("dashValid", "airOpeningsKnown", "trunkKnown")
STATES = ("doorsOpen", "windowsOpen", "roofOpen", "trunkOpen", "parked")
NUMBERS = ("fuelPct", "rangeKm", "speedKmh", "odoKm", "outsideTempC", "cabinTempC")
KEYS = ("captured",) + FLAGS + STATES + NUMBERS
BOOL = {
    "true": True,
    "false": False,
    "1": True,
    "0": False,
    "是": True,
    "否": False,
    "真": True,
    "假": False,
}


def parse_file(path):
    with path.open("rb") as file:
        data = file.read(4097)
    if len(data) > 4096:
        raise ValueError
    rows = data.decode("utf-8-sig").splitlines()
    if len(rows) != len(KEYS) + 1 or rows[0] != "TOUAREG-SNAPSHOT-1":
        raise ValueError
    fields = {}
    for key, line in zip(KEYS, rows[1:]):
        if not line.startswith(key + "="):
            raise ValueError
        raw = line[len(key) + 1 :].strip()
        if key == "captured":
            if not re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-][0-9]{2}:[0-9]{2})",
                raw,
            ):
                raise ValueError
            captured = int(datetime.fromisoformat(raw).timestamp())
        elif key in FLAGS + STATES:
            if not raw and key in STATES:
                fields[key] = None
            elif raw.lower() in BOOL:
                fields[key] = BOOL[raw.lower()]
            else:
                raise ValueError
        elif raw in ("", "null"):
            fields[key] = None
        elif re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", raw):
            fields[key] = float(raw)
        else:
            raise ValueError
    snapshot = Snapshot.model_validate(fields)
    clean = snapshot.clean()
    if not any(clean[k] is not None for k in STATES + NUMBERS):
        raise ValueError
    return {
        "captured": captured,
        "snapshot": {
            **{k: fields[k] for k in FLAGS},
            **{k: clean[k] for k in STATES + NUMBERS},
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args()
    try:
        payload = parse_file(args.file)
    except (OSError, ValueError, OverflowError):
        parser.error("无法读取有效快照。请使用原始导出文件并核对时间和字段格式。")
    captured = payload["captured"]
    print("采集时间", datetime.fromtimestamp(captured).astimezone().isoformat())
    for key, label in FIELDS.items():
        print(label, describe(key, payload["snapshot"].get(key)))
    for key, label, unit in (
        ("rangeKm", "续航", "km"),
        ("odoKm", "里程", "km"),
        ("outsideTempC", "车外温度", "°C"),
        ("cabinTempC", "车内温度", "°C"),
    ):
        value = payload["snapshot"][key]
        print(label, "未知" if value is None else f"{value:g} {unit}")
    if not args.upload:
        print("仅本地预览，未上传。")
        return
    now = int(time.time())
    if not now - 86400 <= captured <= now + 5:
        parser.error("采集时间超出允许范围，请核对手机时间。")
    try:
        server = validate_server(os.getenv("CLOUD_URL", ""))
    except ValueError:
        parser.error("请设置 CLOUD_URL 为 HTTPS 源站。")
    token = os.getenv("DEVICE_KEY", "")
    if len(token) < 32:
        parser.error("缺少有效的 DEVICE_KEY。")
    try:
        with httpx.Client(timeout=10, trust_env=False) as client:
            res = client.post(
                server + "/api/snapshots",
                headers={"Authorization": "Bearer " + token},
                json=payload,
            )
            res.raise_for_status()
    except httpx.HTTPStatusError as exc:
        parser.error(f"云端拒绝上传，HTTP {exc.response.status_code}。")
    except (ValueError, httpx.HTTPError):
        parser.error("无法确认上传结果，请先查看云端历史。")
    print("车库已接收快照。")


if __name__ == "__main__":
    main()
