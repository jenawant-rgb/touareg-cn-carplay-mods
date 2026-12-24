#!/usr/bin/env python3
"""Summarise a QNX ``/tmp/vw_all_vo_probe.json`` capture for 云·途锐 light mode.

Read-only, offline helper.  Feed it the JSON returned by
``GET http://127.0.0.1:6001/probe_all_vo``.  It prints every callback whose
last chosen valid flag is valid (1, or -1 for interfaces without one) and the
leaf values below it.  Use --grep to narrow to speed/fuel/door/tire/etc.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any


def leaves(obj: Any, prefix: str):
    if obj is None:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from leaves(v, f"{prefix}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:64]):
            yield from leaves(v, f"{prefix}[{i}]")
    elif isinstance(obj, (str, int, float, bool)):
        yield prefix, obj


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("probe_json", help="saved /probe_all_vo JSON file, or - for stdin")
    ap.add_argument("--grep", default="", help="only paths containing this regex (case-insensitive)")
    ap.add_argument("--max-depth", type=int, default=4, help="service.callback leaf path depth (default 4)")
    ap.add_argument("--values", action="store_true", help="also print scalar values")
    ns = ap.parse_args()

    try:
        if ns.probe_json == "-":
            data = json.load(sys.stdin)
        else:
            with open(ns.probe_json, "r", encoding="utf-8") as f:
                data = json.load(f)
    except Exception as exc:
        print(f"cannot parse probe JSON: {exc}", file=sys.stderr)
        return 2

    import re
    pattern = re.compile(ns.grep, re.I) if ns.grep else None
    services = data.get("services", {})
    count = 0
    for svc, s in services.items():
        if not s.get("bound"):
            continue
        cbs = s.get("callbacks", {})
        for cb, row in cbs.items():
            if row.get("valid") not in (1, -1):
                continue
            base = f"{svc}.{cb}"
            for path, value in leaves(row.get("value"), base):
                rel = path[len(svc) + 1:]
                if len(rel.split(".", 2)) > ns.max_depth:
                    continue
                if pattern and not pattern.search(path):
                    continue
                count += 1
                print(f"{path} = {value!r}" if ns.values else path)

    stats = data.get("stats", {})
    print(f"--- {count} valid scalar leaves; stats={stats}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
