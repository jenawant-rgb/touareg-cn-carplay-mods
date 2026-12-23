"""Run only on a trusted computer with local access to the car and HTTPS internet."""

import argparse
import ipaddress
import os
import time
from urllib.parse import urlsplit

import httpx
from pydantic import Field, field_validator

from .main import Snapshot


class LocalSnapshot(Snapshot):
    # Unverified firmware enum. Never include in the upload model.
    lockCandidateCode: int | None = Field(default=None, exclude=True)

    @field_validator("lockCandidateCode", mode="before")
    @classmethod
    def numeric_code(cls, value):
        return value if type(value) is int and 0 <= value <= 2147483647 else None


def collect(local, car_url, pin):
    response = local.get(car_url + "/api/car/snapshot", headers={"X-Pin": pin})
    response.raise_for_status()
    data = response.json()
    if data.get("ok") is False or data.get("timeout") or data.get("installed") is False:
        raise ValueError("No valid vehicle data")
    # Do not upload raw payloads, PIN, VIN, voice text, or vehicle network metadata.
    return LocalSnapshot.model_validate(data)


FIELDS = {
    "doorsOpen": "车门",
    "windowsOpen": "车窗",
    "roofOpen": "天窗",
    "trunkOpen": "后备箱",
    "locked": "门锁",
    "fuelPct": "油量",
    "speedKmh": "车速",
    "parked": "停车状态",
}


def check_fields(snap):
    if snap.lockCandidateCode is not None:
        print("门锁候选码（未标定，仅本地）", snap.lockCandidateCode)
    clean = snap.clean()
    for key, label in FIELDS.items():
        print(label, "有读数" if clean[key] is not None else "未知")


def describe(key, value):
    if value is None:
        return "未知"
    if key == "locked":
        return "已锁" if value else "未锁"
    if key == "parked":
        return "已停车" if value else "未确认停车"
    if key == "fuelPct":
        return f"{value:g}%"
    if key == "speedKmh":
        return f"{value:g} km/h"
    return "开" if value else "关"


def observe(local, car_url, pin, count, interval):
    """Bounded parked test. Never infer a transition across missing samples."""
    previous = {}
    changes = dict.fromkeys(FIELDS, 0)
    valid = dict.fromkeys(FIELDS, 0)
    received = 0
    start = time.monotonic()
    for index in range(count):
        if index:
            time.sleep(interval)
        problem = None
        try:
            snap = collect(local, car_url, pin)
            current = snap.clean()
            current["lockCandidateCode"] = snap.lockCandidateCode
        except httpx.HTTPStatusError as exc:
            # Do not repeat authentication failures or follow redirects.
            print(f"HTTP {exc.response.status_code}，停止检查", flush=True)
            return False
        except httpx.HTTPError:
            problem = "连接中断"
        except (ValueError, AttributeError):
            problem = "没有有效快照"
        stamp = f"[{index + 1}/{count} +{time.monotonic() - start:.0f}s]"
        if problem:
            print(stamp, problem, flush=True)
            previous = {}
            continue
        received += 1
        updates = []
        if previous.get("lockCandidateCode") != snap.lockCandidateCode:
            code = snap.lockCandidateCode
            updates.append(
                "门锁候选码（未标定） " + ("未知" if code is None else str(code))
            )
        for key, label in FIELDS.items():
            value = current[key]
            if value is not None:
                valid[key] += 1
            if key in previous and previous[key] == value:
                continue
            if value is not None and previous.get(key) is not None:
                changes[key] += 1
            updates.append(label + " " + describe(key, value))
        prefix = "恢复 " if index and not previous else ""
        print(stamp, prefix + (" · ".join(updates) or "读数未变"), flush=True)
        previous = current
        if (current["speedKmh"] or 0) > 0:
            print("检测到车速，停止停车检查")
            return False
    print(f"收到快照 {received}/{count}，只统计连续有效读数之间的变化")
    for key, label in FIELDS.items():
        print(f"{label} 有效 {valid[key]}/{count}，变化 {changes[key]} 次")
    return any(valid.values())


def forward(local, remote, car_url, server, pin, token):
    start = int(time.time())
    try:
        snap = collect(local, car_url, pin)
        clean = snap.clean()
        if not any(
            value is not None for key, value in clean.items() if key != "tires"
        ) and not any(v is not None for v in clean["tires"].values()):
            raise ValueError("No usable fields")
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        if isinstance(exc, httpx.HTTPStatusError):
            reason = "access" if exc.response.status_code in (401, 403) else "response"
        elif isinstance(exc, httpx.HTTPError):
            reason = "connection"
        else:
            reason = "invalid"
        try:
            result = remote.post(
                server + "/api/collection-failures",
                headers={"Authorization": "Bearer " + token},
                json={"attempted": start, "reason": reason},
            )
            result.raise_for_status()
        except httpx.HTTPError:
            print("Failure report not delivered", flush=True)
        raise
    body = snap.model_dump()
    body["tires"] = {k: body["tires"].get(k) for k in ("fl", "fr", "rl", "rr")}
    result = remote.post(
        server + "/api/snapshots",
        headers={"Authorization": "Bearer " + token},
        json={"captured": start, "snapshot": body},
    )
    result.raise_for_status()


def validate_server(origin):
    server = origin.rstrip("/")
    parts = urlsplit(server)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.path
        or parts.query
        or parts.fragment
    ):
        raise ValueError
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true")
    mode.add_argument(
        "--check", action="store_true", help="Check local fields once without uploading"
    )
    mode.add_argument(
        "--observe",
        type=int,
        metavar="N",
        help="Observe 2–40 local samples without uploading",
    )
    parser.add_argument("--interval", type=int, default=None)
    args = parser.parse_args()
    car_ip = ipaddress.IPv4Address(os.getenv("CAR_IP", "10.174.189.1"))
    if not any(
        car_ip in ipaddress.ip_network(n)
        for n in ("10.0.0.0/8", "192.168.0.0/16", "172.16.0.0/12")
    ):
        parser.error("CAR_IP must be a private IPv4 address")
    if args.observe is not None and not 2 <= args.observe <= 40:
        parser.error("--observe requires 2 to 40 samples")
    if args.interval is None:
        args.interval = 5 if args.observe else 30
    if args.observe and not 5 <= args.interval <= 30:
        parser.error("Observation interval must be between 5 and 30 seconds")
    if args.check or args.observe:
        if not os.getenv("CAR_PIN"):
            parser.error("Set CAR_PIN for local check")
        try:
            with httpx.Client(timeout=5, trust_env=False) as local:
                if args.observe:
                    if not observe(
                        local,
                        f"http://{car_ip}:8080",
                        os.environ["CAR_PIN"],
                        args.observe,
                        args.interval,
                    ):
                        raise SystemExit(1)
                    return
                check_fields(
                    collect(local, f"http://{car_ip}:8080", os.environ["CAR_PIN"])
                )
        except httpx.HTTPStatusError as exc:
            parser.error(f"车况接口返回 HTTP {exc.response.status_code}")
        except httpx.HTTPError:
            parser.error("无法连接本地车况接口")
        except (ValueError, AttributeError):
            parser.error("车况数据缺失或格式不匹配")
        return
    try:
        server = validate_server(os.environ["CLOUD_URL"])
    except ValueError:
        parser.error("CLOUD_URL must be an HTTPS origin")
    if args.interval < 15:
        parser.error("Use an interval of at least 15 seconds")
    pin, token = os.environ["CAR_PIN"], os.environ["DEVICE_KEY"]
    with (
        httpx.Client(timeout=5, trust_env=False) as local,
        httpx.Client(timeout=10, trust_env=False) as remote,
    ):
        while True:
            try:
                forward(local, remote, f"http://{car_ip}:8080", server, pin, token)
                print("Snapshot accepted", flush=True)
            except (httpx.HTTPError, ValueError, AttributeError) as exc:
                print("Collection paused:", type(exc).__name__, flush=True)
                if args.once or (
                    isinstance(exc, httpx.HTTPStatusError)
                    and exc.response.status_code in (401, 403)
                ):
                    raise SystemExit(1)
            if args.once:
                return
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
