"""Single-vehicle read-only cloud, with isolated loopback demonstration mode."""

import os
import secrets
import time
from threading import Lock
from typing import Literal
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import (
    JSON,
    String,
    Integer,
    BigInteger,
    Boolean,
    Column,
    MetaData,
    Table,
    create_engine,
    delete,
    select,
    func,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .observation import ParkingInterval, analyze

ROOT = Path(__file__).resolve().parents[1]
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


class CollectionFailure(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    attempted: int
    reason: Literal["connection", "access", "response", "invalid"]


DAY = 86400
OPENINGS = ("doorsOpen", "windowsOpen", "roofOpen", "trunkOpen")


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    label: str = Field(default="", max_length=80)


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
        if data["speedKmh"] is None or (data["parked"] and data["speedKmh"] > 0):
            data["parked"] = None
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


def trips(rows):
    """Estimate trips only from contiguous movement with an observed parking event."""
    result, start, prev = [], None, None
    for row in reversed(rows):
        t, data = row["captured"], row["data"]
        if prev is not None and t - prev > 300:
            start = None
        prev = t
        if (data["speedKmh"] or 0) > 0 and not start:
            start = row
        if data["parked"] is True and start:
            a, b = start["data"]["odoKm"], data["odoKm"]
            if t > start["captured"] and a is not None and b is not None and b > a:
                result.append(
                    dict(
                        start=start["captured"],
                        end=t,
                        km=round(b - a, 1),
                        position=data.get("position"),
                    )
                )
            start = None
    return result[::-1]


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


def create_app(demo=False, url=None, owner="", device=""):
    if not demo and (not owner or len(device) < 32 or owner == device):
        raise RuntimeError(
            "Configure a non-empty OWNER_KEY and a distinct 32+ character DEVICE_KEY"
        )
    engine = create_engine(url or "sqlite://", pool_pre_ping=True)
    sessions = {}
    demo_db = MetaData()

    @asynccontextmanager
    async def lifespan(app):
        DB.create_all(engine)
        if demo:
            demo_db.create_all(engine)
        with engine.begin() as conn:
            if demo and not conn.scalar(select(snapshots.c.captured).limit(1)):
                seed(conn, int(time.time()))
        yield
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
        if demo or not secrets.compare_digest(owner.encode(), data.key.encode()):
            raise HTTPException(401)
        for token, expiry in list(sessions.items()):
            if expiry <= time.time():
                sessions.pop(token, None)
        token = secrets.token_urlsafe(32)
        sessions[token] = time.time() + DAY
        response.set_cookie(
            "viewer", token, secure=True, httponly=True, samesite="strict", max_age=DAY
        )
        return {"ok": True}

    @app.delete("/api/session")
    def logout(req: Request, response: Response):
        sessions.pop(req.cookies.get("viewer"), None)
        response.delete_cookie("viewer", secure=True, httponly=True, samesite="strict")
        return {"ok": True}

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
        return {"ok": True}

    @app.post("/api/snapshots", dependencies=[Depends(writer)])
    def ingest(upload: Upload):
        now = int(time.time())
        if not now - DAY <= upload.captured <= now + 5:
            raise HTTPException(422, "Invalid capture time")
        data = upload.snapshot.clean()
        data["position"] = (
            upload.position.model_dump() if upload.position and data["parked"] else None
        )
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
                conn.execute(
                    delete(snapshots).where(snapshots.c.captured < now - 30 * DAY)
                )
        except IntegrityError:
            raise HTTPException(409, "Duplicate capture time")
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
                conn.execute(
                    delete(snapshots).where(snapshots.c.captured < now - 30 * DAY)
                )
        except IntegrityError:
            raise HTTPException(409, "Duplicate capture time")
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

    @app.get("/api/dashboard", dependencies=[Depends(viewer)])
    def dashboard():
        now = int(time.time())
        with engine.connect() as conn:
            rows = (
                conn.execute(
                    select(snapshots)
                    .where(snapshots.c.captured >= now - DAY * 30)
                    .order_by(snapshots.c.captured.desc())
                    .limit(4320)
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
            trips=trips(rows)[:50],
            alerts=alerts[::-1][:50],
            parking=next((r for r in rows if r["data"].get("position")), None),
        )

    dist = ROOT / "frontend/dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True))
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
    )
