#!/usr/bin/env python3
"""Check one cloud /api/... snapshot data object against the 车况 page contract.

Usage: validate_snapshot.py snapshot.json [--allow-null]
The object is the cleaned data shown by the web page (not the outer captured wrapper).
Exit 0 when all page fields are present; exit 1 if any page field is missing.
With --allow-null (default) every null is accepted; without it at least one value
must be present in each field group (useful after installing CloudSense on a car).
"""
from __future__ import annotations
import argparse, json, sys

TIRE_KEYS = ("fl", "fr", "rl", "rr")
SCALAR_KEYS = (
    "doorsOpen", "windowsOpen", "roofOpen", "trunkOpen", "locked", "parked",
    "speedKmh", "rangeKm", "fuelPct", "odoKm", "cabinTempC", "outsideTempC", "oilTempC",
)
GROUPS = {
    "门窗状态": ("doorsOpen", "windowsOpen", "roofOpen", "trunkOpen", "locked"),
    "续航/油量/里程": ("rangeKm", "fuelPct", "odoKm", "speedKmh", "parked"),
    "温度": ("cabinTempC", "outsideTempC", "oilTempC"),
    "四轮胎压": ("tires.fl", "tires.fr", "tires.rl", "tires.rr"),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("snapshot_json")
    ap.add_argument("--allow-null", action="store_true", help="accept all-null fields (layout-only check)")
    ns = ap.parse_args()
    try:
        d = json.load(open(ns.snapshot_json, encoding="utf-8"))
        if "data" in d and isinstance(d["data"], dict):
            d = d["data"]
    except Exception as exc:
        print("read failed:", exc, file=sys.stderr)
        return 2
    missing = []
    for k in SCALAR_KEYS:
        if k not in d:
            missing.append(k)
    tires = d.get("tires")
    if not isinstance(tires, dict):
        missing += ["tires." + k for k in TIRE_KEYS]
    else:
        missing += ["tires." + k for k in TIRE_KEYS if k not in tires]
    print("missing page-contract keys:", missing if missing else "none")
    group_ok = True
    for name, keys in GROUPS.items():
        vals = []
        for k in keys:
            if k.startswith("tires."):
                v = (d.get("tires") or {}).get(k.split(".", 1)[1])
            else:
                v = d.get(k)
            vals.append(v)
        has_value = any(v is not None for v in vals)
        print(f"  {name}: {'has value' if has_value else 'all null'}")
        if not ns.allow_null and not has_value:
            group_ok = False
    return 0 if (not missing and group_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
