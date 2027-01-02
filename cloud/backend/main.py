"""Single-vehicle read-only cloud, with isolated loopback demonstration mode."""

import asyncio
import calendar
import hashlib
import json
import os
import secrets
import time
from datetime import date, timedelta
from threading import Lock
from typing import Literal
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import (
    JSON,
    String,
    Integer,
    BigInteger,
    Boolean,
    Float,
    LargeBinary,
    Column,
    MetaData,
    Table,
    create_engine,
    delete,
    inspect,
    select,
    func,
    text,
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .notifications import application_server_key, load_vapid, send_web_push
from .observation import ParkingInterval, analyze

ROOT = Path(__file__).resolve().parents[1]


class CloudStaticFiles(StaticFiles):
    """Keep the PWA shell revalidated while hashed assets stay immutable."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        request_path = scope.get("path", "")
        if response.status_code in (200, 304):
            if request_path in (
                "/",
                "/index.html",
                "/sw.js",
                "/manifest.webmanifest",
            ):
                response.headers["Cache-Control"] = "no-cache"
            elif request_path.startswith("/assets/"):
                response.headers["Cache-Control"] = (
                    "public, max-age=31536000, immutable"
                )
        return response


DB = MetaData()
snapshots = Table(
    "snapshots",
    DB,
    Column("captured", BigInteger, primary_key=True),
    Column("received", BigInteger, nullable=False),
    Column("data", JSON, nullable=False),
)
failures = Table(
    "collection_failures",
    DB,
    Column("attempted", BigInteger, primary_key=True),
    Column("received", BigInteger, nullable=False),
    Column("reason", String(20), nullable=False),
)
probe_beats = Table(
    "probe_beats",
    DB,
    Column("id", Integer, primary_key=True),
    Column("received", BigInteger, nullable=False),
    Column("seq", Integer, nullable=False),
    Column("uptime", Integer, nullable=False),
    Column("sent", BigInteger, nullable=False),
    Column("snapshot", Boolean, nullable=False),
    Column("detail", String(40), nullable=False),
)


settings = Table(
    "settings",
    DB,
    Column("key", String(40), primary_key=True),
    Column("value", String(500), nullable=False),
)


passkeys = Table(
    "passkeys",
    DB,
    Column("credential_id", LargeBinary, primary_key=True),
    Column("public_key", LargeBinary, nullable=False),
    Column("sign_count", Integer, nullable=False),
    Column("created", BigInteger, nullable=False),
)


fuel_events = Table(
    "fuel_events",
    DB,
    Column("at", BigInteger, primary_key=True),
    Column("before_pct", Float, nullable=False),
    Column("after_pct", Float, nullable=False),
    Column("liters_est", Float, nullable=False),
    Column("odo_km", Float),
)


trip_records = Table(
    "trip_records",
    DB,
    Column("start", BigInteger, primary_key=True),
    Column("end", BigInteger, nullable=False),
    Column("km", Float, nullable=False),
    Column("payload", JSON, nullable=False),
    Column("recorded", BigInteger, nullable=False),
    Column("deleted_at", BigInteger, nullable=True),
)

parking_place_deletions = Table(
    "parking_place_deletions",
    DB,
    Column("place", String(40), primary_key=True),
    Column("deleted_at", BigInteger, nullable=False),
)

maintenance_alerts = Table(
    "maintenance_alerts",
    DB,
    Column("id", Integer, primary_key=True),
    Column("time", BigInteger, nullable=False),
    Column("message", String(200), nullable=False),
)

maintenance_records = Table(
    "maintenance_records",
    DB,
    Column("id", Integer, primary_key=True),
    Column("service_date", String(10), nullable=True),
    Column("odo_km", Float, nullable=False),
    Column("items", JSON, nullable=False),
    Column("custom_items", JSON, nullable=False),
    Column("note", String(500), nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("updated_at", BigInteger, nullable=False),
)

push_subscriptions = Table(
    "push_subscriptions",
    DB,
    Column("endpoint", String(2048), primary_key=True),
    Column("p256dh", String(200), nullable=False),
    Column("auth", String(100), nullable=False),
    Column("created", BigInteger, nullable=False),
    Column("updated", BigInteger, nullable=False),
    Column("last_success", BigInteger),
    Column("last_failure", BigInteger),
    Column("failures", Integer, nullable=False),
)

# One row per reminder already offered to the phone channel. Keeping the
# delivered history separate from the dashboard keeps old snapshots from
# flooding a newly subscribed phone after deployment.
push_events = Table(
    "push_events",
    DB,
    Column("key", String(120), primary_key=True),
    Column("time", BigInteger, nullable=False),
    Column("kind", String(20), nullable=False),
    Column("message", String(300), nullable=False),
    Column("created", BigInteger, nullable=False),
)


daily_stats = Table(
    "daily_stats",
    DB,
    Column("day", String(10), primary_key=True),  # UTC+8 local calendar day
    Column("tire_sum", JSON, nullable=False),
    Column("tire_count", JSON, nullable=False),
    Column("tire_min", JSON, nullable=False),
    Column("outside_sum", Float, nullable=False),
    Column("outside_count", Integer, nullable=False),
    # Legacy 12V battery columns: kept only so existing database schemas still accept
    # daily_stats inserts. The feature was removed; new rows stay zero.
    Column("battery_sum", Float, nullable=False),
    Column("battery_count", Integer, nullable=False),
    Column("battery_min", Float),
    Column("battery_max", Float),
    Column("samples", Integer, nullable=False),
    Column("updated_at", BigInteger, nullable=False),
)


daily_fuel = Table(
    "daily_fuel",
    DB,
    Column("day", String(10), primary_key=True),
    Column("first_pct", Float, nullable=False),
    Column("first_at", BigInteger, nullable=False),
    Column("last_pct", Float, nullable=False),
    Column("updated_at", BigInteger, nullable=False),
)


class CollectionFailure(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    attempted: int
    reason: Literal["connection", "access", "response", "invalid"]


DAY = 86400
LOCAL_TZ_OFFSET = 8 * 3600
TIRE_KEYS = ("fl", "fr", "rl", "rr")
OPENINGS = ("doorsOpen", "windowsOpen", "roofOpen", "trunkOpen")
OPENING_LABELS = {
    "doorsOpen": "车门",
    "windowsOpen": "车窗",
    "roofOpen": "天窗",
    "trunkOpen": "后备箱",
}
TIRE_LABELS = {"fl": "左前", "fr": "右前", "rl": "左后", "rr": "右后"}
PUSH_ENDPOINT_HOSTS = (
    "web.push.apple.com",
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
)
PUSH_ENDPOINT_SUFFIXES = (".push.apple.com", ".notify.windows.com")
MAX_PUSH_SUBSCRIPTIONS = 8


def local_day(captured):
    return time.strftime("%Y-%m-%d", time.gmtime(int(captured) + LOCAL_TZ_OFFSET))


def local_date_bounds(from_date, to_date):
    """Inclusive local calendar dates -> half-open UTC epoch range."""
    if from_date is not None and to_date is not None and from_date > to_date:
        raise HTTPException(422, "开始日期不能晚于结束日期")
    start = (
        calendar.timegm((from_date.year, from_date.month, from_date.day, 0, 0, 0))
        - LOCAL_TZ_OFFSET
        if from_date is not None
        else None
    )
    if to_date is not None:
        next_day = to_date + timedelta(days=1)
        end = (
            calendar.timegm(
                (next_day.year, next_day.month, next_day.day, 0, 0, 0)
            )
            - LOCAL_TZ_OFFSET
        )
    else:
        end = None
    return start, end


def page_window(total, page, page_size):
    total_pages = max(1, (total + page_size - 1) // page_size)
    return max(1, min(page, total_pages)), total_pages


def parking_place_key(lat, lon):
    lat = round(float(lat), 4) + 0.0
    lon = round(float(lon), 4) + 0.0
    return f"{lat:.4f},{lon:.4f}"


def maintenance_level(remaining):
    if remaining is None:
        return None
    if remaining < 500:
        return "low"
    if remaining <= 2000:
        return "warn"
    return "ok"


def maintenance_alert_stage(remaining):
    if remaining is None:
        return 0
    if remaining <= 0:
        return 3
    if remaining <= 500:
        return 2
    if remaining <= 2000:
        return 1
    return 0


MAINTENANCE_PROFILE = dict(
    id="ea839_3_0t_8at",
    label="3.0T EA839 · 8AT",
    source="EA839-DCB 原厂保养手册（途虎 / 京东养车截图校准）",
)
MAINTENANCE_ITEMS = (
    dict(id="oil_filter", name="机油 + 机油滤清器", group="常规", intervalKm=10000, intervalMonths=12, firstKm=8000, firstMonths=6, capacity="7.6 L", spec="0W-20 · VW 508 00"),
    dict(id="air_filter", name="空气滤清器", group="滤芯", intervalKm=90000, intervalMonths=72, firstKm=90000, firstMonths=72),
    dict(id="cabin_filter", name="空调滤清器", group="滤芯", intervalKm=20000, intervalMonths=24, firstKm=20000, firstMonths=24),
    dict(id="fuel_filter", name="燃油滤清器", group="滤芯", intervalKm=60000, intervalMonths=None),
    dict(id="spark_plugs", name="火花塞", group="点火", intervalKm=20000, intervalMonths=24, firstKm=20000, firstMonths=24, capacity="6 个"),
    dict(id="brake_fluid", name="制动液", group="油液", intervalKm=30000, intervalMonths=24, firstKm=45000, firstMonths=36, capacity="重力 2 L / 压力机 4 L", spec="DOT 4"),
    dict(id="transmission_fluid", name="自动变速箱油 + 滤网/垫片", group="油液", intervalKm=60000, intervalMonths=48, firstKm=60000, firstMonths=48, capacity="重力 6 L / 循环机 14 L", spec="G 060 162 A2"),
    dict(id="coolant", name="冷却液", group="油液", intervalKm=30000, intervalMonths=24, firstKm=30000, firstMonths=24, capacity="8 L"),
    dict(id="transfer_rear_diff", name="分动箱/中差 + 后差速器油", group="四驱", intervalKm=60000, intervalMonths=48, firstKm=60000, firstMonths=48),
    dict(id="front_diff", name="前差速器油（可选）", group="四驱", intervalKm=100000, intervalMonths=None, optional=True),
    dict(id="drive_belts", name="附件皮带（空调/发电机/套装）", group="皮带", intervalKm=60000, intervalMonths=None),
)
MAINTENANCE_ITEM_IDS = {item["id"] for item in MAINTENANCE_ITEMS}
MAINTENANCE_SPECS = (
    dict(id="engine_oil", name="发动机油", capacity="7.6 L", spec="0W-20 · VW 508 00"),
    dict(id="coolant", name="防冻冷却液", capacity="8 L", spec=None),
    dict(id="brake_fluid", name="制动液", capacity="重力 2 L / 压力机 4 L", spec="DOT 4"),
    dict(id="refrigerant", name="空调制冷剂", capacity="700–710 g", spec="R-134a"),
    dict(id="transmission_fluid", name="自动变速箱油", capacity="重力 6 L / 循环机 14 L", spec="G 060 162 A2"),
    dict(id="spark_plugs", name="火花塞", capacity="6 个", spec=None),
    dict(id="ignition_coils", name="点火线圈", capacity="6 个", spec=None, note="按状态检查/更换"),
    dict(id="front_brake_pads", name="前刹车片", capacity="4 片", spec=None, note="按状态检查/更换"),
    dict(id="rear_brake_pads", name="后刹车片", capacity="4 片", spec=None, note="按状态检查/更换"),
    dict(id="front_brake_discs", name="刹车盘前", capacity="2 片", spec=None, note="按状态检查/更换"),
    dict(id="rear_brake_discs", name="刹车盘后", capacity="2 片", spec=None, note="按状态检查/更换"),
    dict(id="rear_diff_oil", name="后差速器油", capacity="1.6 L", spec=None),
)


def add_months(value, months):
    index = value.year * 12 + value.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def maintenance_today(now=None):
    return date.fromisoformat(local_day(int(now or time.time())))


def maintenance_item_alert_stage(item):
    remaining_km = item.get("remainingKm")
    remaining_days = item.get("remainingDays")
    if (remaining_km is not None and remaining_km <= 0) or (
        remaining_days is not None and remaining_days <= 0
    ):
        return 3
    if (remaining_km is not None and remaining_km <= 500) or (
        remaining_days is not None and remaining_days <= 7
    ):
        return 2
    if (remaining_km is not None and remaining_km <= 2000) or (
        remaining_days is not None and remaining_days <= 30
    ):
        return 1
    return 0


def maintenance_cycle_key(item):
    return "{}:{}:{}:{}".format(
        item.get("id"),
        item.get("lastRecordId") or 0,
        item.get("nextOdoKm"),
        item.get("nextDate"),
    )


def push_endpoint_allowed(endpoint):
    try:
        parsed = urlparse(endpoint)
        host = (parsed.hostname or "").lower()
        valid = (
            parsed.scheme == "https"
            and parsed.port is None
            and not parsed.username
            and not parsed.password
        )
    except ValueError:
        return False
    return valid and (
        host in PUSH_ENDPOINT_HOSTS
        or any(host.endswith(suffix) for suffix in PUSH_ENDPOINT_SUFFIXES)
    )


def snapshot_alert_events(rows):
    """Derive snapshot-based reminders once, in capture-time order."""
    events = []
    previous = set()
    last_fuel = None
    last_tires = {}
    for row in reversed(rows):
        data = row["data"]
        captured = row["captured"]
        opened = (
            {key for key in OPENINGS if data[key] is True}
            if data["parked"]
            else set()
        )
        new_openings = opened - previous
        if new_openings:
            fields = sorted(new_openings)
            events.append(
                dict(
                    key=f"open:{captured}",
                    time=captured,
                    kind="open",
                    fields=fields,
                    title="、".join(OPENING_LABELS[field] for field in fields) + "未关",
                    message="停车时"
                    + "、".join(OPENING_LABELS[field] for field in fields)
                    + "未关",
                )
            )
        previous = opened
        fuel = _number(data.get("fuelPct"))
        if fuel is not None:
            if last_fuel is not None and last_fuel >= 20 > fuel:
                events.append(
                    dict(
                        key=f"fuel:{captured}",
                        time=captured,
                        kind="fuel",
                        fields=[],
                        title="油量偏低",
                        message=f"油量偏低（{fuel:g}%）",
                    )
                )
            last_fuel = fuel
        for wheel in TIRE_KEYS:
            value = _number((data.get("tires") or {}).get(wheel))
            if value is None:
                continue
            old_value = last_tires.get(wheel)
            if old_value is not None and old_value >= 2.0 > value:
                events.append(
                    dict(
                        key=f"tire:{wheel}:{captured}",
                        time=captured,
                        kind="tire",
                        fields=[],
                        title="胎压偏低",
                        message=f"{TIRE_LABELS[wheel]}胎压偏低（{value:.1f} bar）",
                    )
                )
            last_tires[wheel] = value
    return events


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    label: str = Field(default="", max_length=80)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: str = Field(min_length=1, max_length=256)
    new: str = Field(min_length=8, max_length=256)


class TankCapacity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capacityL: float = Field(ge=30, le=200)


class TripRecording(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class TripMergeGap(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    minutes: int = Field(ge=0, le=120)


class ParkingPlaceDelete(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class Maintenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lastOdoKm: float = Field(ge=0, le=9_999_999)
    intervalKm: float = Field(ge=1000, le=50000)


class MaintenanceRecordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    serviceDate: str | None = Field(default=None, max_length=10)
    odoKm: float = Field(ge=0, le=9_999_999)
    items: list[str] = Field(default_factory=list, max_length=20)
    customItems: list[str] = Field(default_factory=list, max_length=10)
    note: str = Field(default="", max_length=500)


class PushKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class PushSubscription(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=20, max_length=2048)
    keys: PushKeys


class PushUnsubscribe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=1, max_length=2048)


class DoorStates(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    driver: StrictBool
    coDriver: StrictBool
    rearDriver: StrictBool
    rearCoDriver: StrictBool


class Snapshot(BaseModel):
    # Match the Java snapshot, discarding unrelated cabin/driver information.
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False, strict=True)
    dashValid: StrictBool
    airOpeningsKnown: StrictBool
    trunkKnown: StrictBool
    doorsOpen: StrictBool | None = None
    doors: DoorStates | None = None
    windowsOpen: StrictBool | None = None
    roofOpen: StrictBool | None = None
    trunkOpen: StrictBool | None = None
    lockKnown: StrictBool = False
    locked: StrictBool | None = None
    parked: StrictBool | None = None
    fuelPct: float | None = None
    currentConsumption: float | None = None
    currentConsumptionUnit: int | None = None
    shortTermAvgConsumption: float | None = None
    shortTermAvgConsumptionUnit: int | None = None
    cycleAvgConsumption: float | None = None
    cycleAvgConsumptionUnit: int | None = None
    longTermAvgConsumption: float | None = None
    longTermAvgConsumptionUnit: int | None = None
    rangeKm: float | None = None
    odoKm: float | None = None
    speedKmh: float | None = None
    cabinTempC: float | None = None
    outsideTempC: float | None = None
    oilTempC: float | None = None
    tires: dict[str, float | None] = Field(default_factory=dict)
    position: Position | None = None

    def clean(self):
        def valid(v, low, high):
            return v if self.dashValid and v is not None and low <= v <= high else None

        data = {
            key: getattr(self, key) if self.airOpeningsKnown else None
            for key in OPENINGS[:3]
        }
        data.update(
            trunkOpen=self.trunkOpen if self.trunkKnown else None,
            locked=self.locked if self.lockKnown else None,
            parked=self.parked if self.dashValid else None,
            tires={
                k: valid(self.tires.get(k), 0.1, 8) for k in ("fl", "fr", "rl", "rr")
            },
        )
        for k, bounds in {
            "fuelPct": (0, 100),
            "rangeKm": (0, 3000),
            "odoKm": (0, 9999999),
            "cabinTempC": (-60, 100),
            "outsideTempC": (-60, 80),
            "oilTempC": (-50, 220),
            "speedKmh": (0, 350),
        }.items():
            data[k] = valid(getattr(self, k), *bounds)
        for prefix in ("current", "shortTermAvg", "cycleAvg", "longTermAvg"):
            value = valid(getattr(self, prefix + "Consumption"), 0, 1000)
            unit = getattr(self, prefix + "ConsumptionUnit")
            if (
                value is not None
                and isinstance(unit, int)
                and not isinstance(unit, bool)
                and 0 <= unit <= 255
            ):
                data[prefix + "Consumption"] = value
                data[prefix + "ConsumptionUnit"] = unit
        if data["speedKmh"] is None or (data["parked"] and data["speedKmh"] > 0):
            data["parked"] = None
        if self.airOpeningsKnown and self.doors is not None:
            details = self.doors.model_dump()
            data["doors"] = details
            data["doorsOpen"] = any(details.values())
        if self.position is not None:
            data["position"] = self.position.model_dump()
        return data


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    captured: int = Field(
        strict=True, description="UTC epoch seconds stamped by the relay"
    )
    snapshot: Snapshot
    position: Position | None = None


class ProbeBeat(BaseModel):
    """Minimal on-car probe heartbeat. Never contains VIN, location or tokens."""

    model_config = ConfigDict(extra="forbid")
    seq: int = Field(ge=0, le=2147483647)
    uptime: int = Field(ge=0, le=2147483647)
    sent: int = 0
    snapshot: StrictBool = False
    detail: str = Field(default="", max_length=40)


class ProbeSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot: Snapshot


class BackfillSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    captured: int = Field(strict=True, ge=0, le=4_000_000_000)
    snapshot: Snapshot


class ProbeSnapshotBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BackfillSnapshot] = Field(min_length=1, max_length=200)


def sample(scenario, captured, odo=58632.4):
    parked = scenario != "drive"
    return dict(
        captured=captured,
        received=captured,
        data=dict(
            parked=parked,
            speedKmh=0 if parked else 46,
            odoKm=odo,
            fuelPct=62,
            rangeKm=586,
            doorsOpen=False,
            windowsOpen=scenario == "window",
            roofOpen=False,
            trunkOpen=False,
            locked=False,
            revision=secrets.token_hex(16),
            cabinTempC=23,
            outsideTempC=19,
            oilTempC=86,
            tires=dict(fl=2.4, fr=2.4, rl=2.3, rr=2.3),
            position=dict(lat=31.2335, lon=121.5055, label="上海 · 陆家嘴")
            if parked
            else None,
        ),
    )


def seed(conn, now):
    data = []
    for i, distance in enumerate([18.6, 32.4, 11.2, 26.8]):
        end = now - 720 - i * DAY
        odo = 58632.4 - i * 88
        for j in range(8, 0, -1):
            data.append(
                sample("drive", end - j * 180, round(odo - distance * j / 8, 1))
            )
        data.append(sample("window" if i == 1 else "park", end, odo))
    data.append(sample("park", now))
    conn.execute(snapshots.insert(), data)


TANK_CAPACITY_L = 90.0


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def trip_metrics(segment, tank_capacity=TANK_CAPACITY_L):
    """Measurements only over rows belonging to one completed trip."""
    first, last = segment[0], segment[-1]
    data = [row["data"] for row in segment]
    km = round(last["data"]["odoKm"] - first["data"]["odoKm"], 1)
    seconds = last["captured"] - first["captured"]
    speeds = [v for v in (x.get("speedKmh") for x in data) if _number(v) is not None]
    fuel_start = _number(first["data"].get("fuelPct"))
    fuel_end = _number(last["data"].get("fuelPct"))
    fuel_used_pct = None
    if fuel_start is not None and fuel_end is not None and fuel_end <= fuel_start:
        fuel_used_pct = round(fuel_start - fuel_end, 1)
    fuel_used_l = None
    l100 = None
    avg_source = None
    fuel_used_source = None
    if fuel_used_pct is not None and 0 < fuel_used_pct <= 30:
        fuel_used_l = round(fuel_used_pct / 100 * tank_capacity, 1)
        fuel_used_source = "fuel_level"
        if km >= 5:
            candidate = round(fuel_used_l / km * 100, 1)
            if 1 <= candidate <= 50:
                l100 = candidate
                avg_source = "fuel_level"
    if l100 is None:
        # The tank percentage is an integer step (0.9 L on a 90 L tank), so a
        # short drive often leaves it unchanged. The car's "since start"
        # average is an independent onboard measurement measured in L/100km.
        # Keep it as an explicitly labelled fallback, never as a tank reading.
        onboard = None
        for row in reversed(segment):
            value = _number(row["data"].get("shortTermAvgConsumption"))
            if value is None:
                continue
            unit = _number(row["data"].get("shortTermAvgConsumptionUnit"))
            if unit == 0 and 1 <= value <= 50:
                onboard = round(value, 1)
            break
        if onboard is not None and km >= 1:
            l100 = onboard
            fuel_used_l = round(onboard * km / 100, 1)
            avg_source = "onboard_short_term"
            fuel_used_source = "onboard_short_term"

    def numbers(key):
        return [v for v in (x.get(key) for x in data) if _number(v) is not None]

    outside = numbers("outsideTempC")
    cabin = numbers("cabinTempC")
    oil = numbers("oilTempC")
    gaps = [b["captured"] - a["captured"] for a, b in zip(segment, segment[1:])]
    open_while_moving = sum(
        1
        for x in data
        if (x.get("speedKmh") or 0) > 0
        and any(x.get(k) is True for k in ("doorsOpen", "windowsOpen", "roofOpen", "trunkOpen"))
    )
    idle_sec = 0
    accel_events = 0
    decel_events = 0
    for a, b in zip(segment, segment[1:]):
        dt = b["captured"] - a["captured"]
        if dt <= 0 or dt > 300:
            continue
        v1 = _number(a["data"].get("speedKmh"))
        v2 = _number(b["data"].get("speedKmh"))
        if v2 is not None and v2 < 1:
            idle_sec += dt
        if v1 is not None and v2 is not None and dt <= 60:
            if v2 - v1 >= 15:
                accel_events += 1
            elif v2 - v1 <= -15:
                decel_events += 1
    oil_start = oil[0] if oil else None
    oil_warmup_sec = None
    if oil_start is not None:
        if oil_start >= 70:
            oil_warmup_sec = 0
        else:
            for row in segment:
                value = _number(row["data"].get("oilTempC"))
                if value is not None and value >= 70:
                    oil_warmup_sec = row["captured"] - first["captured"]
                    break
    return dict(
        idleSec=(idle_sec if seconds > 0 else None),
        idlePct=(round(idle_sec / seconds * 100, 1) if seconds > 0 else None),
        accelEvents=accel_events,
        decelEvents=decel_events,
        oilStartC=oil_start,
        oilWarmupSec=oil_warmup_sec,
        durationSec=seconds,
        avgSpeedKmh=(round(km / (seconds / 3600), 1) if seconds > 0 and km > 0 else None),
        maxSpeedKmh=(round(max(speeds), 1) if speeds else None),
        fuelStartPct=fuel_start,
        fuelEndPct=fuel_end,
        fuelUsedPct=fuel_used_pct,
        fuelUsedL=fuel_used_l,
        fuelUsedLSource=fuel_used_source,
        avgL100=l100,
        avgL100Source=avg_source,
        rangeStartKm=_number(first["data"].get("rangeKm")),
        rangeEndKm=_number(last["data"].get("rangeKm")),
        outsideMinC=(min(outside) if outside else None),
        outsideMaxC=(max(outside) if outside else None),
        cabinMinC=(min(cabin) if cabin else None),
        cabinMaxC=(max(cabin) if cabin else None),
        oilMaxC=(max(oil) if oil else None),
        tiresEnd=last["data"].get("tires"),
        lockAtEnd=last["data"].get("locked"),
        samples=len(segment),
        maxGapSec=(max(gaps) if gaps else 0),
        openWhileMoving=open_while_moving,
        startOdoKm=first["data"].get("odoKm"),
        endOdoKm=last["data"].get("odoKm"),
    )


def trip_track(segment, start_position):
    track = []
    if start_position:
        track.append(
            dict(
                t=segment[0]["captured"],
                lat=start_position.get("lat"),
                lon=start_position.get("lon"),
            )
        )
    for index, row in enumerate(segment):
        position = row["data"].get("position")
        if not position:
            continue
        if track and track[-1].get("lat") == position.get("lat") and track[-1].get("lon") == position.get("lon"):
            continue
        track.append(
            dict(t=row["captured"], lat=position.get("lat"), lon=position.get("lon"))
        )
    if len(track) == 1 and segment[-1]["data"].get("position"):
        end = segment[-1]["data"]["position"]
        if track[0].get("lat") != end.get("lat") or track[0].get("lon") != end.get("lon"):
            track.append(dict(t=segment[-1]["captured"], lat=end.get("lat"), lon=end.get("lon")))
    return track


def trips(rows, tank_capacity=TANK_CAPACITY_L, with_track=False, merge_gap_s=0):
    """Estimate trips; optionally merge P-stop breaks no longer than merge_gap_s."""
    ordered = list(reversed(rows))
    result, spans, start_index, start_position, prev_t = [], [], None, None, None
    last_position = None
    for index, row in enumerate(ordered):
        t, data = row["captured"], row["data"]
        if prev_t is not None and t - prev_t > 300:
            start_index = None
            start_position = None
        prev_t = t
        if (data["speedKmh"] or 0) > 0 and start_index is None:
            start_index = index
            # The last parked fix before departure is the true start of the trip.
            # Capture it now: last_position will otherwise advance while driving.
            start_position = dict(last_position) if last_position else None
        if data["parked"] is True and start_index is not None:
            a, b = ordered[start_index]["data"]["odoKm"], data["odoKm"]
            if t > ordered[start_index]["captured"] and a is not None and b is not None and b > a:
                segment = ordered[start_index : index + 1]
                item = dict(
                    start=ordered[start_index]["captured"],
                    end=t,
                    km=round(b - a, 1),
                    position=data.get("position"),
                    startPosition=start_position,
                )
                item.update(trip_metrics(segment, tank_capacity))
                if item["position"] is None:
                    # Underground/weak GPS: the final parked snapshot often has no
                    # position. Keep the exact endpoint null, but expose the last
                    # valid in-trip fix (and its time) for an explicitly approximate UI.
                    for row in reversed(segment):
                        pos = row["data"].get("position")
                        if pos:
                            item["lastKnownPosition"] = dict(
                                lat=pos.get("lat"),
                                lon=pos.get("lon"),
                                captured=row["captured"],
                            )
                            break
                if with_track:
                    item["track"] = trip_track(segment, item.get("startPosition"))
                result.append(item)
                spans.append((start_index, index))
            start_index = None
            start_position = None
        if data.get("position"):
            last_position = data["position"]

    if merge_gap_s > 0 and len(result) > 1:
        groups = []
        for index, item in enumerate(result):
            if groups and item["start"] - result[groups[-1][-1]]["end"] <= merge_gap_s:
                groups[-1].append(index)
            else:
                groups.append([index])
        if any(len(group) > 1 for group in groups):
            merged = []
            for group in groups:
                if len(group) == 1:
                    merged.append(result[group[0]])
                    continue
                first_index, last_index = group[0], group[-1]
                span_start = spans[first_index][0]
                span_end = spans[last_index][1]
                segment = ordered[span_start : span_end + 1]
                item = dict(
                    start=result[first_index]["start"],
                    end=result[last_index]["end"],
                    km=round(
                        ordered[span_end]["data"]["odoKm"]
                        - ordered[span_start]["data"]["odoKm"],
                        1,
                    ),
                    position=result[last_index].get("position"),
                    startPosition=result[first_index].get("startPosition"),
                )
                item.update(trip_metrics(segment, tank_capacity))
                if item["position"] is None:
                    for row in reversed(segment):
                        pos = row["data"].get("position")
                        if pos:
                            item["lastKnownPosition"] = dict(
                                lat=pos.get("lat"),
                                lon=pos.get("lon"),
                                captured=row["captured"],
                            )
                            break
                if with_track:
                    item["track"] = trip_track(segment, item.get("startPosition"))
                merged.append(item)
            result = merged
    return result[::-1]


def detect_fuel_events(rows):
    """Find sustained tank level + range jumps at a parked snapshot."""
    ordered = list(reversed(rows))
    found = []
    previous = None
    for row in ordered:
        data = row["data"]
        fuel = _number(data.get("fuelPct"))
        if fuel is None:
            continue
        if previous is not None:
            before, before_range = previous
            rng = _number(data.get("rangeKm"))
            rise = fuel - before
            if (
                rise >= 5
                and rng is not None
                and _number(before_range) is not None
                and rng - before_range >= 10
            ):
                found.append(
                    dict(
                        at=row["captured"],
                        before_pct=round(before, 1),
                        after_pct=round(fuel, 1),
                        liters_est=round(rise / 100 * TANK_CAPACITY_L, 1),
                        odo_km=_number(data.get("odoKm")),
                    )
                )
        previous = (fuel, data.get("rangeKm"))
    return _merge_fuel_events(found)


def _merge_fuel_events(events, max_gap=900):
    """Collapse one physical refill whose gauge settles in several steps.

    While stationary at the same odometer, the tank reading can climb e.g.
    16 -> 26 -> 29 -> 57 over a couple of minutes (and again when the car
    starts moving). Those are one fill, not multiple fills. Merge consecutive
    detected rises when the odometer is unchanged (within 1 km rounding) and
    the gap is <= 15 minutes. Keep the first detection time and baseline, but
    use the final stabilized level for the total filled.
    """
    merged = []
    for event in events:
        if merged:
            last = merged[-1]
            a, b = last.get("odo_km"), event.get("odo_km")
            same_odo = a is not None and b is not None and abs(b - a) <= 1.0
            gap = event.get("at", 0) - last.get("at", 0)
            if same_odo and 0 <= gap <= max_gap:
                last["after_pct"] = round(max(last["after_pct"], event["after_pct"]), 1)
                last["odo_km"] = b
                last["liters_est"] = round(
                    (last["after_pct"] - last["before_pct"]) / 100 * TANK_CAPACITY_L, 1
                )
                continue
        merged.append(dict(event))
    return merged


class Simulation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["lock", "closeWindows"]
    revision: str = Field(pattern=r"^[a-f0-9]{32}$")


def demo_actions(row, now):
    if not row or not 0 <= now - row.captured <= 90:
        return [], "请先切换到新的模拟场景"
    d = row.data
    if not d.get("revision") or d.get("locked") is None:
        return [], "请先切换到新的模拟场景"
    if d["parked"] is not True or d["speedKmh"] != 0:
        return [], "仅限停车且车速为零时操作"
    actions = []
    if d["windowsOpen"] is True:
        actions.append("closeWindows")
    if d["locked"] is False and all(d[k] is False for k in OPENINGS):
        actions.append("lock")
    return actions, "" if actions else "当前没有可执行的模拟操作"


class Login(BaseModel):
    key: str = Field(min_length=1, max_length=256)


def create_app(
    demo=False,
    url=None,
    owner="",
    device="",
    amap_key="",
    amap_security_code="",
    public_origin="",
    vapid_private_key=None,
    vapid_subject="",
):
    if not demo and (not owner or len(device) < 32 or owner == device):
        raise RuntimeError(
            "Configure a non-empty OWNER_KEY and a distinct 32+ character DEVICE_KEY"
        )
    engine = create_engine(url or "sqlite://", pool_pre_ping=True)
    sessions = {}
    maintenance_lock = Lock()
    push_lock = Lock()
    demo_db = MetaData()
    live_clients = {}
    live_tasks = set()
    live_loop = None

    def read_setting(name, default=None):
        with engine.connect() as conn:
            value = conn.scalar(
                select(settings.c.value).where(settings.c.key == name)
            )
        return default if value is None else value

    def write_setting(name, value):
        with engine.begin() as conn:
            conn.execute(delete(settings).where(settings.c.key == name))
            conn.execute(settings.insert().values(key=name, value=str(value)))

    def delete_setting(name):
        with engine.begin() as conn:
            conn.execute(delete(settings).where(settings.c.key == name))

    def trip_recording_enabled():
        return str(read_setting("trip_recording_enabled", "0")).lower() in (
            "1",
            "true",
            "yes",
            "on",
        )

    def trip_recording_since():
        try:
            return int(float(read_setting("trip_recording_since", 0) or 0))
        except (TypeError, ValueError):
            return 0

    def trip_merge_minutes():
        try:
            value = int(float(read_setting("trip_merge_minutes", 10)))
            if 0 <= value <= 120:
                return value
        except (TypeError, ValueError):
            pass
        return 10

    def tank_capacity():
        try:
            value = float(read_setting("tank_capacity_l", TANK_CAPACITY_L))
            if 30 <= value <= 200:
                return value
        except (TypeError, ValueError):
            pass
        return TANK_CAPACITY_L

    def stored_password_hash():
        with engine.connect() as conn:
            return conn.scalar(
                select(settings.c.value).where(settings.c.key == "owner_password")
            )

    def password_matches(candidate):
        stored = stored_password_hash()
        if stored is None:
            return secrets.compare_digest(owner.encode(), candidate.encode())
        try:
            scheme, rounds, salt, digest = stored.split("$")
            if scheme != "pbkdf2_sha256":
                return False
            actual = hashlib.pbkdf2_hmac(
                "sha256", candidate.encode(), bytes.fromhex(salt), int(rounds)
            ).hex()
            return secrets.compare_digest(actual, digest)
        except (ValueError, TypeError):
            return False

    def encode_password(password):
        salt = secrets.token_bytes(16)
        rounds = 210_000
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), salt, rounds
        ).hex()
        return f"pbkdf2_sha256${rounds}${salt.hex()}${digest}"

    public_origin = (
        public_origin
        or os.getenv("PUBLIC_ORIGIN", "")
        or "https://mytouareg.ishere.cn"
    ).rstrip("/")
    if vapid_private_key is None:
        vapid_private_key = os.getenv("VAPID_PRIVATE_KEY", "")
    vapid = (
        load_vapid(vapid_private_key) if vapid_private_key and not demo else None
    )
    vapid_subject = vapid_subject or os.getenv("VAPID_SUBJECT", "") or public_origin
    vapid_public_key = application_server_key(vapid) if vapid else None
    rp_id = urlparse(public_origin).hostname or "localhost"
    webauthn_challenges = {}

    def passkey_rows():
        with engine.connect() as conn:
            return (
                conn.execute(select(passkeys).order_by(passkeys.c.created.desc()))
                .mappings()
                .all()
            )

    def remember_challenge(challenge, kind):
        now = time.time()
        for key, (_, expires) in list(webauthn_challenges.items()):
            if expires <= now:
                webauthn_challenges.pop(key, None)
        webauthn_challenges[challenge] = (kind, now + 300)
        while len(webauthn_challenges) > 200:
            webauthn_challenges.pop(next(iter(webauthn_challenges)), None)

    def consume_challenge(credential, kind):
        try:
            raw = credential["response"]["clientDataJSON"]
            client = json.loads(base64url_to_bytes(raw))
            challenge = client["challenge"]
            entry = webauthn_challenges.get(challenge)
            if entry is None or entry[0] != kind or entry[1] <= time.time():
                raise ValueError
            webauthn_challenges.pop(challenge, None)
            return challenge
        except Exception:
            raise HTTPException(400, "WebAuthn challenge invalid or expired") from None

    def create_session(response):
        for token, expiry in list(sessions.items()):
            if expiry <= time.time():
                sessions.pop(token, None)
        token = secrets.token_urlsafe(32)
        sessions[token] = time.time() + DAY
        response.set_cookie(
            "viewer", token, secure=True, httponly=True, samesite="strict", max_age=DAY
        )

    @asynccontextmanager
    async def lifespan(app):
        nonlocal live_loop
        live_loop = asyncio.get_running_loop()
        DB.create_all(engine)
        with engine.begin() as conn:
            if "deleted_at" not in {
                column["name"]
                for column in inspect(conn).get_columns("trip_records")
            }:
                conn.execute(
                    text("ALTER TABLE trip_records ADD COLUMN deleted_at BIGINT")
                )
        if demo:
            demo_db.create_all(engine)
        with engine.begin() as conn:
            if demo and not conn.scalar(select(snapshots.c.captured).limit(1)):
                seed(conn, int(time.time()))
        if demo and read_setting("trip_recording_enabled") is None:
            write_setting("trip_recording_enabled", "1")
            write_setting("trip_recording_since", 0)
        migrate_legacy_maintenance()
        if demo:
            seed_demo_maintenance()
        backfill_push_events()
        yield
        live_clients.clear()
        engine.dispose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    if demo:
        app.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=["localhost", "127.0.0.1", "testserver"],
        )

    @app.middleware("http")
    async def privacy(req: Request, call_next):
        res = await call_next(req)
        if req.url.path.startswith("/api/"):
            res.headers["Cache-Control"] = "no-store"
            res.headers["Referrer-Policy"] = "no-referrer"
        else:
            # AMap JS API checks the key's domain whitelist from the HTTP Referer.
            # Sending origin-only to external resources keeps our URL path private.
            res.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        res.headers["X-Content-Type-Options"] = "nosniff"
        res.headers["X-Frame-Options"] = "DENY"
        return res

    @app.get("/api/ready")
    def readiness():
        try:
            with engine.connect() as conn:
                conn.execute(select(snapshots.c.captured).limit(1)).first()
        except SQLAlchemyError:
            raise HTTPException(503, "Storage unavailable") from None
        return {"ok": True}

    def viewer(req: Request):
        if not demo and sessions.get(req.cookies.get("viewer"), 0) <= time.time():
            raise HTTPException(401)

    def writer(authorization: str = Header(default="")):
        if demo or not secrets.compare_digest(
            authorization.encode(), ("Bearer " + device).encode()
        ):
            raise HTTPException(401)

    @app.post("/api/session")
    def login(data: Login, response: Response):
        if demo or not password_matches(data.key):
            raise HTTPException(401)
        create_session(response)
        return {"ok": True}

    @app.delete("/api/session")
    def logout(req: Request, response: Response):
        sessions.pop(req.cookies.get("viewer"), None)
        response.delete_cookie("viewer", secure=True, httponly=True, samesite="strict")
        return {"ok": True}

    @app.post("/api/password", dependencies=[Depends(viewer)])
    def change_password(payload: PasswordChange, req: Request):
        if demo:
            raise HTTPException(404)
        if not password_matches(payload.current):
            raise HTTPException(400, "当前密码不正确")
        if secrets.compare_digest(payload.current, payload.new):
            raise HTTPException(400, "新密码不能与当前密码相同")
        value = encode_password(payload.new)
        with engine.begin() as conn:
            conn.execute(delete(settings).where(settings.c.key == "owner_password"))
            conn.execute(settings.insert().values(key="owner_password", value=value))
        token = req.cookies.get("viewer")
        for other in list(sessions):
            if other != token:
                sessions.pop(other, None)
        if token:
            sessions[token] = time.time() + DAY
        return {"ok": True}

    @app.post("/api/alerts/seen", dependencies=[Depends(viewer)])
    def alerts_seen():
        seen = int(time.time())
        write_setting("alerts_seen_at", seen)
        return {"ok": True, "alertsSeenAt": seen}

    @app.get("/api/push/status", dependencies=[Depends(viewer)])
    def push_status():
        with engine.connect() as conn:
            count = conn.scalar(select(func.count()).select_from(push_subscriptions))
        return dict(
            configured=vapid is not None,
            publicKey=vapid_public_key,
            subscriptions=int(count or 0),
        )

    @app.post("/api/push/subscribe", dependencies=[Depends(viewer)])
    def push_subscribe(payload: PushSubscription):
        if vapid is None:
            raise HTTPException(503, "Push is not configured")
        if not push_endpoint_allowed(payload.endpoint):
            raise HTTPException(422, "Unsupported push endpoint")
        now = int(time.time())
        with push_lock, engine.begin() as conn:
            exists = conn.execute(
                select(push_subscriptions.c.endpoint).where(
                    push_subscriptions.c.endpoint == payload.endpoint
                )
            ).first()
            if exists is None:
                count = conn.scalar(
                    select(func.count()).select_from(push_subscriptions)
                )
                if (count or 0) >= MAX_PUSH_SUBSCRIPTIONS:
                    raise HTTPException(409, "Too many push subscriptions")
                conn.execute(
                    push_subscriptions.insert().values(
                        endpoint=payload.endpoint,
                        p256dh=payload.keys.p256dh,
                        auth=payload.keys.auth,
                        created=now,
                        updated=now,
                        failures=0,
                    )
                )
            else:
                conn.execute(
                    update(push_subscriptions)
                    .where(push_subscriptions.c.endpoint == payload.endpoint)
                    .values(
                        p256dh=payload.keys.p256dh,
                        auth=payload.keys.auth,
                        updated=now,
                        failures=0,
                    )
                )
            total = conn.scalar(select(func.count()).select_from(push_subscriptions))
        return dict(ok=True, subscriptions=int(total or 0))

    @app.post("/api/push/unsubscribe", dependencies=[Depends(viewer)])
    def push_unsubscribe(payload: PushUnsubscribe):
        with engine.begin() as conn:
            conn.execute(
                delete(push_subscriptions).where(
                    push_subscriptions.c.endpoint == payload.endpoint
                )
            )
        return {"ok": True}

    @app.post("/api/push/test", dependencies=[Depends(viewer)])
    def push_test():
        if vapid is None:
            raise HTTPException(503, "Push is not configured")
        with engine.connect() as conn:
            count = conn.scalar(select(func.count()).select_from(push_subscriptions))
        if not count:
            raise HTTPException(409, "No push subscription")
        now = int(time.time())
        result = dispatch_push_events(
            [
                dict(
                    key=f"test:{now}",
                    time=now,
                    kind="test",
                    title="测试通知",
                    message="这是一条测试通知，手机推送已开启。",
                )
            ]
        )
        if result["sent"] == 0:
            raise HTTPException(502, "Push delivery failed")
        return dict(ok=True, **result)

    @app.post("/api/tank-capacity", dependencies=[Depends(viewer)])
    def set_tank_capacity(payload: TankCapacity):
        write_setting("tank_capacity_l", payload.capacityL)
        notify_live()
        return {"ok": True, "capacityL": payload.capacityL}

    @app.post("/api/trip-recording", dependencies=[Depends(viewer)])
    def set_trip_recording(payload: TripRecording):
        now = int(time.time())
        if payload.enabled:
            if not trip_recording_enabled() or not trip_recording_since():
                write_setting("trip_recording_since", now)
            write_setting("trip_recording_enabled", "1")
        else:
            write_setting("trip_recording_enabled", "0")
        notify_live()
        return {"ok": True, "enabled": payload.enabled}

    @app.post("/api/trip-merge", dependencies=[Depends(viewer)])
    def set_trip_merge(payload: TripMergeGap):
        write_setting("trip_merge_minutes", payload.minutes)
        notify_live()
        return {"ok": True, "minutes": payload.minutes}

    @app.post("/api/maintenance", dependencies=[Depends(viewer)])
    def set_maintenance(payload: Maintenance, background_tasks: BackgroundTasks):
        unchanged = (
            read_setting("service_last_odo_km") == str(payload.lastOdoKm)
            and read_setting("service_interval_km") == str(payload.intervalKm)
        )
        write_setting("service_last_odo_km", payload.lastOdoKm)
        write_setting("service_interval_km", payload.intervalKm)
        if not unchanged:
            write_setting("service_alert_stage", 0)
        new_events = []
        event = record_maintenance_event(recent_rows())
        if event is not None:
            new_events = queue_new_push_events([event])
        if new_events and vapid is not None:
            background_tasks.add_task(dispatch_push_events, new_events)
        notify_live()
        return {"ok": True}

    def validate_maintenance_record_payload(payload):
        item_ids = list(dict.fromkeys(payload.items))
        if any(item_id not in MAINTENANCE_ITEM_IDS for item_id in item_ids):
            raise HTTPException(422, "Unknown maintenance item")
        custom_items = []
        for raw in payload.customItems:
            cleaned = raw.strip()
            if not cleaned:
                continue
            if len(cleaned) > 80:
                raise HTTPException(422, "Custom maintenance item is too long")
            custom_items.append(cleaned)
        if not item_ids and not custom_items:
            raise HTTPException(422, "At least one maintenance item is required")
        note = payload.note.strip()
        if len(note) > 500:
            raise HTTPException(422, "Maintenance note is too long")
        service_date = payload.serviceDate
        if service_date == "":
            service_date = None
        if service_date is not None:
            try:
                parsed = date.fromisoformat(service_date)
            except (TypeError, ValueError):
                raise HTTPException(422, "Invalid service date") from None
            if parsed > maintenance_today():
                raise HTTPException(422, "Service date cannot be in the future")
            service_date = parsed.isoformat()
        return dict(
            service_date=service_date,
            odo_km=round(payload.odoKm, 1),
            items=item_ids,
            custom_items=custom_items,
            note=note,
        )

    @app.get("/api/maintenance/records", dependencies=[Depends(viewer)])
    def list_maintenance_records():
        return {"records": get_maintenance_records()}

    @app.post("/api/maintenance/records", dependencies=[Depends(viewer)])
    def create_maintenance_record(
        payload: MaintenanceRecordIn, background_tasks: BackgroundTasks
    ):
        record = validate_maintenance_record_payload(payload)
        record_id = insert_maintenance_record(**record)
        new_events = []
        event = record_maintenance_event(recent_rows())
        if event is not None:
            new_events = queue_new_push_events([event])
        if new_events and vapid is not None:
            background_tasks.add_task(dispatch_push_events, new_events)
        notify_live()
        return {"ok": True, "id": record_id}

    @app.put("/api/maintenance/records/{record_id}", dependencies=[Depends(viewer)])
    def update_maintenance_record(
        record_id: int,
        payload: MaintenanceRecordIn,
        background_tasks: BackgroundTasks,
    ):
        record = validate_maintenance_record_payload(payload)
        with engine.begin() as conn:
            result = conn.execute(
                update(maintenance_records)
                .where(maintenance_records.c.id == record_id)
                .values(
                    service_date=record["service_date"],
                    odo_km=record["odo_km"],
                    items=record["items"],
                    custom_items=record["custom_items"],
                    note=record["note"],
                    updated_at=int(time.time()),
                )
            )
        if not result.rowcount:
            raise HTTPException(404, "Maintenance record not found")
        new_events = []
        event = record_maintenance_event(recent_rows())
        if event is not None:
            new_events = queue_new_push_events([event])
        if new_events and vapid is not None:
            background_tasks.add_task(dispatch_push_events, new_events)
        notify_live()
        return {"ok": True}

    @app.delete(
        "/api/maintenance/records/{record_id}", dependencies=[Depends(viewer)]
    )
    def delete_maintenance_record(
        record_id: int, background_tasks: BackgroundTasks
    ):
        with engine.begin() as conn:
            result = conn.execute(
                delete(maintenance_records).where(
                    maintenance_records.c.id == record_id
                )
            )
        if not result.rowcount:
            raise HTTPException(404, "Maintenance record not found")
        new_events = []
        event = record_maintenance_event(recent_rows())
        if event is not None:
            new_events = queue_new_push_events([event])
        if new_events and vapid is not None:
            background_tasks.add_task(dispatch_push_events, new_events)
        notify_live()
        return {"ok": True}

    @app.get("/api/webauthn/status")
    def webauthn_status():
        return {"available": bool(passkey_rows()), "count": len(passkey_rows())}

    @app.post("/api/webauthn/register/options", dependencies=[Depends(viewer)])
    def webauthn_register_options():
        existing = [
            PublicKeyCredentialDescriptor(id=bytes(row["credential_id"]))
            for row in passkey_rows()
        ]
        options = generate_registration_options(
            rp_id=rp_id,
            rp_name="云·途锐",
            user_id=b"touareg-owner-v1",
            user_name="owner",
            user_display_name="车主",
            timeout=60000,
            attestation=AttestationConveyancePreference.NONE,
            authenticator_selection=AuthenticatorSelectionCriteria(
                authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
            exclude_credentials=existing,
        )
        data = json.loads(options_to_json(options))
        remember_challenge(data["challenge"], "register")
        return data

    @app.post("/api/webauthn/register/verify", dependencies=[Depends(viewer)])
    def webauthn_register_verify(payload: dict):
        challenge = consume_challenge(payload, "register")
        try:
            verified = verify_registration_response(
                credential=payload,
                expected_challenge=base64url_to_bytes(challenge),
                expected_rp_id=rp_id,
                expected_origin=public_origin,
                require_user_verification=True,
            )
        except Exception:
            raise HTTPException(400, "Face ID 注册验证失败") from None
        with engine.begin() as conn:
            conn.execute(
                delete(passkeys).where(
                    passkeys.c.credential_id == verified.credential_id
                )
            )
            conn.execute(
                passkeys.insert().values(
                    credential_id=verified.credential_id,
                    public_key=verified.credential_public_key,
                    sign_count=verified.sign_count,
                    created=int(time.time()),
                )
            )
        return {"ok": True}

    @app.post("/api/webauthn/login/options")
    def webauthn_login_options():
        rows = passkey_rows()
        if not rows:
            raise HTTPException(404, "尚未启用 Face ID 登录")
        options = generate_authentication_options(
            rp_id=rp_id,
            timeout=60000,
            allow_credentials=[
                PublicKeyCredentialDescriptor(id=bytes(row["credential_id"]))
                for row in rows
            ],
            user_verification=UserVerificationRequirement.REQUIRED,
        )
        data = json.loads(options_to_json(options))
        remember_challenge(data["challenge"], "login")
        return data

    @app.post("/api/webauthn/login/verify")
    def webauthn_login_verify(payload: dict, response: Response):
        challenge = consume_challenge(payload, "login")
        try:
            raw_id = payload.get("rawId") or payload.get("id")
            credential_id = base64url_to_bytes(raw_id)
            rows = passkey_rows()
            row = next(
                (r for r in rows if bytes(r["credential_id"]) == credential_id), None
            )
            if row is None:
                raise ValueError
            verified = verify_authentication_response(
                credential=payload,
                expected_challenge=base64url_to_bytes(challenge),
                expected_rp_id=rp_id,
                expected_origin=public_origin,
                credential_public_key=bytes(row["public_key"]),
                credential_current_sign_count=row["sign_count"],
                require_user_verification=True,
            )
        except Exception:
            raise HTTPException(400, "Face ID 登录验证失败") from None
        with engine.begin() as conn:
            conn.execute(
                passkeys.update()
                .where(passkeys.c.credential_id == row["credential_id"])
                .values(sign_count=verified.new_sign_count)
            )
        create_session(response)
        return {"ok": True}

    @app.post("/api/webauthn/remove", dependencies=[Depends(viewer)])
    def webauthn_remove():
        with engine.begin() as conn:
            conn.execute(delete(passkeys))
        return {"ok": True, "count": 0}

    @app.post("/api/collection-failures", dependencies=[Depends(writer)])
    def collection_failed(report: CollectionFailure):
        now = int(time.time())
        if not now - 90 <= report.attempted <= now + 5:
            raise HTTPException(422, "Invalid attempt time")
        try:
            with engine.begin() as conn:
                conn.execute(
                    failures.insert().values(**report.model_dump(), received=now)
                )
                conn.execute(
                    delete(failures).where(failures.c.attempted < now - 30 * DAY)
                )
                conn.execute(
                    delete(snapshots).where(snapshots.c.captured < now - 30 * DAY)
                )
        except IntegrityError:
            raise HTTPException(409, "Duplicate attempt")
        notify_live()
        return {"ok": True}

    @app.post("/api/snapshots", dependencies=[Depends(writer)])
    def ingest(upload: Upload, background_tasks: BackgroundTasks):
        now = int(time.time())
        if not now - DAY <= upload.captured <= now + 5:
            raise HTTPException(422, "Invalid capture time")
        data = upload.snapshot.clean()
        if upload.position is not None:
            data["position"] = upload.position.model_dump()
        else:
            data.setdefault("position", None)
        try:
            with engine.begin() as conn:
                conn.execute(
                    delete(failures).where(failures.c.attempted < now - 30 * DAY)
                )
                conn.execute(
                    snapshots.insert().values(
                        captured=upload.captured, received=now, data=data
                    )
                )
                record_daily_stats(conn, upload.captured, data)
                conn.execute(
                    delete(snapshots).where(snapshots.c.captured < now - 30 * DAY)
                )
        except IntegrityError:
            raise HTTPException(409, "Duplicate capture time")
        process_snapshot_change(recent_rows(now), background_tasks)
        notify_live()
        return {"ok": True}

    # The on-car probe cannot rely on a browser. These two write routes are
    # intentionally also available over the temporary HTTP-only nginx prefix
    # so the QNX program needs no TLS stack. They require DEVICE_KEY.
    @app.post("/api/probe/heartbeat", dependencies=[Depends(writer)])
    def probe_heartbeat(beat: ProbeBeat):
        now = int(time.time())
        with engine.begin() as conn:
            conn.execute(
                probe_beats.insert().values(
                    received=now,
                    seq=beat.seq,
                    uptime=beat.uptime,
                    sent=beat.sent,
                    snapshot=beat.snapshot,
                    detail=beat.detail,
                )
            )
            conn.execute(
                delete(probe_beats).where(probe_beats.c.received < now - 30 * DAY)
            )
        return {"ok": True, "now": now}

    @app.post("/api/probe/snapshot", dependencies=[Depends(writer)])
    def probe_snapshot(upload: ProbeSnapshot, background_tasks: BackgroundTasks):
        now = int(time.time())
        data = upload.snapshot.clean()
        try:
            with engine.begin() as conn:
                conn.execute(
                    snapshots.insert().values(captured=now, received=now, data=data)
                )
                record_daily_stats(conn, now, data)
                conn.execute(
                    delete(snapshots).where(snapshots.c.captured < now - 30 * DAY)
                )
        except IntegrityError:
            raise HTTPException(409, "Duplicate capture time")
        process_snapshot_change(recent_rows(now), background_tasks)
        notify_live()
        return {"ok": True, "now": now}

    @app.post("/api/probe/snapshots", dependencies=[Depends(writer)])
    def probe_snapshots(batch: ProbeSnapshotBatch, background_tasks: BackgroundTasks):
        """Upload queued snapshots with their original capture time (offline backfill)."""
        now = int(time.time())
        accepted = duplicates = rejected = 0
        # 车机没有 RTC：刚启动时 snapshot.ts 是很小的开机秒数（< 30天）。
        # 对明显 boot-relative 的整批时间戳，以“最新一条=现在”平移回真实时间，
        # 保留快照间相对间隔；真正过期的 4 天前上传仍拒绝，正常可信时间戳不受影响。
        raw_caps = [item.captured for item in batch.items]
        shift = 0
        if raw_caps and max(raw_caps) < 30 * DAY:
            shift = now - max(raw_caps)
        elif raw_caps and min(raw_caps) > now + 5:
            # 旧时钟校准版误把 uptime 毫秒当秒，多乘了1000 -> 整批在未来。
            # 逐条上传时把最新一条拉回现在，先恢复实时；客户端稍后再修。
            shift = now - max(raw_caps)
        with engine.begin() as conn:
            wanted = [captured + shift for captured in raw_caps]
            existing = set(
                conn.execute(
                    select(snapshots.c.captured).where(snapshots.c.captured.in_(wanted))
                )
                .scalars()
                .all()
            )
            for item, shifted in zip(batch.items, wanted):
                captured = shifted
                if captured < now - 3 * DAY or captured > now + 5:
                    rejected += 1
                    continue
                if captured in existing:
                    duplicates += 1
                    continue
                data = item.snapshot.clean()
                conn.execute(
                    snapshots.insert().values(captured=captured, received=now, data=data)
                )
                record_daily_stats(conn, captured, data)
                existing.add(captured)
                accepted += 1
            conn.execute(delete(snapshots).where(snapshots.c.captured < now - 30 * DAY))
        if accepted:
            process_snapshot_change(recent_rows(now), background_tasks)
            notify_live()
        return dict(ok=True, accepted=accepted, duplicates=duplicates, rejected=rejected)

    @app.get("/api/probe/heartbeats", dependencies=[Depends(viewer)])
    def probe_heartbeats():
        now = int(time.time())
        with engine.connect() as conn:
            rows = (
                conn.execute(
                    select(probe_beats)
                    .where(probe_beats.c.received >= now - 30 * DAY)
                    .order_by(probe_beats.c.id.desc())
                    .limit(200)
                )
                .mappings()
                .all()
            )
        return {"now": now, "items": [dict(row) for row in rows]}

    if demo:
        # Demo uses one process and an isolated SQLite file. No device dispatch.
        demo_lock = Lock()
        receipts = Table(
            "demo_receipts",
            demo_db,
            Column("revision", String(32), primary_key=True),
            Column("at", BigInteger, nullable=False),
            Column("action", String(32), nullable=False),
            Column("sequence", Integer, nullable=False),
        )

        @app.post("/api/simulation")
        def simulate_action(request: Simulation):
            with demo_lock, engine.begin() as conn:
                now = int(time.time())
                row = conn.execute(
                    select(snapshots).order_by(snapshots.c.captured.desc()).limit(1)
                ).first()
                allowed, _ = demo_actions(row, now)
                if (
                    not row
                    or request.revision != row.data.get("revision")
                    or request.action not in allowed
                ):
                    raise HTTPException(409, "Refresh the simulated state")
                changes = (
                    {"locked": True}
                    if request.action == "lock"
                    else {"windowsOpen": False}
                )
                data = {**row.data, **changes, "revision": secrets.token_hex(16)}
                conn.execute(delete(snapshots).where(snapshots.c.captured == now))
                conn.execute(
                    snapshots.insert().values(captured=now, received=now, data=data)
                )
                seq = (
                    conn.scalar(
                        select(receipts.c.sequence)
                        .order_by(receipts.c.sequence.desc())
                        .limit(1)
                    )
                    or 0
                ) + 1
                conn.execute(
                    receipts.insert().values(
                        revision=request.revision,
                        at=now,
                        action=request.action,
                        sequence=seq,
                    )
                )
                conn.execute(delete(receipts).where(receipts.c.sequence <= seq - 20))
            notify_live()
            return {"simulated": True}

        @app.post("/api/demo/{kind}")
        def simulate(kind: str):
            if kind not in (
                "window",
                "park",
                "drive",
                "reset",
                "offline",
                "unreachable",
            ):
                raise HTTPException(404)
            now = int(time.time())
            with demo_lock, engine.begin() as conn:
                conn.execute(delete(failures))
                if kind == "reset":
                    conn.execute(delete(snapshots))
                    seed(conn, now)
                    conn.execute(delete(receipts))
                elif kind in ("offline", "unreachable"):
                    conn.execute(
                        delete(snapshots).where(snapshots.c.captured >= now - 300)
                    )
                    conn.execute(snapshots.insert().values(**sample("park", now - 300)))
                    if kind == "unreachable":
                        conn.execute(
                            failures.insert().values(
                                attempted=now, received=now, reason="connection"
                            )
                        )
                else:
                    conn.execute(delete(snapshots).where(snapshots.c.captured == now))
                    conn.execute(snapshots.insert().values(**sample(kind, now)))
            notify_live()
            return {"ok": True}

    @app.post("/api/observation", dependencies=[Depends(viewer)])
    def observation(interval: ParkingInterval):
        with engine.connect() as conn:
            result = analyze(conn, snapshots, interval, int(time.time()))
            result["failedAttempts"] = conn.scalar(
                select(func.count())
                .select_from(failures)
                .where(
                    failures.c.attempted > interval.locked,
                    failures.c.attempted <= interval.end,
                )
            )
            return result

    def save_fuel_events(rows):
        found = detect_fuel_events(rows)
        if not rows:
            return
        oldest = min(row["captured"] for row in rows)
        found_by_at = {event["at"]: event for event in found}
        try:
            with engine.begin() as conn:
                existing = set(
                    conn.execute(
                        select(fuel_events.c.at).where(fuel_events.c.at >= oldest)
                    )
                    .scalars()
                    .all()
                )
                # Reconcile only the window represented by rows: remove stale
                # split events (e.g. 16->26 then 29->57) after merging rules
                # change, without touching older historical events.
                stale = existing - set(found_by_at)
                for at in stale:
                    conn.execute(delete(fuel_events).where(fuel_events.c.at == at))
                for event in found:
                    if event["at"] in existing:
                        conn.execute(
                            fuel_events.update()
                            .where(fuel_events.c.at == event["at"])
                            .values(**event)
                        )
                    else:
                        conn.execute(fuel_events.insert().values(**event))
        except IntegrityError:
            pass

    def fuel_payload(rows):
        with engine.connect() as conn:
            raw = (
                conn.execute(select(fuel_events).order_by(fuel_events.c.at))
                .mappings()
                .all()
            )
        tank = tank_capacity()
        events = []
        total_liters = 0.0
        interval_liters = 0.0
        total_km = 0.0
        previous = None
        for row in raw:
            event = dict(row)
            event["liters_est"] = round(
                (event["after_pct"] - event["before_pct"]) / 100 * tank, 1
            )
            total_liters += event["liters_est"]
            distance = None
            avg = None
            if previous is not None and event.get("odo_km") is not None and previous.get("odo_km") is not None:
                distance = round(event["odo_km"] - previous["odo_km"], 1)
                if distance > 0:
                    avg = round(event["liters_est"] / distance * 100, 1)
                    interval_liters += event["liters_est"]
                    total_km += distance
            events.append(dict(event, distanceKm=distance, avgL100=avg))
            previous = event
        ordered = list(reversed(rows))
        step = max(1, len(ordered) // 120)
        series = [
            dict(
                t=row["captured"],
                fuelPct=row["data"].get("fuelPct"),
                rangeKm=row["data"].get("rangeKm"),
            )
            for index, row in enumerate(ordered)
            if index % step == 0 or index == len(ordered) - 1
        ]
        last_odo = _number(rows[0]["data"].get("odoKm")) if rows else None
        return dict(
            tankCapacityL=tank,
            events=events,
            series=series,
            summary=dict(
                fills=len(events),
                totalLiters=round(total_liters, 1),
                distanceKm=(round(total_km, 1) if total_km else None),
                avgL100=(round(interval_liters / total_km * 100, 1) if total_km else None),
                lastFillAt=(events[-1]["at"] if events else None),
                sinceFillKm=(
                    round(last_odo - previous["odo_km"], 1)
                    if events and last_odo is not None and previous.get("odo_km") is not None and last_odo >= previous["odo_km"]
                    else None
                ),
            ),
        )


    def record_daily_stats(conn, captured, data):
        """Incrementally keep light long-term daily aggregates (UTC+8 day)."""
        day = local_day(captured)
        current = (
            conn.execute(select(daily_stats).where(daily_stats.c.day == day))
            .mappings()
            .first()
        )
        if current is None:
            stats = dict(
                day=day,
                tire_sum={},
                tire_count={},
                tire_min={},
                outside_sum=0.0,
                outside_count=0,
                battery_sum=0.0,
                battery_count=0,
                battery_min=None,
                battery_max=None,
                samples=0,
                updated_at=int(captured),
            )
        else:
            stats = dict(current)
        sums = dict(stats.get("tire_sum") or {})
        counts = dict(stats.get("tire_count") or {})
        lows = dict(stats.get("tire_min") or {})
        if data.get("parked") is True:
            for key in TIRE_KEYS:
                value = _number((data.get("tires") or {}).get(key))
                if value is None:
                    continue
                sums[key] = round(float(sums.get(key, 0.0)) + value, 3)
                counts[key] = int(counts.get(key, 0)) + 1
                if key not in lows or value < lows[key]:
                    lows[key] = value
            outside = _number(data.get("outsideTempC"))
            if outside is not None:
                stats["outside_sum"] = float(stats.get("outside_sum") or 0.0) + outside
                stats["outside_count"] = int(stats.get("outside_count") or 0) + 1
        stats.update(
            tire_sum=sums,
            tire_count=counts,
            tire_min=lows,
            samples=int(stats.get("samples") or 0) + 1,
            updated_at=int(captured),
        )
        fuel = _number(data.get("fuelPct"))
        if fuel is not None:
            previous_fuel = (
                conn.execute(
                    select(daily_fuel).where(daily_fuel.c.day == day)
                )
                .mappings()
                .first()
            )
            if previous_fuel is None:
                conn.execute(
                    daily_fuel.insert().values(
                        day=day,
                        first_pct=fuel,
                        first_at=int(captured),
                        last_pct=fuel,
                        updated_at=int(captured),
                    )
                )
            else:
                conn.execute(
                    daily_fuel.update()
                    .where(daily_fuel.c.day == day)
                    .values(last_pct=fuel, updated_at=int(captured))
                )
        if current is None:
            conn.execute(daily_stats.insert().values(**stats))
        else:
            conn.execute(
                daily_stats.update()
                .where(daily_stats.c.day == day)
                .values(**{k: v for k, v in stats.items() if k != "day"})
            )

    def save_trip_records(items):
        """Persist completed trips so week/month analytics survive the raw window."""
        if not items:
            return
        now = int(time.time())
        try:
            with engine.begin() as conn:
                existing = {
                    row[0]: (row[1], row[2])
                    for row in conn.execute(
                        select(
                            trip_records.c.start,
                            trip_records.c.payload,
                            trip_records.c.deleted_at,
                        )
                    ).all()
                }
                # A trip's start snapshot eventually falls out of the rolling
                # 8640-row window. Recomputing then yields the same finished trip
                # (same end snapshot) with a later start; old code inserted a new
                # primary-key row each time, inflating daily km (e.g. Dec 27 had
                # 375 rows for 4 real trips). Collapse by the stable end time and
                # keep the earliest/most complete copy.
                by_end = {}
                for start, (payload, deleted_at) in existing.items():
                    if deleted_at is not None or not isinstance(payload, dict):
                        continue
                    end = payload.get("end")
                    if end is not None:
                        by_end.setdefault(end, []).append(start)
                for end, starts in list(by_end.items()):
                    if len(starts) <= 1:
                        continue
                    keep = max(
                        starts,
                        key=lambda start: (
                            existing[start][0].get("km") or 0,
                            -start,
                        ),
                    )
                    for start in starts:
                        if start == keep:
                            continue
                        conn.execute(
                            delete(trip_records).where(trip_records.c.start == start)
                        )
                        existing.pop(start, None)
                    by_end[end] = [keep]

                for trip in sorted(items, key=lambda item: item.get("start", 0)):
                    old, deleted_at = existing.get(trip["start"], (None, None))
                    if deleted_at is not None:
                        continue
                    if old == trip:
                        continue
                    if old is not None:
                        conn.execute(
                            trip_records.update()
                            .where(trip_records.c.start == trip["start"])
                            .values(
                                end=trip["end"],
                                km=trip["km"],
                                payload=trip,
                                recorded=now,
                            )
                        )
                        old_end = old.get("end") if isinstance(old, dict) else None
                        if old_end != trip["end"]:
                            if old_end in by_end:
                                by_end[old_end] = [
                                    start for start in by_end[old_end]
                                    if start != trip["start"]
                                ]
                            by_end.setdefault(trip["end"], []).append(trip["start"])
                        existing[trip["start"]] = (trip, None)
                        continue
                    peers = by_end.get(trip["end"], [])
                    if peers:
                        peer_start = peers[0]
                        peer_payload = existing[peer_start][0]
                        if (peer_payload.get("km") or 0) >= (trip.get("km") or 0):
                            # Same finished trip computed again after the start
                            # row fell out of the rolling window; keep the older
                            # complete record, do not duplicate it.
                            continue
                        for start in peers:
                            conn.execute(
                                delete(trip_records).where(trip_records.c.start == start)
                            )
                            existing.pop(start, None)
                    conn.execute(
                        trip_records.insert().values(
                            start=trip["start"],
                            end=trip["end"],
                            km=trip["km"],
                            payload=trip,
                            recorded=now,
                        )
                    )
                    existing[trip["start"]] = (trip, None)
                    by_end[trip["end"]] = [trip["start"]]
                # If short P-stops were merged, previously stored sub-trips are
                # contained inside the merged interval. Remove them so daily
                # stats do not count both the merged trip and its old pieces.
                item_starts = {trip["start"] for trip in items}
                remaining = conn.execute(
                    select(trip_records.c.start, trip_records.c.end).where(
                        trip_records.c.deleted_at.is_(None)
                    )
                ).all()
                for rec_start, rec_end in remaining:
                    if rec_start in item_starts:
                        continue
                    if any(
                        trip["start"] <= rec_start and rec_end <= trip["end"]
                        for trip in items
                    ):
                        conn.execute(
                            delete(trip_records).where(trip_records.c.start == rec_start)
                        )
        except IntegrityError:
            pass

    def save_recordable_trips(items, rows):
        if not trip_recording_enabled():
            return
        since = trip_recording_since()
        if since:
            received_by_capture = {
                row["captured"]: row["received"] for row in rows
            }
            items = [
                trip
                for trip in items
                if received_by_capture.get(trip["end"], 0) >= since
            ]
        save_trip_records(items)

    def daily_summary(days=30):
        now = int(time.time())
        cutoff = local_day(now - (days - 1) * DAY)
        with engine.connect() as conn:
            stored = (
                conn.execute(
                    select(daily_stats)
                    .where(daily_stats.c.day >= cutoff)
                    .order_by(daily_stats.c.day)
                )
                .mappings()
                .all()
            )
            trip_rows = conn.execute(
                select(
                    trip_records.c.start, trip_records.c.end, trip_records.c.km
                ).where(
                    trip_records.c.start >= now - days * DAY,
                    trip_records.c.deleted_at.is_(None),
                )
            ).all()
            stored_fuel = {
                row["day"]: row
                for row in conn.execute(
                    select(daily_fuel).where(daily_fuel.c.day >= cutoff)
                ).mappings()
            }
        out = {}
        for row in stored:
            day = row["day"]
            tire = {}
            for key in TIRE_KEYS:
                count = (row["tire_count"] or {}).get(key, 0)
                tire[key] = (
                    round((row["tire_sum"] or {}).get(key, 0.0) / count, 2)
                    if count
                    else None
                )
            out[day] = dict(
                day=day,
                km=0.0,
                driveSec=0,
                tripCount=0,
                tire=tire,
                tireSamples=sum((row["tire_count"] or {}).values()),
                outsideTempC=(
                    round(row["outside_sum"] / row["outside_count"], 1)
                    if row["outside_count"]
                    else None
                ),
                fuelStartPct=(stored_fuel.get(day) or {}).get("first_pct"),
                fuelEndPct=(stored_fuel.get(day) or {}).get("last_pct"),
                fuelFirstAt=(stored_fuel.get(day) or {}).get("first_at"),
            )
        for start, end, km in trip_rows:
            day = local_day(start)
            if day > local_day(now) or day < cutoff:
                continue
            item = out.setdefault(
                day,
                dict(
                    day=day,
                    km=0.0,
                    driveSec=0,
                    tripCount=0,
                    tire={k: None for k in TIRE_KEYS},
                    tireSamples=0,
                    outsideTempC=None,
                    fuelStartPct=None,
                    fuelEndPct=None,
                    fuelFirstAt=None,
                ),
            )
            item["km"] = round(item["km"] + km, 1)
            item["driveSec"] += max(0, int(end - start))
            item["tripCount"] += 1
        return [out[k] for k in sorted(out)]

    def tire_summary(daily):
        series = [d for d in daily if d.get("tireSamples", 0) > 0]
        ords = {}
        for d in series:
            try:
                ords[d["day"]] = date.fromisoformat(d["day"]).toordinal()
            except ValueError:
                pass
        wheels = {}
        for key in TIRE_KEYS:
            points = [
                (ords[d["day"]], d["tire"][key])
                for d in series
                if d["day"] in ords and d["tire"].get(key) is not None
            ]
            delta = per7 = None
            if len(points) >= 2:
                delta = round(points[-1][1] - points[0][1], 2)
                span = points[-1][0] - points[0][0]
                if span > 0:
                    per7 = round(delta * 7.0 / span, 2)
            wheels[key] = dict(
                latest=(points[-1][1] if points else None),
                delta=delta,
                per7=per7,
                days=len(points),
            )
        suspects = []
        if len(series) >= 3:
            for key in TIRE_KEYS:
                reading = wheels[key]
                if (
                    reading["delta"] is not None
                    and reading["delta"] <= -0.15
                    and all(
                        other == key
                        or (
                            wheels[other]["delta"] is not None
                            and wheels[other]["delta"] >= -0.05
                        )
                        for other in TIRE_KEYS
                    )
                ):
                    suspects.append(key)
        return dict(
            days=[
                dict(
                    day=d["day"],
                    outsideTempC=d.get("outsideTempC"),
                    **{k: d["tire"].get(k) for k in TIRE_KEYS},
                )
                for d in series[-14:]
            ],
            wheels=wheels,
            suspects=suspects,
            daysWithData=len(series),
        )


    def week_summary(daily, now):
        clock = time.gmtime(now + LOCAL_TZ_OFFSET)
        today_start = now - (clock.tm_hour * 3600 + clock.tm_min * 60 + clock.tm_sec)
        start_epoch = today_start - clock.tm_wday * DAY
        start_day = local_day(start_epoch)
        days = [d for d in daily if d["day"] >= start_day]
        with engine.connect() as conn:
            adds = conn.execute(
                select(fuel_events.c.at, fuel_events.c.before_pct, fuel_events.c.after_pct)
                .where(fuel_events.c.at >= start_epoch)
            ).mappings().all()
        first = next((d for d in days if d.get("fuelStartPct") is not None), None)
        last = next((d for d in reversed(days) if d.get("fuelEndPct") is not None), None)
        km = round(sum(d["km"] for d in days), 1)
        fuel_km = round(
            sum(d["km"] for d in days if first is not None and d["day"] >= first["day"]),
            1,
        )
        drive_sec = int(sum(d["driveSec"] for d in days))
        tracking_start = (first or {}).get("fuelFirstAt")
        added = round(
            sum(
                e["after_pct"] - e["before_pct"]
                for e in adds
                if tracking_start is not None and e["at"] >= tracking_start
            ),
            1,
        )
        used_pct = None
        liters = None
        avg_l100 = None
        estimated_range = None
        if first is not None and last is not None:
            used_pct = round(first["fuelStartPct"] - last["fuelEndPct"] + added, 1)
            tank = tank_capacity()
            if used_pct > 0:
                liters = round(used_pct / 100 * tank, 1)
                if fuel_km >= 1:
                    candidate = round(liters / fuel_km * 100, 1)
                    if 1 <= candidate <= 50:
                        avg_l100 = candidate
            if (
                avg_l100
                and last.get("fuelEndPct") is not None
                and last["fuelEndPct"] > 0
            ):
                estimated_range = round(last["fuelEndPct"] * tank / avg_l100)
        return dict(
            startDay=start_day,
            days=len(days),
            km=km,
            fuelKm=fuel_km,
            driveSec=drive_sec,
            tripCount=sum(d["tripCount"] for d in days),
            fuelStartPct=(first or {}).get("fuelStartPct"),
            fuelEndPct=(last or {}).get("fuelEndPct"),
            fuelDataFrom=(first or {}).get("day"),
            fuelAddedPct=added,
            fuelUsedL=liters,
            avgL100=avg_l100,
            estimatedRangeKm=estimated_range,
        )


    def recent_rows(now=None):
        now = now or int(time.time())
        with engine.connect() as conn:
            return (
                conn.execute(
                    select(snapshots)
                    .where(snapshots.c.captured >= now - DAY * 30)
                    .order_by(snapshots.c.captured.desc())
                    .limit(8640)
                )
                .mappings()
                .all()
            )

    def refresh_analytics(rows=None):
        """Keep derived trip/fuel records current even when no browser is open."""
        if rows is None:
            rows = recent_rows()
        save_fuel_events(rows)
        if trip_recording_enabled():
            save_recordable_trips(trips(rows, tank_capacity(), True, trip_merge_minutes() * 60), rows)


    def maintenance_plan_payload():
        overrides = {}
        raw = read_setting("maintenance_plan")
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict) and isinstance(parsed.get("overrides"), dict):
                    overrides = parsed["overrides"]
            except (TypeError, ValueError):
                overrides = {}
        items = []
        for base in MAINTENANCE_ITEMS:
            item = dict(base)
            item["enabled"] = True
            for key in ("firstKm", "firstMonths", "capacity", "spec"):
                item.setdefault(key, None)
            override = overrides.get(item["id"])
            if isinstance(override, dict):
                value = override.get("intervalKm")
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and 1000 <= value <= 500000
                ):
                    item["intervalKm"] = value
                value = override.get("intervalMonths")
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and 1 <= value <= 240
                ):
                    item["intervalMonths"] = int(value)
                if isinstance(override.get("enabled"), bool):
                    item["enabled"] = override["enabled"]
            items.append(item)
        return dict(
            profile=dict(MAINTENANCE_PROFILE),
            items=items,
            specs=[dict(spec) for spec in MAINTENANCE_SPECS],
        )

    def get_maintenance_records():
        with engine.connect() as conn:
            rows = conn.execute(select(maintenance_records)).mappings().all()
        records = []
        for row in rows:
            raw_items = row["items"]
            raw_custom = row["custom_items"]
            records.append(
                dict(
                    id=row["id"],
                    date=row["service_date"],
                    odoKm=row["odo_km"],
                    items=list(raw_items) if isinstance(raw_items, list) else [],
                    customItems=list(raw_custom) if isinstance(raw_custom, list) else [],
                    note=row["note"] or "",
                    createdAt=row["created_at"],
                    updatedAt=row["updated_at"],
                )
            )
        records.sort(
            key=lambda record: (
                record["date"] is not None,
                record["date"] or "",
                record["odoKm"],
                record["id"],
            ),
            reverse=True,
        )
        return records

    def latest_item_record(records, item_id):
        candidates = [
            record
            for record in records
            if item_id in (record.get("items") or [])
        ]
        if not candidates:
            return None
        dated = [record for record in candidates if record.get("date")]
        if dated:
            return max(
                dated,
                key=lambda record: (record["date"], record["odoKm"], record["id"]),
            )
        return max(candidates, key=lambda record: (record["odoKm"], record["id"]))

    def maintenance_records_payload(rows, records=None, plan=None, now=None):
        now = int(now or time.time())
        today = maintenance_today(now)
        current = next(
            (
                _number(row["data"].get("odoKm"))
                for row in rows
                if _number(row["data"].get("odoKm")) is not None
            ),
            None,
        )
        plan = plan or maintenance_plan_payload()
        records = records if records is not None else get_maintenance_records()
        items = []
        urgent = []
        due_count = 0
        soon_count = 0
        unrecorded_count = 0
        attention_count = 0
        for base in plan["items"]:
            item = dict(base)
            last = latest_item_record(records, item["id"])
            last_payload = None
            remaining_km = None
            remaining_days = None
            next_odo = None
            next_date = None
            status = "unrecorded"
            due_by = None
            progress = 0.0
            urgency = None
            attention = False
            if last is not None:
                last_payload = dict(
                    recordId=last["id"],
                    date=last["date"],
                    odoKm=last["odoKm"],
                )
                ratio_km = None
                ratio_days = None
                if item.get("intervalKm") and current is not None:
                    next_odo = round(last["odoKm"] + item["intervalKm"], 1)
                    remaining_km = round(next_odo - current, 1)
                    ratio_km = (current - last["odoKm"]) / item["intervalKm"]
                if item.get("intervalMonths") and last.get("date"):
                    try:
                        last_date = date.fromisoformat(last["date"])
                    except (TypeError, ValueError):
                        last_date = None
                    if last_date is not None:
                        months = int(item["intervalMonths"])
                        next_date = add_months(last_date, months).isoformat()
                        remaining_days = (
                            date.fromisoformat(next_date) - today
                        ).days
                        ratio_days = (today - last_date).days / (months * 30.44)
                if ratio_km is None and ratio_days is None:
                    status = "unknown"
                else:
                    overdue = (
                        remaining_km is not None and remaining_km <= 0
                    ) or (
                        remaining_days is not None and remaining_days <= 0
                    )
                    soon = (not overdue) and (
                        (remaining_km is not None and remaining_km <= 2000)
                        or (remaining_days is not None and remaining_days <= 30)
                    )
                    status = "overdue" if overdue else "soon" if soon else "ok"
                    urgency = max(
                        value
                        for value in (ratio_km, ratio_days)
                        if value is not None
                    )
                    progress = round(max(0.0, min(100.0, urgency * 100)), 1)
                    remaining_ratios = []
                    if remaining_km is not None and item.get("intervalKm"):
                        remaining_ratios.append(
                            ("km", remaining_km / item["intervalKm"])
                        )
                    if remaining_days is not None and item.get("intervalMonths"):
                        remaining_ratios.append(
                            (
                                "date",
                                remaining_days
                                / (int(item["intervalMonths"]) * 30.44),
                            )
                        )
                    if remaining_ratios:
                        due_by = min(
                            remaining_ratios, key=lambda pair: pair[1]
                        )[0]
            else:
                unrecorded_count += 1
                first_threshold = item.get("firstKm") or item.get("intervalKm")
                attention = bool(
                    first_threshold
                    and current is not None
                    and current >= first_threshold
                )
                if attention:
                    attention_count += 1
            item.update(
                last=last_payload,
                nextOdoKm=next_odo,
                nextDate=next_date,
                remainingKm=remaining_km,
                remainingDays=remaining_days,
                status=status,
                dueBy=due_by,
                progressPct=progress,
                attention=attention,
            )
            items.append(item)
            if item.get("enabled"):
                if status == "overdue":
                    due_count += 1
                elif status == "soon":
                    soon_count += 1
                if urgency is not None:
                    urgent.append((urgency, item))
        next_item = max(urgent, key=lambda pair: pair[0])[1] if urgent else None
        due_count = sum(
            1 for item in items if item.get("enabled") and item["status"] == "overdue"
        )
        soon_count = sum(
            1 for item in items if item.get("enabled") and item["status"] == "soon"
        )
        level = "low" if due_count else "warn" if soon_count else "ok"
        return dict(
            currentOdoKm=current,
            today=today.isoformat(),
            profile=plan["profile"],
            specs=plan.get("specs", []),
            records=records,
            items=items,
            next=next_item,
            dueCount=due_count,
            soonCount=soon_count,
            unrecordedCount=unrecorded_count,
            attentionCount=attention_count,
            hasRecords=bool(records),
            level=level,
        )

    def maintenance_legacy_payload(rows):
        current = next(
            (
                _number(row["data"].get("odoKm"))
                for row in rows
                if _number(row["data"].get("odoKm")) is not None
            ),
            None,
        )
        try:
            last = float(read_setting("service_last_odo_km"))
        except (TypeError, ValueError):
            last = None
        try:
            interval = float(read_setting("service_interval_km", 10000))
            if not 1000 <= interval <= 50000:
                interval = 10000
        except (TypeError, ValueError):
            interval = 10000
        if last is None:
            return dict(
                lastOdoKm=None,
                intervalKm=interval,
                currentOdoKm=current,
                nextOdoKm=None,
                remainingKm=None,
                due=False,
                soon=False,
                level=None,
            )
        next_odo = round(last + interval, 1)
        remaining = round(next_odo - current, 1) if current is not None else None
        level = maintenance_level(remaining)
        return dict(
            lastOdoKm=last,
            intervalKm=interval,
            currentOdoKm=current,
            nextOdoKm=next_odo,
            remainingKm=remaining,
            due=(remaining is not None and remaining <= 0),
            soon=(level == "warn"),
            level=level,
        )

    def maintenance_payload(rows, now=None):
        legacy = maintenance_legacy_payload(rows)
        plan = maintenance_plan_payload()
        records = get_maintenance_records()
        current = maintenance_records_payload(rows, records, plan, now)
        merged = dict(legacy)
        merged.update(current)
        if current["hasRecords"]:
            merged["level"] = current["level"]
            merged["due"] = current["dueCount"] > 0
            merged["soon"] = current["soonCount"] > 0
        else:
            merged["level"] = legacy.get("level")
        return merged

    def record_maintenance_alert(maintenance):
        remaining = maintenance.get("remainingKm")
        stage = maintenance_alert_stage(remaining)
        if stage == 0:
            return None
        if stage == 3:
            message = (
                "保养已到期，请尽快安排保养"
                if remaining == 0
                else f"保养已超期 {abs(remaining):.0f} km，请尽快安排保养"
            )
        elif stage == 2:
            message = f"距下次保养只剩 {remaining:.0f} km，请尽快安排保养"
        else:
            message = f"距下次保养还剩 {remaining:.0f} km"
        with maintenance_lock, engine.begin() as conn:
            previous = conn.scalar(
                select(settings.c.value).where(settings.c.key == "service_alert_stage")
            )
            try:
                previous = int(previous or 0)
            except (TypeError, ValueError):
                previous = 0
            if stage <= previous:
                return None
            alert_time = int(time.time())
            result = conn.execute(
                maintenance_alerts.insert().values(
                    time=alert_time, message=message
                )
            )
            alert_id = result.inserted_primary_key[0]
            conn.execute(
                delete(settings).where(settings.c.key == "service_alert_stage")
            )
            conn.execute(
                settings.insert().values(
                    key="service_alert_stage", value=str(stage)
                )
            )
        return dict(
            key=f"maintenance:{alert_id}",
            time=alert_time,
            kind="maintenance",
            title="保养提醒",
            message=message,
        )

    def record_maintenance_record_alert(maintenance):
        item = maintenance.get("next")
        if not item:
            return None
        stage = maintenance_item_alert_stage(item)
        cycle = maintenance_cycle_key(item)
        name = item.get("name") or "保养项目"
        due_by = item.get("dueBy")
        remaining_km = item.get("remainingKm")
        remaining_days = item.get("remainingDays")
        if due_by == "date" and remaining_days is not None:
            unit, value = "天", remaining_days
        elif remaining_km is not None:
            unit, value = "km", remaining_km
        elif remaining_days is not None:
            unit, value = "天", remaining_days
        else:
            return None
        if stage == 3 and value == 0:
            message = f"{name}已到期，请尽快安排保养"
        elif stage == 3:
            message = f"{name}已超期 {abs(value):.0f} {unit}，请尽快安排保养"
        elif stage == 2:
            message = f"距下次保养只剩 {abs(value):.0f} {unit}（{name}），请尽快安排"
        else:
            message = f"距下次保养还剩 {abs(value):.0f} {unit}（{name}）"
        with maintenance_lock, engine.begin() as conn:
            raw = conn.scalar(
                select(settings.c.value).where(
                    settings.c.key == "maintenance_record_alert_state"
                )
            )
            try:
                state = json.loads(raw) if raw else {}
            except (TypeError, ValueError):
                state = {}
            previous_stage = 0
            if isinstance(state, dict) and state.get("cycle") == cycle:
                try:
                    previous_stage = int(state.get("stage") or 0)
                except (TypeError, ValueError):
                    previous_stage = 0
            if stage <= previous_stage:
                return None
            alert_time = int(time.time())
            result = conn.execute(
                maintenance_alerts.insert().values(
                    time=alert_time, message=message
                )
            )
            alert_id = result.inserted_primary_key[0]
            conn.execute(
                delete(settings).where(
                    settings.c.key == "maintenance_record_alert_state"
                )
            )
            conn.execute(
                settings.insert().values(
                    key="maintenance_record_alert_state",
                    value=json.dumps(
                        {"cycle": cycle, "stage": stage},
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                )
            )
        return dict(
            key=f"maintenance:{alert_id}",
            time=alert_time,
            kind="maintenance",
            title="保养提醒",
            message=message,
        )

    def record_maintenance_event(rows):
        maintenance = maintenance_payload(rows)
        if maintenance.get("hasRecords"):
            return record_maintenance_record_alert(maintenance)
        return record_maintenance_alert(maintenance)

    def insert_maintenance_record(service_date, odo_km, items, custom_items, note):
        now = int(time.time())
        with engine.begin() as conn:
            result = conn.execute(
                maintenance_records.insert().values(
                    service_date=service_date,
                    odo_km=round(float(odo_km), 1),
                    items=list(items),
                    custom_items=list(custom_items),
                    note=str(note or "")[:500],
                    created_at=now,
                    updated_at=now,
                )
            )
            return result.inserted_primary_key[0]

    def migrate_legacy_maintenance():
        last_raw = read_setting("service_last_odo_km")
        if last_raw is None:
            return
        with engine.connect() as conn:
            count = conn.scalar(
                select(func.count()).select_from(maintenance_records)
            ) or 0
        if count > 0:
            return
        try:
            last = float(last_raw)
        except (TypeError, ValueError):
            last = None
        try:
            legacy_stage = int(read_setting("service_alert_stage") or 0)
        except (TypeError, ValueError):
            legacy_stage = 0
        if last is not None:
            try:
                interval = float(read_setting("service_interval_km", 10000))
                if not 1000 <= interval <= 50000:
                    interval = 10000
            except (TypeError, ValueError):
                interval = 10000
            plan = dict(
                version=1,
                profile=MAINTENANCE_PROFILE["id"],
                overrides={},
            )
            if interval != 10000:
                plan["overrides"]["oil_filter"] = {"intervalKm": interval}
            write_setting(
                "maintenance_plan",
                json.dumps(plan, ensure_ascii=False, separators=(",", ":")),
            )
            insert_maintenance_record(
                None,
                last,
                ["oil_filter"],
                [],
                "由旧版保养设置迁移",
            )
        for key in (
            "service_last_odo_km",
            "service_interval_km",
            "service_alert_stage",
        ):
            delete_setting(key)
        maintenance = maintenance_payload(recent_rows())
        if maintenance.get("next"):
            write_setting(
                "maintenance_record_alert_state",
                json.dumps(
                    {
                        "cycle": maintenance_cycle_key(maintenance["next"]),
                        "stage": legacy_stage,
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            )

    def seed_demo_maintenance():
        with engine.connect() as conn:
            count = conn.scalar(
                select(func.count()).select_from(maintenance_records)
            ) or 0
        if count:
            return
        today = maintenance_today()
        samples = (
            (760, 48000, ["oil_filter", "air_filter"], "演示数据：常规保养"),
            (740, 50000, ["brake_fluid"], "演示数据：制动液"),
            (190, 54000, ["oil_filter", "spark_plugs"], "演示数据：机油、火花塞"),
            (25, 57500, ["oil_filter", "cabin_filter"], "演示数据：近期保养"),
        )
        for days, odo, items, note in samples:
            insert_maintenance_record(
                (today - timedelta(days=days)).isoformat(),
                odo,
                items,
                [],
                note,
            )

    def maintenance_push_events():
        with engine.connect() as conn:
            rows = (
                conn.execute(
                    select(maintenance_alerts).order_by(maintenance_alerts.c.time)
                )
                .mappings()
                .all()
            )
        return [
            dict(
                key=f"maintenance:{row['id']}",
                time=row["time"],
                kind="maintenance",
                title="保养提醒",
                message=row["message"],
            )
            for row in rows
        ]

    def queue_new_push_events(events):
        unique = {}
        for event in events:
            unique.setdefault(event["key"], event)
        if not unique:
            return []
        now = int(time.time())
        queued = []
        with push_lock, engine.begin() as conn:
            existing = set(conn.execute(select(push_events.c.key)).scalars().all())
            for event in unique.values():
                if event["key"] in existing:
                    continue
                conn.execute(
                    push_events.insert().values(
                        key=event["key"],
                        time=int(event["time"]),
                        kind=str(event.get("kind", "alert"))[:20],
                        message=str(event["message"])[:300],
                        created=now,
                    )
                )
                queued.append(event)
            conn.execute(
                delete(push_events).where(push_events.c.created < now - 90 * DAY)
            )
        return queued

    def dispatch_push_events(events):
        """Best-effort fan-out; runs after the ingest response when possible."""
        result = dict(sent=0, failed=0, removed=0)
        if vapid is None or not events:
            return result
        with engine.connect() as conn:
            subscriptions = conn.execute(select(push_subscriptions)).mappings().all()
        now = int(time.time())
        for subscription in subscriptions:
            info = {
                "endpoint": subscription["endpoint"],
                "keys": {
                    "p256dh": subscription["p256dh"],
                    "auth": subscription["auth"],
                },
            }
            for event in events:
                try:
                    send_web_push(vapid, vapid_subject, info, event)
                except Exception as exc:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    if status in (404, 410):
                        with engine.begin() as conn:
                            conn.execute(
                                delete(push_subscriptions).where(
                                    push_subscriptions.c.endpoint
                                    == subscription["endpoint"]
                                )
                            )
                        result["removed"] += 1
                        break
                    result["failed"] += 1
                    with engine.begin() as conn:
                        conn.execute(
                            update(push_subscriptions)
                            .where(
                                push_subscriptions.c.endpoint
                                == subscription["endpoint"]
                            )
                            .values(
                                last_failure=now,
                                failures=push_subscriptions.c.failures + 1,
                            )
                        )
                else:
                    result["sent"] += 1
                    with engine.begin() as conn:
                        conn.execute(
                            update(push_subscriptions)
                            .where(
                                push_subscriptions.c.endpoint
                                == subscription["endpoint"]
                            )
                            .values(last_success=now, failures=0)
                        )
        return result

    def backfill_push_events():
        """Mark existing reminders as handled so upgrades never replay history."""
        queue_new_push_events(
            snapshot_alert_events(recent_rows()) + maintenance_push_events()
        )

    def process_snapshot_change(rows, background_tasks):
        refresh_analytics(rows)
        events = snapshot_alert_events(rows)
        maintenance_event = record_maintenance_event(rows)
        if maintenance_event is not None:
            events.append(maintenance_event)
        queued = queue_new_push_events(events)
        if queued and vapid is not None and background_tasks is not None:
            background_tasks.add_task(dispatch_push_events, queued)
        return queued


    def parking_history_payload(rows, limit=20):
        stored_payloads = []
        with engine.connect() as conn:
            stored_payloads = (
                conn.execute(
                    select(trip_records.c.payload)
                    .where(trip_records.c.deleted_at.is_(None))
                    .order_by(trip_records.c.end.desc())
                    .limit(200)
                )
                .scalars()
                .all()
            )
            deleted_places = set(
                conn.execute(select(parking_place_deletions.c.place)).scalars().all()
            )
        result, seen = [], set()
        sources = []
        # Include every parked snapshot, not only the latest one. Short P stops
        # are now merged into one trip, but they are still useful as "recent
        # parking places" (the place key dedupes repeat parked snapshots).
        for row in rows:
            if row["data"].get("parked") is True and row["data"].get("position"):
                sources.append((row["captured"], row["data"].get("position")))
        for payload in stored_payloads:
            end_position = payload.get("position")
            if end_position:
                sources.append((payload.get("end"), end_position))
        sources.sort(key=lambda pair: pair[0] or 0, reverse=True)
        for when, position in sources:
            try:
                lat = float(position["lat"])
                lon = float(position["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            key = parking_place_key(lat, lon)
            if key in seen or key in deleted_places:
                continue
            seen.add(key)
            result.append(dict(time=when, lat=lat, lon=lon))
            if len(result) >= limit:
                break
        return result


    def dashboard_payload():
        now = int(time.time())
        with engine.connect() as conn:
            rows = (
                conn.execute(
                    select(snapshots)
                    .where(snapshots.c.captured >= now - DAY * 30)
                    .order_by(snapshots.c.captured.desc())
                    .limit(8640)
                )
                .mappings()
                .all()
            )
            failure = (
                conn.execute(
                    select(failures)
                    .where(failures.c.attempted >= now - DAY * 30)
                    .order_by(failures.c.attempted.desc())
                    .limit(1)
                )
                .mappings()
                .first()
            )
            last_snapshot = conn.scalar(
                select(func.max(snapshots.c.received)).where(
                    snapshots.c.captured >= now - DAY * 30
                )
            )
            last_contact = (
                max(last_snapshot or 0, failure["received"] if failure else 0) or None
            )
            relay = dict(
                lastContact=last_contact,
                lastSnapshot=last_snapshot,
                failure=failure
                if failure and (not rows or failure["attempted"] > rows[0]["captured"])
                else None,
            )
            controls = None
            if demo:
                actions, reason = demo_actions(rows[0] if rows else None, now)
                history = (
                    conn.execute(
                        select(receipts.c.at, receipts.c.action).order_by(
                            receipts.c.sequence.desc()
                        )
                    )
                    .mappings()
                    .all()
                )
                controls = dict(actions=actions, reason=reason, history=history)
        all_trips = trips(rows, tank_capacity(), True, trip_merge_minutes() * 60)
        trip_enabled = trip_recording_enabled()
        trip_since = trip_recording_since() if trip_enabled else None
        if trip_enabled:
            save_recordable_trips(all_trips, rows)
        with engine.connect() as conn:
            active_trip_starts = set(
                conn.execute(
                    select(trip_records.c.start).where(
                        trip_records.c.deleted_at.is_(None)
                    )
                )
                .scalars()
                .all()
            )
        visible_trips = [
            trip for trip in all_trips if trip["start"] in active_trip_starts
        ]
        save_fuel_events(rows)
        maintenance = maintenance_payload(rows)
        alerts = []
        for event in snapshot_alert_events(rows):
            if event["kind"] == "open":
                alerts.append(dict(time=event["time"], fields=event["fields"]))
            else:
                alerts.append(
                    dict(time=event["time"], fields=[], message=event["message"])
                )
        with engine.connect() as conn:
            stored_alerts = (
                conn.execute(
                    select(maintenance_alerts.c.time, maintenance_alerts.c.message)
                )
                .mappings()
                .all()
            )
        alerts.extend(
            dict(time=row["time"], fields=[], message=row["message"])
            for row in stored_alerts
        )
        alerts.sort(key=lambda alert: alert["time"], reverse=True)
        try:
            alerts_seen = int(float(read_setting("alerts_seen_at", 0) or 0))
        except (TypeError, ValueError):
            alerts_seen = 0
        daily = daily_summary()
        latest_parked = next(
            (row for row in rows if row["data"].get("parked") is True), None
        )
        parking_located = next(
            (
                row
                for row in rows
                if row["data"].get("parked") is True and row["data"].get("position")
            ),
            None,
        )
        parking_missing = None
        if (
            latest_parked is not None
            and latest_parked is not parking_located
            and latest_parked["data"].get("position") is None
        ):
            parking_missing = dict(
                captured=latest_parked["captured"],
                lastLocated=parking_located["captured"] if parking_located else None,
            )
        return dict(
            demo=demo,
            controls=controls,
            relay=relay,
            now=now,
            freshness=(
                "empty"
                if not rows
                else "recent"
                if now - rows[0]["captured"] <= 90
                else "stale"
            ),
            history=rows[:60],
            trips=[
                {k: v for k, v in trip.items() if k != "track"}
                for trip in visible_trips[:50]
            ],
            tripRecording=dict(enabled=trip_enabled, since=trip_since),
            tripMergeMinutes=trip_merge_minutes(),
            analytics=dict(
                days=daily,
                week=week_summary(daily, now),
                tire=tire_summary(daily),
            ),
            maintenance=maintenance,
            parkingHistory=parking_history_payload(rows),
            alerts=alerts[:50],
            alertsSeenAt=alerts_seen,
            parking=parking_located,
            parkingMissing=parking_missing,
            fuel=fuel_payload(rows),
            amap=(
                {"key": amap_key, "securityCode": amap_security_code}
                if amap_key
                else None
            ),
        )

    @app.get("/api/history", dependencies=[Depends(viewer)])
    def history_page(
        page: int = Query(1, ge=1),
        page_size: int = Query(10, ge=1, le=100, alias="pageSize"),
        from_date: date | None = Query(None, alias="from"),
        to_date: date | None = Query(None, alias="to"),
    ):
        now = int(time.time())
        start, end = local_date_bounds(from_date, to_date)
        conditions = [snapshots.c.captured >= now - 30 * DAY]
        if start is not None:
            conditions.append(snapshots.c.captured >= start)
        if end is not None:
            conditions.append(snapshots.c.captured < end)
        with engine.connect() as conn:
            total = (
                conn.scalar(
                    select(func.count()).select_from(snapshots).where(*conditions)
                )
                or 0
            )
            current, total_pages = page_window(total, page, page_size)
            rows = (
                conn.execute(
                    select(snapshots)
                    .where(*conditions)
                    .order_by(snapshots.c.captured.desc())
                    .offset((current - 1) * page_size)
                    .limit(page_size)
                )
                .mappings()
                .all()
            )
        return dict(
            items=[dict(row) for row in rows],
            page=current,
            pageSize=page_size,
            total=total,
            totalPages=total_pages,
        )

    @app.get("/api/trips", dependencies=[Depends(viewer)])
    def trips_page(
        page: int = Query(1, ge=1),
        page_size: int = Query(10, ge=1, le=100, alias="pageSize"),
        from_date: date | None = Query(None, alias="from"),
        to_date: date | None = Query(None, alias="to"),
    ):
        start, end = local_date_bounds(from_date, to_date)
        conditions = [trip_records.c.deleted_at.is_(None)]
        if start is not None:
            conditions.append(trip_records.c.start >= start)
        if end is not None:
            conditions.append(trip_records.c.start < end)
        with engine.connect() as conn:
            total = (
                conn.scalar(
                    select(func.count()).select_from(trip_records).where(*conditions)
                )
                or 0
            )
            current, total_pages = page_window(total, page, page_size)
            payloads = (
                conn.execute(
                    select(trip_records.c.payload)
                    .where(*conditions)
                    .order_by(trip_records.c.start.desc())
                    .offset((current - 1) * page_size)
                    .limit(page_size)
                )
                .scalars()
                .all()
            )
        items = [
            {key: value for key, value in payload.items() if key != "track"}
            for payload in payloads
        ]
        return dict(
            items=items,
            page=current,
            pageSize=page_size,
            total=total,
            totalPages=total_pages,
        )

    @app.get("/api/fuel-events", dependencies=[Depends(viewer)])
    def fuel_events_page(
        page: int = Query(1, ge=1),
        page_size: int = Query(10, ge=1, le=100, alias="pageSize"),
        from_date: date | None = Query(None, alias="from"),
        to_date: date | None = Query(None, alias="to"),
    ):
        start, end = local_date_bounds(from_date, to_date)
        with engine.connect() as conn:
            raw = (
                conn.execute(select(fuel_events).order_by(fuel_events.c.at))
                .mappings()
                .all()
            )
        tank = tank_capacity()
        events = []
        previous = None
        for row in raw:
            event = dict(row)
            event["liters_est"] = round(
                (event["after_pct"] - event["before_pct"]) / 100 * tank, 1
            )
            distance = None
            avg = None
            if (
                previous is not None
                and event.get("odo_km") is not None
                and previous.get("odo_km") is not None
            ):
                distance = round(event["odo_km"] - previous["odo_km"], 1)
                if distance > 0:
                    avg = round(event["liters_est"] / distance * 100, 1)
            events.append(dict(event, distanceKm=distance, avgL100=avg))
            previous = event
        if start is not None:
            events = [event for event in events if event["at"] >= start]
        if end is not None:
            events = [event for event in events if event["at"] < end]
        ordered = list(reversed(events))
        total = len(ordered)
        current, total_pages = page_window(total, page, page_size)
        offset = (current - 1) * page_size
        return dict(
            items=ordered[offset : offset + page_size],
            page=current,
            pageSize=page_size,
            total=total,
            totalPages=total_pages,
        )

    @app.get("/api/dashboard", dependencies=[Depends(viewer)])
    def dashboard():
        return dashboard_payload()

    @app.get("/api/trip/{start}", dependencies=[Depends(viewer)])
    def trip_detail(start: int):
        now = int(time.time())
        with engine.connect() as conn:
            stored = (
                conn.execute(
                    select(
                        trip_records.c.payload,
                        trip_records.c.deleted_at,
                    ).where(trip_records.c.start == start)
                )
                .mappings()
                .first()
            )
            if stored is not None:
                if stored["deleted_at"] is not None:
                    raise HTTPException(404, "行程不存在或已删除")
                return stored["payload"]
            rows = (
                conn.execute(
                    select(snapshots)
                    .where(snapshots.c.captured >= now - DAY * 30)
                    .order_by(snapshots.c.captured.desc())
                    .limit(8640)
                )
                .mappings()
                .all()
            )
        if not trip_recording_enabled():
            raise HTTPException(404, "行程记录未开启")
        since = trip_recording_since()
        received_by_capture = {row["captured"]: row["received"] for row in rows}
        for trip in trips(rows, tank_capacity(), True, trip_merge_minutes() * 60):
            if trip["start"] == start and (
                not since or received_by_capture.get(trip["end"], 0) >= since
            ):
                return trip
        raise HTTPException(404, "行程不存在或已超出保留范围")

    @app.delete("/api/trip/{start}", dependencies=[Depends(viewer)])
    def delete_trip(start: int):
        now = int(time.time())
        with engine.begin() as conn:
            row = conn.execute(
                select(trip_records.c.deleted_at).where(
                    trip_records.c.start == start
                )
            ).first()
            if row is None:
                raise HTTPException(404, "行程不存在")
            if row[0] is None:
                conn.execute(
                    update(trip_records)
                    .where(trip_records.c.start == start)
                    .values(deleted_at=now)
                )
        notify_live()
        return {"ok": True, "start": start}

    @app.delete("/api/parking-place", dependencies=[Depends(viewer)])
    def delete_parking_place(place: ParkingPlaceDelete):
        key = parking_place_key(place.lat, place.lon)
        with engine.begin() as conn:
            exists = conn.execute(
                select(parking_place_deletions.c.place).where(
                    parking_place_deletions.c.place == key
                )
            ).first()
            if exists is None:
                conn.execute(
                    parking_place_deletions.insert().values(
                        place=key, deleted_at=int(time.time())
                    )
                )
        notify_live()
        return {"ok": True, "place": key}

    def live_json(payload):
        return json.dumps(
            jsonable_encoder(payload), ensure_ascii=False, separators=(",", ":")
        )

    async def broadcast_live():
        if not live_clients:
            return
        try:
            payload = await asyncio.to_thread(dashboard_payload)
            text = live_json(payload)
        except Exception:
            return
        for ws, token in list(live_clients.items()):
            if not demo and sessions.get(token, 0) <= time.time():
                live_clients.pop(ws, None)
                try:
                    await ws.close(code=4401)
                except Exception:
                    pass
                continue
            try:
                await ws.send_text(text)
            except Exception:
                live_clients.pop(ws, None)

    def notify_live():
        loop = live_loop
        if loop is None or not live_clients:
            return

        def schedule():
            if not live_clients:
                return
            task = asyncio.create_task(broadcast_live())
            live_tasks.add(task)
            task.add_done_callback(live_tasks.discard)

        try:
            loop.call_soon_threadsafe(schedule)
        except RuntimeError:
            pass

    @app.websocket("/api/live")
    async def live(websocket: WebSocket):
        origin = websocket.headers.get("origin")
        if origin and urlparse(origin).netloc != websocket.headers.get("host", ""):
            await websocket.close(code=1008)
            return
        token = websocket.cookies.get("viewer")
        if not demo and sessions.get(token, 0) <= time.time():
            await websocket.close(code=4401)
            return
        await websocket.accept()
        live_clients[websocket] = token
        try:
            await websocket.send_text(
                live_json(await asyncio.to_thread(dashboard_payload))
            )
            while True:
                try:
                    message = await asyncio.wait_for(websocket.receive_text(), 25)
                except asyncio.TimeoutError:
                    if not demo and sessions.get(token, 0) <= time.time():
                        await websocket.close(code=4401)
                        break
                    continue
                try:
                    incoming = json.loads(message)
                except Exception:
                    continue
                if isinstance(incoming, dict) and incoming.get("type") == "ping":
                    await websocket.send_text('{"type":"pong"}')
        except WebSocketDisconnect:
            pass
        finally:
            live_clients.pop(websocket, None)

    dist = ROOT / "frontend/dist"
    if dist.exists():
        app.mount("/", CloudStaticFiles(directory=dist, html=True))
    return app


def app():
    demo = os.getenv("DEMO") == "1"
    if demo and os.getenv("DATABASE_URL"):
        raise RuntimeError("Demo uses a dedicated local database")
    return create_app(
        demo,
        os.getenv("DATABASE_URL")
        or "sqlite:///" + str(ROOT / ("demo.db" if demo else "vehicle.db")),
        os.getenv("OWNER_KEY", ""),
        os.getenv("DEVICE_KEY", ""),
        os.getenv("AMAP_JS_KEY", ""),
        os.getenv("AMAP_JS_SECURITY_CODE", ""),
        os.getenv("PUBLIC_ORIGIN", ""),
        os.getenv("VAPID_PRIVATE_KEY", ""),
        os.getenv("VAPID_SUBJECT", ""),
    )
