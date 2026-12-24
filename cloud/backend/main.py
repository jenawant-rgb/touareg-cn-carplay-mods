"""Single-vehicle read-only cloud, with isolated loopback demonstration mode."""

import asyncio
import hashlib
import json
import os
import secrets
import time
from threading import Lock
from typing import Literal
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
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
    select,
    func,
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
    Column("battery_sum", Float, nullable=False),
    Column("battery_count", Integer, nullable=False),
    Column("battery_min", Float),
    Column("battery_max", Float),
    Column("samples", Integer, nullable=False),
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


def local_day(captured):
    return time.strftime("%Y-%m-%d", time.gmtime(int(captured) + LOCAL_TZ_OFFSET))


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


class Maintenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lastOdoKm: float = Field(ge=0, le=9_999_999)
    intervalKm: float = Field(ge=1000, le=50000)


class Snapshot(BaseModel):
    # Match the Java snapshot, discarding unrelated cabin/driver information.
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False, strict=True)
    dashValid: StrictBool
    airOpeningsKnown: StrictBool
    trunkKnown: StrictBool
    doorsOpen: StrictBool | None = None
    windowsOpen: StrictBool | None = None
    roofOpen: StrictBool | None = None
    trunkOpen: StrictBool | None = None
    lockKnown: StrictBool = False
    locked: StrictBool | None = None
    parked: StrictBool | None = None
    fuelPct: float | None = None
    rangeKm: float | None = None
    odoKm: float | None = None
    speedKmh: float | None = None
    cabinTempC: float | None = None
    outsideTempC: float | None = None
    oilTempC: float | None = None
    tires: dict[str, float | None] = Field(default_factory=dict)
    batteryVoltageV: float | None = None
    ignition: StrictBool | None = None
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
            "batteryVoltageV": (5, 30),
        }.items():
            data[k] = valid(getattr(self, k), *bounds)
        if data["speedKmh"] is None or (data["parked"] and data["speedKmh"] > 0):
            data["parked"] = None
        data["ignition"] = self.ignition if self.dashValid else None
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
    if fuel_used_pct is not None and 0 < fuel_used_pct <= 30:
        fuel_used_l = round(fuel_used_pct / 100 * tank_capacity, 1)
        if km >= 5:
            candidate = round(fuel_used_l / km * 100, 1)
            if 1 <= candidate <= 50:
                l100 = candidate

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
    return dict(
        durationSec=seconds,
        avgSpeedKmh=(round(km / (seconds / 3600), 1) if seconds > 0 and km > 0 else None),
        maxSpeedKmh=(round(max(speeds), 1) if speeds else None),
        fuelStartPct=fuel_start,
        fuelEndPct=fuel_end,
        fuelUsedPct=fuel_used_pct,
        fuelUsedL=fuel_used_l,
        avgL100=l100,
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


def trips(rows, tank_capacity=TANK_CAPACITY_L, with_track=False):
    """Estimate trips only from contiguous movement with an observed parking event."""
    ordered = list(reversed(rows))
    result, start_index, prev_t = [], None, None
    last_position = None
    for index, row in enumerate(ordered):
        t, data = row["captured"], row["data"]
        if prev_t is not None and t - prev_t > 300:
            start_index = None
        prev_t = t
        if (data["speedKmh"] or 0) > 0 and start_index is None:
            start_index = index
        if data["parked"] is True and start_index is not None:
            a, b = ordered[start_index]["data"]["odoKm"], data["odoKm"]
            if t > ordered[start_index]["captured"] and a is not None and b is not None and b > a:
                segment = ordered[start_index : index + 1]
                item = dict(
                    start=ordered[start_index]["captured"],
                    end=t,
                    km=round(b - a, 1),
                    position=data.get("position"),
                    startPosition=(dict(last_position) if last_position else None),
                )
                item.update(trip_metrics(segment, tank_capacity))
                if with_track:
                    item["track"] = trip_track(segment, item.get("startPosition"))
                result.append(item)
            start_index = None
        if data.get("position"):
            last_position = data["position"]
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
    return found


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


def create_app(demo=False, url=None, owner="", device="", amap_key="", amap_security_code="", public_origin=""):
    if not demo and (not owner or len(device) < 32 or owner == device):
        raise RuntimeError(
            "Configure a non-empty OWNER_KEY and a distinct 32+ character DEVICE_KEY"
        )
    engine = create_engine(url or "sqlite://", pool_pre_ping=True)
    sessions = {}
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
        if demo:
            demo_db.create_all(engine)
        with engine.begin() as conn:
            if demo and not conn.scalar(select(snapshots.c.captured).limit(1)):
                seed(conn, int(time.time()))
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

    @app.post("/api/tank-capacity", dependencies=[Depends(viewer)])
    def set_tank_capacity(payload: TankCapacity):
        write_setting("tank_capacity_l", payload.capacityL)
        notify_live()
        return {"ok": True, "capacityL": payload.capacityL}

    @app.post("/api/maintenance", dependencies=[Depends(viewer)])
    def set_maintenance(payload: Maintenance):
        write_setting("service_last_odo_km", payload.lastOdoKm)
        write_setting("service_interval_km", payload.intervalKm)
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
    def ingest(upload: Upload):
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
        refresh_analytics()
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
    def probe_snapshot(upload: ProbeSnapshot):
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
        refresh_analytics()
        notify_live()
        return {"ok": True, "now": now}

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
        if not found:
            return
        try:
            with engine.begin() as conn:
                existing = set(
                    conn.execute(select(fuel_events.c.at)).scalars().all()
                )
                for event in found:
                    if event["at"] not in existing:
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
        voltage = _number(data.get("batteryVoltageV"))
        if voltage is not None:
            stats["battery_sum"] = float(stats.get("battery_sum") or 0.0) + voltage
            stats["battery_count"] = int(stats.get("battery_count") or 0) + 1
            stats["battery_min"] = (
                voltage
                if stats.get("battery_min") is None
                else min(float(stats["battery_min"]), voltage)
            )
            stats["battery_max"] = (
                voltage
                if stats.get("battery_max") is None
                else max(float(stats["battery_max"]), voltage)
            )
        stats.update(
            tire_sum=sums,
            tire_count=counts,
            tire_min=lows,
            samples=int(stats.get("samples") or 0) + 1,
            updated_at=int(captured),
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
                existing = set(
                    conn.execute(select(trip_records.c.start)).scalars().all()
                )
                for trip in items:
                    if trip["start"] in existing:
                        continue
                    conn.execute(
                        trip_records.insert().values(
                            start=trip["start"],
                            end=trip["end"],
                            km=trip["km"],
                            payload=trip,
                            recorded=now,
                        )
                    )
        except IntegrityError:
            pass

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
                ).where(trip_records.c.start >= now - days * DAY)
            ).all()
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
                battery=dict(
                    avgV=(
                        round(row["battery_sum"] / row["battery_count"], 2)
                        if row["battery_count"]
                        else None
                    ),
                    minV=row["battery_min"],
                    maxV=row["battery_max"],
                    count=row["battery_count"] or 0,
                ),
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
                    battery=dict(avgV=None, minV=None, maxV=None, count=0),
                ),
            )
            item["km"] = round(item["km"] + km, 1)
            item["driveSec"] += max(0, int(end - start))
            item["tripCount"] += 1
        return [out[k] for k in sorted(out)]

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
        save_trip_records(trips(rows, tank_capacity(), True))


    def maintenance_payload(rows):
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
            )
        next_odo = round(last + interval, 1)
        remaining = round(next_odo - current, 1) if current is not None else None
        return dict(
            lastOdoKm=last,
            intervalKm=interval,
            currentOdoKm=current,
            nextOdoKm=next_odo,
            remainingKm=remaining,
            due=(remaining is not None and remaining <= 0),
            soon=(remaining is not None and 0 < remaining <= 1000),
        )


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
        all_trips = trips(rows, tank_capacity(), True)
        save_trip_records(all_trips)
        save_fuel_events(rows)
        alerts = []
        previous = set()
        for row in reversed(rows):
            data = row["data"]
            opened = (
                {k for k in OPENINGS if data[k] is True} if data["parked"] else set()
            )
            if opened - previous:
                alerts.append(dict(time=row["captured"], fields=sorted(opened)))
            previous = opened
        try:
            alerts_seen = int(float(read_setting("alerts_seen_at", 0) or 0))
        except (TypeError, ValueError):
            alerts_seen = 0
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
                for trip in all_trips[:50]
            ],
            analytics=dict(days=daily_summary()),
            maintenance=maintenance_payload(rows),
            alerts=alerts[::-1][:50],
            alertsSeenAt=alerts_seen,
            parking=next(
                (
                    r
                    for r in rows
                    if r["data"].get("parked") is True and r["data"].get("position")
                ),
                None,
            ),
            fuel=fuel_payload(rows),
            amap=(
                {"key": amap_key, "securityCode": amap_security_code}
                if amap_key
                else None
            ),
        )

    @app.get("/api/dashboard", dependencies=[Depends(viewer)])
    def dashboard():
        return dashboard_payload()

    @app.get("/api/trip/{start}", dependencies=[Depends(viewer)])
    def trip_detail(start: int):
        now = int(time.time())
        with engine.connect() as conn:
            stored = conn.scalar(
                select(trip_records.c.payload).where(trip_records.c.start == start)
            )
            if stored is not None:
                return stored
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
        for trip in trips(rows, tank_capacity(), True):
            if trip["start"] == start:
                return trip
        raise HTTPException(404, "行程不存在或已超出保留范围")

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
    )
