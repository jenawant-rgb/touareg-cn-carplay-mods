import AMapLoader from "@amap/amap-jsapi-loader";
import React, { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  CarFront,
  Route,
  Bell,
  Settings2,
  ChartColumn,
  MapPin,
  Fuel,
  Wrench,
  KeyRound,
  Smartphone,
  CalendarDays,
  CalendarRange,
  Activity,
  Gauge,
  Droplet,
  ChartLine,
  ClipboardList,
  ChevronRight,
  History,
  LockKeyhole,
  DoorOpen,
  PanelTop,
  Square,
  Package,
  Disc3,
  Thermometer,
  CloudOff,
  Clock3,
  ArrowUpRight,
  X,
  TriangleAlert,
  Radio,
  LogOut,
  CircleAlert,
  LoaderCircle,
  ScanFace,
  Trash2,
} from "lucide-react";
import "./style.css";

const tabs = [
  [CarFront, "车况"],
  [Route, "行程"],
  [ChartColumn, "用车"],
  [Settings2, "设置"],
];
const sensors = {
  doorsOpen: ["车门", DoorOpen],
  windowsOpen: ["车窗", Square],
  roofOpen: ["天窗", PanelTop],
  trunkOpen: ["后备箱", Package],
  locked: ["门锁", LockKeyhole],
};
const fmt = (v, unit = "") =>
  v == null ? "—" : v.toLocaleString("zh-CN") + unit;
const EMPTY = {
  doorsOpen: null,
  windowsOpen: null,
  roofOpen: null,
  trunkOpen: null,
  locked: null,
  parked: null,
  speedKmh: null,
  rangeKm: null,
  fuelPct: null,
  odoKm: null,
  cabinTempC: null,
  outsideTempC: null,
  oilTempC: null,
  tires: {},
};
const date = (t) =>
  new Date(t * 1000).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
const shortDate = (t) =>
  new Date(t * 1000).toLocaleDateString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
  });
const age = (s) =>
  s < 60
    ? "刚刚"
    : s < 3600
      ? Math.floor(s / 60) + " 分钟前"
      : s < 86400
        ? Math.floor(s / 3600) + " 小时前"
        : Math.floor(s / 86400) + " 天前";
async function api(path, method = "GET", body) {
  const response = await fetch("/api/" + path, {
    method,
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
    signal: AbortSignal.timeout(9000),
  });
  if (!response.ok) throw Error(String(response.status));
  return response.json();
}
let modalScrollLocks = 0;
let savedModalScroll = null;
function lockModalScroll() {
  if (modalScrollLocks++ > 0) return;
  const body = document.body;
  savedModalScroll = {
    x: window.scrollX,
    y: window.scrollY,
    overflow: body.style.overflow,
    position: body.style.position,
    top: body.style.top,
    left: body.style.left,
    right: body.style.right,
  };
  document.documentElement.classList.add("modal-open");
  body.classList.add("modal-open");
  body.style.overflow = "hidden";
  body.style.position = "fixed";
  body.style.top = `-${savedModalScroll.y}px`;
  body.style.left = "0";
  body.style.right = "0";
}
function unlockModalScroll() {
  if (modalScrollLocks === 0 || --modalScrollLocks > 0) return;
  const body = document.body;
  const saved = savedModalScroll;
  savedModalScroll = null;
  document.documentElement.classList.remove("modal-open");
  body.classList.remove("modal-open");
  body.style.overflow = saved.overflow;
  body.style.position = saved.position;
  body.style.top = saved.top;
  body.style.left = saved.left;
  body.style.right = saved.right;
  window.scrollTo(saved.x, saved.y);
}
function useModalScrollLock(open) {
  useEffect(() => {
    if (!open) return;
    lockModalScroll();
    return unlockModalScroll;
  }, [open]);
}
function Sensors({ d }) {
  return (
    <div className="sensors">
      {Object.entries(sensors).map(([key, [label, Icon]]) => {
        const val = d[key],
          lock = key === "locked";
        return (
          <div
            key={key}
            className={val == null ? "unknown" : val !== lock ? "warning" : ""}
          >
            <Icon size={23} />
            <span>{label}</span>
            <strong>
              {val == null
                ? "—"
                : lock
                  ? val
                    ? "已上锁"
                    : "未锁车"
                  : val
                    ? "未关"
                    : "已关"}
            </strong>
          </div>
        );
      })}
    </div>
  );
}
function Measures({ d }) {
  return (
    <div className="measures">
      {[
        ["预计续航", d.rangeKm, "km"],
        ["剩余油量", d.fuelPct, "%"],
        ["累计里程", d.odoKm, "km"],
      ].map(([label, n, unit]) => (
        <div key={label}>
          <small>{label}</small>
          <b>
            {fmt(n)}
            {n != null && <em>{unit}</em>}
          </b>
        </div>
      ))}
    </div>
  );
}
function Telemetry({ d }) {
  return (
    <div className="split">
      <section>
        <h3>
          <Disc3 />
          四轮胎压 <small>bar</small>
        </h3>
        <div className="tires">
          {["左前", "右前", "左后", "右后"].map((label, i) => (
            <div key={label}>
              <small>{label}</small>
              <b>{fmt([d.tires.fl, d.tires.fr, d.tires.rl, d.tires.rr][i])}</b>
            </div>
          ))}
        </div>
      </section>
      <section>
        <h3>
          <Thermometer />
          温度 <small>°C</small>
        </h3>
        {[
          ["车内", d.cabinTempC],
          ["车外", d.outsideTempC],
          ["机油", d.oilTempC],
        ].map(([l, n]) => (
          <p key={l}>
            {l}
            <b>{fmt(n)}</b>
          </p>
        ))}
      </section>
    </div>
  );
}
let amapLoaderKey = "";
let amapLoaderPromise = null;
function loadAmap(amap) {
  if (!amap || !amap.key) return Promise.reject(new Error("高德地图未配置"));
  if (!amapLoaderPromise || amapLoaderKey !== amap.key) {
    window._AMapSecurityConfig = { securityJsCode: amap.securityCode || "" };
    amapLoaderKey = amap.key;
    amapLoaderPromise = AMapLoader.load({
      key: amap.key,
      version: "2.0",
      plugins: ["AMap.Scale", "AMap.Geocoder"],
    }).catch((err) => {
      amapLoaderPromise = null;
      amapLoaderKey = "";
      throw err;
    });
  }
  return amapLoaderPromise;
}
function Parking({ row, amap, history = [], missing = null, onDelete }) {
  const [open, setOpen] = useState(false);
  const [mapError, setMapError] = useState("");
  const mapDialog = useRef(null);
  const mapDiv = useRef(null);
  const mapObj = useRef(null);
  const p = row ? row.data.position : null;
  const lat = p ? Number(p.lat) : null;
  const lon = p ? Number(p.lon) : null;
  const [address, setAddress] = useState("");
  const [addressFailed, setAddressFailed] = useState(false);
  useModalScrollLock(open);

  useEffect(() => {
    if (lat === null || lon === null) {
      setAddress("");
      setAddressFailed(false);
      return;
    }
    if (!amap || !amap.key) {
      setAddress("");
      setAddressFailed(true);
      return;
    }
    let cancelled = false;
    setAddress("");
    setAddressFailed(false);
    loadAmap(amap)
      .then((AMap) => {
        if (cancelled) return;
        const geocoder = new AMap.Geocoder({ extensions: "base" });
        geocoder.getAddress([lon, lat], (status, result) => {
          if (cancelled) return;
          const r = status === "complete" && result && result.regeocode;
          const text = r && r.formattedAddress;
          if (text) setAddress(text);
          else setAddressFailed(true);
        });
      })
      .catch(() => {
        if (!cancelled) setAddressFailed(true);
      });
    return () => { cancelled = true; };
  }, [lat, lon, amap && amap.key, amap && amap.securityCode]);

  useEffect(() => {
    if (!mapDialog.current) return;
    if (open && !mapDialog.current.open) mapDialog.current.showModal();
    if (!open && mapDialog.current.open) mapDialog.current.close();
  }, [open]);

  useEffect(() => {
    document.body.classList.toggle("map-open", open);
    return () => document.body.classList.remove("map-open");
  }, [open]);

  useEffect(() => {
    if (!open) return;
    if (!amap || !amap.key) {
      setMapError("高德地图未配置");
      return;
    }
    let cancelled = false;
    setMapError("");
    loadAmap(amap)
      .then((AMap) => {
        if (cancelled || !mapDiv.current) return;
        if (mapObj.current) mapObj.current.destroy();
        const map = new AMap.Map(mapDiv.current, {
          zoom: lat !== null && lon !== null ? 17 : 4,
          center: lat !== null && lon !== null ? [lon, lat] : [104.195397, 35.86166],
          viewMode: "2D",
          doubleClickZoom: true,
        });
        if (lat !== null && lon !== null) {
          map.add(
            new AMap.Marker({
              position: [lon, lat],
              title: "停车位置",
            })
          );
        }
        mapObj.current = map;
      })
      .catch((e) => {
        if (!cancelled) {
          setMapError(
            "高德地图加载失败" +
              (e && e.message ? "：" + e.message : "，请检查 Key、安全密钥和域名白名单")
          );
        }
      });
    return () => {
      cancelled = true;
      if (mapObj.current) {
        mapObj.current.destroy();
        mapObj.current = null;
      }
    };
  }, [open, lat, lon, amap && amap.key, amap && amap.securityCode]);

  return (
    <>
      <div className="card parking-card">
        <button
          className="parking-main"
          type="button"
          onClick={() => setOpen(true)}
        >
          <span className="symbol">
            <MapPin />
          </span>
          <div>
            <small>{row ? (missing ? "最后有效定位 · " : "最后停车 · ") + date(row.captured) : "停车位置"}</small>
            <strong>
              {p
                ? p.label || address || (addressFailed ? "地址暂不可用" : "正在获取地址…")
                : "位置不可用（车机未上报有效坐标）"}
            </strong>
          </div>
          <ArrowUpRight />
        </button>
        {missing && (
          <p className="parking-missing">
            <TriangleAlert size={15} />
            最近一次停车（{date(missing.captured)}）未取得定位
            {missing.lastLocated ? "，上方显示的是最后一次有效位置" : "，且没有历史有效位置"}。
          </p>
        )}
        <ParkingHistory items={history} amap={amap} onDelete={onDelete} />
      </div>
      <dialog
        ref={mapDialog}
        className="mapdialog"
        onClose={() => setOpen(false)}
      >
        <button
          className="close"
          type="button"
          aria-label="关闭地图"
          onClick={() => setOpen(false)}
        >
          <X />
        </button>
        <h3>
          <MapPin />
          {row ? "最后停车 · " + date(row.captured) : "停车位置"}
        </h3>
        <div ref={mapDiv} className="amapbox" />
        {mapError && (
          <p className="notice" role="alert">
            {mapError}
          </p>
        )}
        <small>
          {(p
            ? p.label || address || (addressFailed ? "地址暂不可用" : "正在获取地址…")
            : "位置不可用（车机未上报有效坐标），地图未标记车辆位置") + " · 高德地图"}
        </small>
      </dialog>
    </>
  );
}
function ParkingHistory({ items = [], amap, onDelete }) {
  const [listOpen, setListOpen] = useState(false);
  const [addresses, setAddresses] = useState({});
  const [selected, setSelected] = useState(null);
  const [mapError, setMapError] = useState("");
  const [deletingKey, setDeletingKey] = useState("");
  const listDialog = useRef(null);
  const mapDialog = useRef(null);
  const mapDiv = useRef(null);
  const mapObj = useRef(null);
  const locationKey = items.map((x) => x.lat + "," + x.lon).join("|");
  useModalScrollLock(listOpen);
  useModalScrollLock(Boolean(selected));

  useEffect(() => {
    if (!items.length) setListOpen(false);
  }, [items.length]);

  async function removePlace(item, key) {
    if (deletingKey) return;
    if (!window.confirm("确认删除这个停车地点？")) return;
    setDeletingKey(key);
    try {
      await onDelete(item);
    } finally {
      setDeletingKey("");
    }
  }

  useEffect(() => {
    const dialog = listDialog.current;
    if (!dialog) return;
    if (listOpen && !dialog.open) dialog.showModal();
    if (!listOpen && dialog.open) dialog.close();
  }, [listOpen]);

  useEffect(() => {
    if (!listOpen || !items.length || !amap || !amap.key) return;
    let cancelled = false;
    loadAmap(amap)
      .then((AMap) => {
        const geocoder = new AMap.Geocoder({ extensions: "base" });
        items.forEach((item) => {
          const key = item.lat + "," + item.lon;
          geocoder.getAddress([item.lon, item.lat], (status, result) => {
            if (cancelled) return;
            const text = status === "complete" && result?.regeocode?.formattedAddress;
            setAddresses((a) => ({ ...a, [key]: text || "地址暂不可用" }));
          });
        });
      })
      .catch(() => {
        if (!cancelled) {
          setAddresses((a) => {
            const next = { ...a };
            for (const item of items) next[item.lat + "," + item.lon] = "地址暂不可用";
            return next;
          });
        }
      });
    return () => { cancelled = true; };
  }, [listOpen, locationKey, amap && amap.key]);

  useEffect(() => {
    if (!selected) return;
    if (mapDialog.current && !mapDialog.current.open) mapDialog.current.showModal();
    let cancelled = false;
    if (!amap || !amap.key) {
      setMapError("高德地图未配置");
      return;
    }
    setMapError("");
    loadAmap(amap)
      .then((AMap) => {
        if (cancelled || !mapDiv.current) return;
        if (mapObj.current) mapObj.current.destroy();
        const map = new AMap.Map(mapDiv.current, {
          zoom: 17,
          center: [selected.lon, selected.lat],
          viewMode: "2D",
        });
        map.add(new AMap.Marker({ position: [selected.lon, selected.lat], title: "停车位置" }));
        mapObj.current = map;
      })
      .catch(() => { if (!cancelled) setMapError("高德地图加载失败"); });
    return () => {
      cancelled = true;
      if (mapObj.current) { mapObj.current.destroy(); mapObj.current = null; }
    };
  }, [selected, amap && amap.key]);

  if (!items.length) return null;
  return (
    <>
      <button
        type="button"
        className="parking-history-trigger"
        onClick={() => setListOpen(true)}
      >
        <span>最近停车地点</span>
        <small>{items.length} 个已记录位置</small>
        <ChevronRight size={16} aria-hidden="true" />
      </button>
      <dialog
        ref={listDialog}
        className="historydialog"
        onClose={() => setListOpen(false)}
      >
        <button
          className="close"
          type="button"
          aria-label="关闭停车地点列表"
          onClick={() => listDialog.current?.close()}
        >
          <X />
        </button>
        <h2>最近停车地点</h2>
        <small>按最近停车时间排序 · 点击一项查看地图</small>
        <div className="parking-history-list">
          {items.map((item) => {
            const key = item.lat + "," + item.lon;
            return (
              <div className="record parking-history-record" key={key}>
                <button
                  type="button"
                  className="parking-history-open"
                  disabled={Boolean(deletingKey)}
                  onClick={() => {
                    listDialog.current?.close();
                    setSelected(item);
                  }}
                >
                  <span className="symbol"><MapPin /></span>
                  <div>
                    <strong>{addresses[key] || "正在获取地址…"}</strong>
                    <small>{date(item.time)} · 点击查看地图</small>
                  </div>
                  <ChevronRight size={18} />
                </button>
                <button
                  type="button"
                  className="parking-history-delete"
                  aria-label={`删除停车地点 ${date(item.time)}`}
                  title="删除停车地点"
                  disabled={Boolean(deletingKey)}
                  onClick={() => removePlace(item, key)}
                >
                  {deletingKey === key ? (
                    <LoaderCircle className="spin" size={18} aria-hidden="true" />
                  ) : (
                    <Trash2 size={18} aria-hidden="true" />
                  )}
                </button>
              </div>
            );
          })}
        </div>
      </dialog>
      <dialog
        ref={mapDialog}
        className="mapdialog"
        onClose={() => setSelected(null)}
      >
        <button
          className="close"
          type="button"
          aria-label="关闭停车地图"
          onClick={() => mapDialog.current?.close()}
        >
          <X />
        </button>
        <h3><MapPin />{selected ? "停车位置 · " + date(selected.time) : "停车位置"}</h3>
        <div ref={mapDiv} className="amapbox" />
        {mapError && <p className="notice" role="alert">{mapError}</p>}
        <small>
          {selected
            ? (addresses[selected.lat + "," + selected.lon] || "地址暂不可用") + " · 高德地图"
            : ""}
        </small>
      </dialog>
    </>
  );
}
const actions = { closeWindows: "关闭车窗", lock: "锁车" };

function Controls({ controls, row, recent, reload }) {
  const [pending, choose] = useState(null);
  const [busy, wait] = useState(false);
  const [message, report] = useState("");
  const revision = row.data.revision;
  const available = recent ? controls.actions : [];
  const selected = pending && pending.revision === revision && available.includes(pending.action)
    ? pending.action : null;
  async function confirm() {
    if (!selected || busy) return;
    wait(true);
    try {
      await api("simulation", "POST", pending);
      report("模拟" + actions[selected] + "已完成");
    } catch (e) {
      report(e.message === "409" ? "车况已变化，请重新确认" : "结果未知，请刷新后查看记录");
    } finally {
      choose(null);
      await reload();
      wait(false);
    }
  }
  return (
    <section className="controls">
      <h3>模拟车控 <small>仅演示 · 不连接实车</small></h3>
      {!available.length && <small>{recent ? controls.reason : "快照已离线，请在设置中切换模拟场景"}</small>}
      {selected ? (
        <>
          <p>确认在模拟车辆上{actions[selected]}？</p>
          <div className="control-row">
            <button disabled={busy} onClick={() => choose(null)}>取消</button>
            <button className="primary" disabled={busy} onClick={confirm}>
              {busy ? "处理中…" : "确认" + actions[selected]}
            </button>
          </div>
        </>
      ) : (
        available.map(action => (
          <button key={action} className="primary" disabled={busy} onClick={() => {
            report("");
            choose({ action, revision });
          }}>
            {action === "lock" ? <LockKeyhole size={18}/> : <Square size={18}/>}
            {actions[action]}
          </button>
        ))
      )}
      <div role="status">{message}</div>
      {controls.history.length > 0 && (
        <details>
          <summary>模拟操作记录（{controls.history.length}）</summary>
          {controls.history.map(({ at, action }, i) => (
            <p key={i}>{date(at)} · {actions[action]}完成</p>
          ))}
        </details>
      )}
    </section>
  );
}

function Sources({ row }) {
  const d = row?.data || {};
  return (
    <details className="sources" open>
      <summary>最近一次采集 · 字段检查</summary>
      {Object.entries({ ...sensors, fuelPct: ["油量"], speedKmh: ["车速"], parked: ["停车状态"] })
        .map(([key, [label]]) => (
          <p key={key}>{label}<b>{d[key] == null ? "未知" : "有读数"}</b></p>
        ))}
      <small>只显示最近一次快照的字段完整性。网络来源、锁车后是否持续上报仍需实测。</small>
    </details>
  );
}

function Status({ row, now, parking, open, stale, controls, reload, amap, maintenance, parkingHistory, tripEnabled, parkingMissing, onDeleteParking }) {
  const d = row?.data ?? EMPTY,
    captured = row?.captured ?? null,
    delta = captured == null ? null : now - captured,
    recent = delta != null && delta <= 90 && !stale;
  const left = Object.keys(sensors).filter(
    (k) => k !== "locked" && d[k] === true,
  );
  const fuelClass =
    d.fuelPct == null ? "" : d.fuelPct < 20 ? "low" : d.fuelPct < 60 ? "warn" : "";
  return (
    <>
      <section className="hero">
        <div className="topline">
          <div>
            <h1>我的途锐</h1>
            <small>TOUAREG &nbsp; / &nbsp; CR</small>
          </div>
          <div className={"badge " + (recent ? "active" : "")}>
            <i />
            {recent ? "近期上报" : captured == null ? "等待上报" : "离线快照"}
          </div>
        </div>
        <img className="car" src="/touareg-cr.webp" alt="银色大众途锐 CR 侧前方效果图" />
        <Measures d={d} />
        <div
          className={"fuel " + fuelClass}
          role="progressbar"
          aria-label="剩余油量"
          aria-valuemin="0"
          aria-valuemax="100"
          aria-valuenow={d.fuelPct ?? undefined}
        >
          <div style={{ width: (d.fuelPct ?? 0) + "%" }} />
        </div>
        <div className="timestamp">
          <Clock3 size={14} />
          {captured == null ? (
            <b>等待首次上报 · 暂无车况数据</b>
          ) : (
            <>
              {age(delta)}采集 · {date(captured)}
              <b>
                {d.parked === true
                  ? "采集时已停车"
                  : d.speedKmh > 0
                    ? "采集时行驶中"
                    : "停车状态未知"}
              </b>
            </>
          )}
        </div>
        {maintenance?.lastOdoKm != null && maintenance.remainingKm != null && (
          <div className={"service-note " + (maintenance.due ? "low" : maintenance.soon ? "warn" : "")}>
            <span>{maintenance.due ? "保养已超期" : "距下次保养"}</span>
            <b>{Math.abs(maintenance.remainingKm)} km</b>
            <small>下次 {Math.round(maintenance.nextOdoKm)} km</small>
          </div>
        )}
      </section>
      <div className="detail">
        {left.length > 0 && (
          <div className="notice">
            <TriangleAlert size={18} />
            采集时{left.map((k) => sensors[k][0]).join("、")}未关
          </div>
        )}
        <section>
          <h3>
            门窗状态{" "}
            <button className="link" onClick={() => open("history")}>
              <History size={16} />
              历史快照
              <ChevronRight size={15} />
            </button>
          </h3>
          <Sensors d={d} />
          <small className="hint">
            门窗为分组读数，车门已关不代表车辆已上锁。
          </small>
        </section>
        {controls && <Controls {...{ controls, row, recent, reload }} />}
        {tripEnabled && (
          <Parking
            row={parking}
            amap={amap}
            history={parkingHistory}
            missing={parkingMissing}
            onDelete={onDeleteParking}
          />
        )}
        <Telemetry d={d} />
      </div>
    </>
  );
}
function Records({ items, open, mode, onDelete }) {
  const title =
    mode === "history"
      ? "历史快照"
      : mode === "trips"
        ? "行程记录"
        : "用车提醒";
  return (
    <section>
      <h2>{title}</h2>
      <small>
        {mode === "history"
          ? "最近 60 次采集 · 点击查看详情"
          : mode === "trips"
            ? "按连续移动与停车读数估算，数据中断可能漏记。"
            : "停车时门窗未关，或油量 / 胎压越过低阈值时记录。"}
      </small>
      {!items.length && <div className="empty">暂无记录</div>}
      {items.map((r) =>
        mode === "trips" ? (
          <div className="record trip-record" key={r.start}>
            <button
              type="button"
              className="trip-open"
              onClick={() => open({ ...r, kind: "trip" })}
            >
              <span className="symbol">
                <Route />
              </span>
              <div className="record-copy">
                <strong>
                  {date(r.start)} — {date(r.end).slice(-5)}
                </strong>
                <small>
                  {Math.ceil((r.end - r.start) / 60)} 分钟
                  {r.avgSpeedKmh != null ? ` · 均速 ${r.avgSpeedKmh} km/h` : ""}
                  {r.avgL100 != null ? ` · 约 ${r.avgL100} L/100km` : ""}
                </small>
              </div>
              <span className="trip-tail">
                <b>{r.km} km</b>
                <ChevronRight size={18} aria-hidden="true" />
              </span>
            </button>
            <button
              type="button"
              className="trip-delete"
              aria-label={`删除行程 ${date(r.start)}`}
              title="删除行程"
              onClick={() => onDelete(r.start)}
            >
              <Trash2 size={18} aria-hidden="true" />
            </button>
          </div>
        ) : mode === "alerts" ? (
          <div className="record" key={r.time}>
            <span className="symbol warning">
              <TriangleAlert />
            </span>
            <div>
              <strong>
                {r.fields && r.fields.length
                  ? r.fields.map((k) => sensors[k][0]).join("、") + "未关"
                  : r.message || "车辆异常"}
              </strong>
              <small>{date(r.time)} · 历史记录</small>
            </div>
          </div>
        ) : (
          <button className="record" key={r.captured} onClick={() => open(r)}>
            <span className="symbol">
              <Clock3 />
            </span>
            <div>
              <strong>{date(r.captured)}</strong>
              <small>
                续航 {fmt(r.data.rangeKm, " km")} · 油量{" "}
                {fmt(r.data.fuelPct, "%")}
              </small>
            </div>
            <ChevronRight />
          </button>
        ),
      )}
    </section>
  );
}
function TripDetail({ trip, amap, onDelete }) {
  const [addresses, setAddresses] = useState({ start: "", end: "" });
  const [failed, setFailed] = useState({ start: false, end: false });
  const [track, setTrack] = useState(null);
  const [trackError, setTrackError] = useState("");
  const mapDiv = useRef(null);
  const mapObj = useRef(null);
  const startLat = trip.startPosition ? Number(trip.startPosition.lat) : null;
  const startLon = trip.startPosition ? Number(trip.startPosition.lon) : null;
  const endLat = trip.position ? Number(trip.position.lat) : null;
  const endLon = trip.position ? Number(trip.position.lon) : null;
  useEffect(() => {
    let cancelled = false;
    setAddresses({ start: "", end: "" });
    setFailed({ start: false, end: false });
    if ((startLat === null || startLon === null) || !amap || !amap.key) return;
    loadAmap(amap)
      .then((AMap) => {
        const g = new AMap.Geocoder({ extensions: "base" });
        g.getAddress([startLon, startLat], (status, result) => {
          if (cancelled) return;
          const text = status === "complete" && result?.regeocode?.formattedAddress;
          if (text) setAddresses((a) => ({ ...a, start: text }));
          else setFailed((f) => ({ ...f, start: true }));
        });
        if (endLat !== null && endLon !== null) {
          g.getAddress([endLon, endLat], (status, result) => {
            if (cancelled) return;
            const text = status === "complete" && result?.regeocode?.formattedAddress;
            if (text) setAddresses((a) => ({ ...a, end: text }));
            else setFailed((f) => ({ ...f, end: true }));
          });
        }
      })
      .catch(() => {
        if (!cancelled) setFailed({ start: true, end: true });
      });
    return () => { cancelled = true; };
  }, [startLat, startLon, endLat, endLon, amap && amap.key]);
  useEffect(() => {
    let cancelled = false;
    setTrack(null);
    setTrackError("");
    api("trip/" + trip.start)
      .then((detail) => { if (!cancelled) setTrack(detail.track || []); })
      .catch(() => { if (!cancelled) setTrackError("行程轨迹加载失败"); });
    return () => { cancelled = true; };
  }, [trip.start]);
  useEffect(() => {
    if (!track || track.length < 2 || !mapDiv.current || !amap || !amap.key) return;
    let cancelled = false;
    loadAmap(amap)
      .then((AMap) => {
        if (cancelled || !mapDiv.current) return;
        const path = track
          .map((p) => [Number(p.lon), Number(p.lat)])
          .filter((p) => Number.isFinite(p[0]) && Number.isFinite(p[1]));
        if (path.length < 2) return;
        if (mapObj.current) mapObj.current.destroy();
        const map = new AMap.Map(mapDiv.current, {
          zoom: 15,
          center: path[path.length - 1],
          viewMode: "2D",
        });
        const line = new AMap.Polyline({
          path,
          strokeColor: "#14746c",
          strokeWeight: 5,
          showDir: true,
        });
        map.add(line);
        map.add(new AMap.Marker({ position: path[0], title: "起点" }));
        map.add(new AMap.Marker({ position: path[path.length - 1], title: "终点" }));
        map.setFitView([line], false, [40, 40, 40, 40]);
        mapObj.current = map;
      })
      .catch(() => { if (!cancelled) setTrackError("行程轨迹地图加载失败"); });
    return () => {
      cancelled = true;
      if (mapObj.current) { mapObj.current.destroy(); mapObj.current = null; }
    };
  }, [track, amap && amap.key]);
  const startText = trip.startPosition
    ? addresses.start || (failed.start ? "地址暂不可用" : "正在获取起点地址…")
    : "未记录起点位置";
  const endText = trip.position
    ? addresses.end || (failed.end ? "地址暂不可用" : "正在获取终点地址…")
    : "未记录终点位置";
  const num = (v, unit = "") => (v == null ? "—" : v + unit);
  const tires = trip.tiresEnd || {};
  const tireText = [["fl", "左前"], ["fr", "右前"], ["rl", "左后"], ["rr", "右后"]]
    .filter(([k]) => tires[k] != null)
    .map(([k, n]) => n + " " + tires[k]).join(" · ");
  return (
    <section className="trip-detail">
      <h2>行程详情</h2>
      <small>{date(trip.start)} — {date(trip.end).slice(-5)}</small>
      <div className="trip-main">
        <div><small>里程</small><b>{num(trip.km, " km")}</b></div>
        <div><small>时长</small><b>{Math.ceil((trip.end - trip.start) / 60)} 分钟</b></div>
        <div><small>平均速度</small><b>{num(trip.avgSpeedKmh, " km/h")}</b></div>
        <div><small>最高采样车速</small><b>{num(trip.maxSpeedKmh, " km/h")}</b></div>
      </div>
      <h3>驾驶画像</h3>
      <p>怠速占比 <b>{trip.idlePct == null ? "—" : trip.idlePct + "%"}{trip.idleSec != null ? " · 约 " + Math.round(trip.idleSec / 60) + " 分钟" : ""}</b></p>
      <p>明显加速 <b>{trip.accelEvents == null ? "—" : trip.accelEvents + " 次"}</b></p>
      <p>明显减速 <b>{trip.decelEvents == null ? "—" : trip.decelEvents + " 次"}</b></p>
      <p>冷车机油温度 <b>{trip.oilStartC == null ? "—" : trip.oilStartC + " °C"}</b></p>
      <p>机油达到 70°C <b>{trip.oilWarmupSec == null ? "本次未达到 / 数据不足" : trip.oilWarmupSec === 0 ? "出发时已 ≥70°C" : "约 " + Math.round(trip.oilWarmupSec / 60) + " 分钟"}</b></p>
      <small>画像来自约 5 秒的采样快照：怠速为相邻采样中车速 &lt;1 km/h 的时间占比；明显加减速按相邻采样速度变化 ≥15 km/h 计数。</small>
      <h3>起终点</h3>
      <p className="trip-address"><b>起点</b>{startText}</p>
      <p className="trip-address"><b>终点</b>{endText}</p>
      <h3>行程轨迹</h3>
      {track === null ? (
        <small>正在加载行程轨迹…</small>
      ) : track.length < 2 ? (
        <small>这次行程没有可用的定位轨迹点（旧数据或当时未定位）。</small>
      ) : (
        <div ref={mapDiv} className="trip-map" />
      )}
      {trackError && <small role="alert">{trackError}</small>}
      <h3>燃油与续航</h3>
      <p>油量 <b>{num(trip.fuelStartPct, "%")} → {num(trip.fuelEndPct, "%")}</b></p>
      <p>本次消耗 <b>{trip.fuelUsedL == null ? "—" : "约 " + trip.fuelUsedL + " L"}</b></p>
      <p>平均油耗 <b>{trip.avgL100 == null ? "—" : "约 " + trip.avgL100 + " L/100km"}</b></p>
      <p>表显续航 <b>{num(trip.rangeStartKm)} → {num(trip.rangeEndKm)} km</b></p>
      {trip.avgL100 == null && (
        <small>本次里程不足 5 km，或油量/里程变化异常，不做 L/100km 推算。</small>
      )}
      <h3>温度与胎压</h3>
      <p>车外温度 <b>{num(trip.outsideMinC)} – {num(trip.outsideMaxC)} °C</b></p>
      <p>车内温度 <b>{num(trip.cabinMinC)} – {num(trip.cabinMaxC)} °C</b></p>
      <p>机油最高 <b>{num(trip.oilMaxC, " °C")}</b></p>
      <p>结束时胎压 <b>{tireText || "—"}</b>{tireText ? " bar" : ""}</p>
      <h3>数据质量</h3>
      <p>采样点 <b>{trip.samples} 个</b></p>
      <p>最长采样间隔 <b>{num(trip.maxGapSec, " 秒")}</b></p>
      <p>结束时门锁 <b>{trip.lockAtEnd === true ? "已上锁" : trip.lockAtEnd === false ? "未上锁" : "未知"}</b></p>
      {trip.openWhileMoving > 0 && (
        <p className="notice">行驶中有 {trip.openWhileMoving} 个采样点检测到门窗/后备箱开启。</p>
      )}
      <small>所有指标来自 5–15 秒的快照采样，是估算值；采样断开时里程、油耗和温度可能漏记。</small>
      <button
        type="button"
        className="trip-delete-link"
        onClick={() => onDelete(trip.start)}
      >
        <Trash2 size={16} aria-hidden="true" />
        删除这条行程
      </button>
    </section>
  );
}
function b64uToBytes(value) {
  const pad = "=".repeat((4 - (value.length % 4)) % 4);
  const binary = atob(value.replace(/-/g, "+").replace(/_/g, "/") + pad);
  return Uint8Array.from(binary, (ch) => ch.charCodeAt(0));
}
function bytesToB64u(value) {
  const bytes = new Uint8Array(value);
  let s = "";
  for (let i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
function publicKeyOptions(options, operation) {
  const key = { ...options, challenge: b64uToBytes(options.challenge) };
  if (operation === "create") {
    key.user = { ...options.user, id: b64uToBytes(options.user.id) };
    key.excludeCredentials = (options.excludeCredentials || []).map((c) => ({
      ...c,
      id: b64uToBytes(c.id),
    }));
  } else {
    key.allowCredentials = (options.allowCredentials || []).map((c) => ({
      ...c,
      id: b64uToBytes(c.id),
    }));
  }
  return key;
}
function registrationCredentialJSON(cred) {
  const r = cred.response;
  return {
    id: cred.id,
    rawId: bytesToB64u(cred.rawId),
    type: cred.type,
    authenticatorAttachment: cred.authenticatorAttachment || undefined,
    response: {
      clientDataJSON: bytesToB64u(r.clientDataJSON),
      attestationObject: bytesToB64u(r.attestationObject),
      transports: r.getTransports ? r.getTransports() : [],
    },
  };
}
function authenticationCredentialJSON(cred) {
  const r = cred.response;
  const response = {
    clientDataJSON: bytesToB64u(r.clientDataJSON),
    authenticatorData: bytesToB64u(r.authenticatorData),
    signature: bytesToB64u(r.signature),
  };
  if (r.userHandle) response.userHandle = bytesToB64u(r.userHandle);
  return {
    id: cred.id,
    rawId: bytesToB64u(cred.rawId),
    type: cred.type,
    authenticatorAttachment: cred.authenticatorAttachment || undefined,
    response,
  };
}
function Login({ reload }) {
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(null);
  const [faceIdEnabled, setFaceIdEnabled] = useState(false);
  useEffect(() => {
    let alive = true;
    api("webauthn/status")
      .then((v) => alive && setFaceIdEnabled(!!v.available))
      .catch(() => {});
    return () => { alive = false; };
  }, []);
  const showFaceId =
    faceIdEnabled &&
    "PublicKeyCredential" in window &&
    !!navigator.credentials;
  async function faceIdLogin() {
    if (busy || !showFaceId) return;
    setBusy("faceId");
    setErr(null);
    try {
      const options = await api("webauthn/login/options", "POST");
      const cred = await navigator.credentials.get({
        publicKey: publicKeyOptions(options, "get"),
      });
      await api("webauthn/login/verify", "POST", authenticationCredentialJSON(cred));
      await reload();
    } catch (e) {
      setErr({
        source: "faceId",
        message:
          e.name === "NotAllowedError"
            ? "Face ID 验证未完成或已取消，可改用密码登录。"
            : "Face ID 登录失败，请改用密码登录。",
      });
    } finally {
      setBusy(null);
    }
  }
  async function passwordLogin(e) {
    e.preventDefault();
    if (busy) return;
    setBusy("password");
    setErr(null);
    try {
      await api("session", "POST", { key: e.target.elements.secret.value });
      await reload();
    } catch {
      setErr({
        source: "password",
        message: "无法登录，请检查访问密钥和连接。",
      });
    } finally {
      setBusy(null);
    }
  }
  return (
    <main className="login-page">
      <form
        className="card login"
        onSubmit={passwordLogin}
        aria-busy={busy ? "true" : undefined}
      >
        <img
          className="login-logo"
          src="/icon.svg"
          width="48"
          height="48"
          alt="大众 VW 标志"
        />
        <h1>登录云·途锐</h1>
        <p className="login-lead">
          {showFaceId
            ? "使用车主访问密钥，或通过 Face ID 快速登录。"
            : "请输入车主访问密钥，登录后查看车辆状态。"}
        </p>
        <label className="login-field" htmlFor="owner-secret">
          <span>车主访问密钥</span>
          <input
            id="owner-secret"
            name="secret"
            type="password"
            required
            autoComplete="current-password"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            enterKeyHint="go"
            placeholder="请输入访问密钥"
            aria-invalid={err?.source === "password" ? "true" : undefined}
            aria-describedby={err ? "login-error" : undefined}
            onChange={() => err && setErr(null)}
          />
        </label>
        {err && (
          <p className="login-error" id="login-error" role="alert">
            <CircleAlert size={18} aria-hidden="true" />
            <span>{err.message}</span>
          </p>
        )}
        <button
          className="primary login-submit"
          type="submit"
          disabled={!!busy}
        >
          {busy === "password" ? "登录中…" : "密码登录"}
        </button>
        {showFaceId && (
          <>
            <div className="login-divider" aria-hidden="true">
              <span>or</span>
            </div>
            <button
              className="login-faceid"
              type="button"
              disabled={!!busy}
              onClick={faceIdLogin}
            >
              {busy === "faceId" ? (
                <LoaderCircle className="spin" size={20} aria-hidden="true" />
              ) : (
                <ScanFace size={20} aria-hidden="true" />
              )}
              {busy === "faceId" ? "验证中…" : "Face ID 登录"}
            </button>
            <p className="login-faceid-hint">
              无需输入访问密钥
            </p>
          </>
        )}
      </form>
    </main>
  );
}
function PasskeySettings() {
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const refresh = () =>
    api("webauthn/status").then(setStatus).catch(() => setMessage("无法读取 Face ID 状态。"));
  useEffect(() => { refresh(); }, []);
  async function enroll() {
    if (!navigator.credentials || !window.PublicKeyCredential) {
      setMessage("此浏览器不支持 Face ID / 通行密钥。");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      const options = await api("webauthn/register/options", "POST");
      const cred = await navigator.credentials.create({
        publicKey: publicKeyOptions(options, "create"),
      });
      await api("webauthn/register/verify", "POST", registrationCredentialJSON(cred));
      await refresh();
      setMessage("Face ID 登录已开启。下次登录可以点「用 Face ID 登录」。");
    } catch (e) {
      setMessage(
        e.name === "NotAllowedError"
          ? "Face ID 注册未完成或已取消。"
          : "Face ID 注册失败，请重试或改用密码登录。"
      );
    } finally {
      setBusy(false);
    }
  }
  async function remove() {
    if (!window.confirm("移除后只能用密码登录，确定移除 Face ID 登录吗？")) return;
    setBusy(true);
    try {
      await api("webauthn/remove", "POST");
      await refresh();
      setMessage("已移除 Face ID 登录。");
    } catch {
      setMessage("移除失败，请重试。");
    } finally {
      setBusy(false);
    }
  }
  if (!status) return null;
  return (
    <div className="passkey-settings">
      <h3>
        <ScanFace size={18} aria-hidden="true" />
        Face ID 登录
      </h3>
      <small>
        {status.available
          ? `已开启（已绑定 ${status.count} 个通行密钥）。`
          : "尚未开启。"}
      </small>
      <button className="primary" type="button" disabled={busy} onClick={enroll}>
        {busy ? "正在处理…" : status.available ? "添加 Face ID" : "开启 Face ID 登录"}
      </button>
      {status.available && (
        <button className="record" type="button" disabled={busy} onClick={remove}>
          移除 Face ID 登录
        </button>
      )}
      {message && <small role="status">{message}</small>}
      <small>使用本设备的 Face ID / 设备密码注册。启用后登录页会出现「用 Face ID 登录」。</small>
    </div>
  );
}
function PasswordForm() {
  const formRef = useRef(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [good, setGood] = useState(false);
  async function submit(e) {
    e.preventDefault();
    const values = e.currentTarget.elements;
    if (values.next.value !== values.confirm.value) {
      setGood(false);
      setMessage("两次输入的新密码不一致。");
      return;
    }
    setBusy(true);
    setGood(false);
    setMessage("");
    try {
      await api("password", "POST", {
        current: values.current.value,
        new: values.next.value,
      });
      formRef.current.reset();
      setGood(true);
      setMessage("登录密码已修改，其他设备上的登录已失效。");
    } catch (err) {
      setMessage(
        err.message === "400"
          ? "当前密码不正确，或新密码不符合要求。"
          : err.message === "422"
            ? "新密码至少需要 8 位。"
            : "修改失败，请稍后重试。"
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="password-form" ref={formRef} onSubmit={submit}>
      <h3>
        <KeyRound size={18} aria-hidden="true" />
        修改登录密码
      </h3>
      <label>
        当前密码
        <input name="current" type="password" required autoComplete="current-password" />
      </label>
      <label>
        新密码（至少 8 位）
        <input name="next" type="password" required minLength={8} maxLength={256} autoComplete="new-password" />
      </label>
      <label>
        确认新密码
        <input name="confirm" type="password" required minLength={8} maxLength={256} autoComplete="new-password" />
      </label>
      <button className="primary" type="submit" disabled={busy}>
        {busy ? "正在修改…" : "修改登录密码"}
      </button>
      {message && <small role="status" className={good ? "active" : "notice"}>{message}</small>}
      <small>修改后，其他设备上的登录会失效；本设备保持登录。</small>
    </form>
  );
}
function TrendChart({ values, unit, color = "#14746c", label = "趋势图" }) {
  const valid = values
    .map((value, index) => (typeof value === "number" ? { value, index } : null))
    .filter(Boolean);
  if (valid.length < 2) return <div className="chart-empty">数据还不够，暂时画不出趋势</div>;
  const w = 620, h = 150, left = 18, right = 18, top = 14, bottom = 20;
  const min = Math.min(...valid.map((x) => x.value));
  const max = Math.max(...valid.map((x) => x.value));
  const span = max - min || 1;
  const x = (i) => left + (i / (values.length - 1)) * (w - left - right);
  const y = (v) => top + (1 - (v - min) / span) * (h - top - bottom);
  const points = valid.map((p) => `${x(p.index).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  const area = `M ${x(valid[0].index).toFixed(1)} ${(h - bottom).toFixed(1)} L ${points.replace(/ /g, " L ")} L ${x(valid[valid.length - 1].index).toFixed(1)} ${(h - bottom).toFixed(1)} Z`;
  return (
    <svg className="trend" viewBox={`0 0 ${w} ${h}`} role="img" aria-label={label}>
      <line x1={left} y1={h - bottom} x2={w - right} y2={h - bottom} stroke="#d9e6e4" />
      <path d={area} fill={color} opacity="0.1" />
      <polyline points={points} fill="none" stroke={color} strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={x(valid[valid.length - 1].index)} cy={y(valid[valid.length - 1].value)} r="4" fill={color} />
      <text x={left} y={top - 2} fill="#557078" fontSize="15">{max.toFixed(1)} {unit}</text>
      <text x={left} y={h - 3} fill="#557078" fontSize="15">{min.toFixed(1)} {unit}</text>
    </svg>
  );
}

function Bars({ items, unit }) {
  if (!items.length) return <div className="chart-empty">暂无数据</div>;
  const max = Math.max(...items.map((x) => x.value), 1);
  return (
    <div className="bars" aria-label="柱状图">
      {items.map((item) => (
        <div className="bar" key={item.label + item.value}>
          <b>{item.value.toFixed(1)}{unit}</b>
          <span style={{ height: Math.max(4, (item.value / max) * 100) + "%" }} />
          <small>{item.label}</small>
        </div>
      ))}
    </div>
  );
}

function FuelAnalytics({ data, trips, analytics, latest }) {
  if (!data) return (
    <section className="analysis">
      <h2>用车分析</h2>
      <div className="empty">正在分析…</div>
    </section>
  );
  const events = data.events || [];
  const summary = data.summary || {};
  const series = data.series || [];
  const monthly = [];
  for (const trip of trips || []) {
    const d = new Date(trip.start * 1000);
    const key = (d.getMonth() + 1) + "月";
    let row = monthly.find((x) => x.label === key);
    if (!row) monthly.push((row = { label: key, value: 0 }));
    row.value += trip.km;
  }
  const fills = events.map((e) => ({ label: shortDate(e.at), value: e.liters_est }));
  const consumption = events.map((e) => e.avgL100);
  const week = analytics?.week;
  const recentDays = (analytics?.days || []).slice(-7).map((d) => ({
    label: d.day.slice(5), value: d.km,
  }));
  const tire = analytics?.tire;
  const tireDays = tire?.days || [];
  const tireCols = [["fl", "左前"], ["fr", "右前"], ["rl", "左后"], ["rr", "右后"]];
  return (
    <section className="analysis">
      <h2>用车分析</h2>
      <small>根据车机上报的油量百分比、续航和里程估算；行车约 5 秒，停车通常约 15 秒（刚停车 3 分钟内约 5 秒），解锁/门窗动作会即时触发采集；油量 1% 分辨率，趋势仅供参考。</small>
      <h3>
        <CalendarDays size={18} aria-hidden="true" />
        本周 <small>周一至现在 · 按当前累计数据</small>
      </h3>
      <div className="kpi-grid">
        <div><small>本周里程</small><b>{(week?.km ?? 0).toFixed(1)}<em>km</em></b></div>
        <div><small>本周平均油耗</small><b>{week?.avgL100 == null ? "—" : week.avgL100.toFixed(1)}<em>L/100km</em></b></div>
        <div><small>按本周油耗估算续航</small><b>{week?.estimatedRangeKm == null ? "—" : week.estimatedRangeKm}<em>km</em></b></div>
        <div><small>本周行程</small><b>{week?.tripCount ?? 0}<em>次</em></b></div>
      </div>
      <h3>
        <ChartColumn size={18} aria-hidden="true" />
        近 7 个有记录日期的里程 <small>km</small>
      </h3>
      <Bars items={recentDays} unit="km" />
      <h3>
        <Activity size={18} aria-hidden="true" />
        胎压趋势 <small>停车时日均值 · bar</small>
      </h3>
      {tireDays.length === 0 ? (
        <div className="chart-empty">每次停车后会记录四轮胎压；积累多日数据后即可查看趋势和慢漏气提示。</div>
      ) : (
        <>
          <div className="tire-grid">
            {tireCols.map(([key, label]) => {
              const reading = tire?.wheels?.[key] || {};
              return (
                <div key={key}>
                  <small>{label}</small>
                  <b>{reading.latest == null ? "—" : reading.latest.toFixed(2)}<em>bar</em></b>
                  <small>较首次 {reading.delta == null ? "—" : (reading.delta > 0 ? "+" : "") + reading.delta.toFixed(2)}</small>
                </div>
              );
            })}
          </div>
          {(tire?.suspects || []).length > 0 ? (
            <p className="notice" role="status">
              <TriangleAlert size={18} />
              {(tire.suspects || []).map((k) => (tireCols.find((c) => c[0] === k) || [null, k])[1]).join("、")}轮压多日下降较多，建议检查；这只是趋势提示，不是诊断结论。
            </p>
          ) : (
            <small>暂未发现单轮相对其他轮明显的多日下降；至少 3 天停车数据后才做慢漏气提示。</small>
          )}
          <div className="tire-trend">
            <div className="tire-trend-row tire-trend-head">
              <span>日期</span>{tireCols.map(([key, label]) => <span key={key}>{label}</span>)}<span>车外</span>
            </div>
            {tireDays.slice().reverse().slice(0, 7).map((d) => (
              <div className="tire-trend-row" key={d.day}>
                <span>{d.day.slice(5)}</span>
                {tireCols.map(([key]) => <span key={key}>{d[key] == null ? "—" : d[key].toFixed(2)}</span>)}
                <span>{d.outsideTempC == null ? "—" : d.outsideTempC + "°C"}</span>
              </div>
            ))}
          </div>
          <small>胎压取停车快照的日均值并参考车外温度；当前实车未提供有效轮胎温度，不能单独据此诊断慢漏气。</small>
        </>
      )}
      <h3>
        <Fuel size={18} aria-hidden="true" />
        加油统计
      </h3>
      <div className="kpi-grid">
        <div><small>检测到加油</small><b>{summary.fills ?? 0}<em>次</em></b></div>
        <div><small>累计加油</small><b>{(summary.totalLiters ?? 0).toFixed(1)}<em>L</em></b></div>
        <div><small>平均油耗</small><b>{summary.avgL100 == null ? "—" : summary.avgL100.toFixed(1)}<em>L/100km</em></b></div>
        <div><small>上次加油后</small><b>{summary.sinceFillKm == null ? "—" : summary.sinceFillKm.toFixed(1)}<em>km</em></b></div>
      </div>
      <h3>
        <Droplet size={18} aria-hidden="true" />
        剩余油量变化
      </h3>
      <TrendChart label="剩余油量变化" values={series.map((x) => x.fuelPct)} unit="%" />
      <h3>
        <Gauge size={18} aria-hidden="true" />
        表显续航变化
      </h3>
      <TrendChart label="表显续航变化" values={series.map((x) => x.rangeKm)} unit="km" color="#4779a8" />
      <h3>
        <ChartLine size={18} aria-hidden="true" />
        每箱油平均油耗 <small>L/100km · 逐次加油</small>
      </h3>
      {consumption.filter((v) => v != null).length ? (
        <TrendChart label="每箱油平均油耗" values={consumption} unit="L/100km" color="#b37518" />
      ) : (
        <div className="chart-empty">{events.length ? "需要至少两段加油记录才能算区间油耗" : "还没检测到加油记录。检测到油量与续航同时明显上升后会自动记一笔。"}</div>
      )}
      <h3>
        <Fuel size={18} aria-hidden="true" />
        每次加油量 <small>升</small>
      </h3>
      <Bars items={fills} unit="L" />
      <h3>
        <CalendarRange size={18} aria-hidden="true" />
        各月行驶里程 <small>km</small>
      </h3>
      <Bars items={monthly} unit="km" />
      {events.length > 0 && (
        <>
          <h3>
            <ClipboardList size={18} aria-hidden="true" />
            加油记录
          </h3>
          <div className="fuel-events">
            {events.slice().reverse().map((e) => (
              <p key={e.at}>
                <b>{date(e.at)}</b>
                <span>{e.before_pct}% → {e.after_pct}% · 约 {e.liters_est} L</span>
                {e.distanceKm != null && <small>上次加油后 {e.distanceKm} km · {e.avgL100 != null ? e.avgL100 + " L/100km" : "油耗样本不足"}</small>}
              </p>
            ))}
          </div>
        </>
      )}
      <small>油箱容量按 {data.tankCapacityL} L 估算；加油量 = 油量百分比差 × 容量。</small>
    </section>
  );
}

function TripRecordingToggle({ enabled, reload }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  async function toggle() {
    if (busy) return;
    setBusy(true);
    setMessage("");
    const next = !enabled;
    try {
      await api("trip-recording", "POST", { enabled: next });
      await reload();
      setMessage(next ? "行程记录已开启。" : "行程记录已关闭。");
    } catch {
      setMessage("保存失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="password-form trip-recording">
      <h3>
        <Route size={18} aria-hidden="true" />
        行程记录
      </h3>
      <button
        type="button"
        className="trip-switch"
        role="switch"
        aria-label="行程记录"
        aria-checked={enabled}
        onClick={toggle}
        disabled={busy}
      >
        <span>{enabled ? "已开启" : "已关闭"}</span>
        <span className="trip-switch-track" aria-hidden="true" />
      </button>
      <small>
        {enabled
          ? "开启后的新行程会自动记录；关闭后「行程」菜单将不可点击，已有记录会保留。"
          : "未开启时不会记录新行程，「行程」菜单置灰不可点击；已有记录会保留。"}
      </small>
      {message && <small role="status">{message}</small>}
    </div>
  );
}

function TankCapacityForm({ value, reload }) {
  const [capacity, setCapacity] = useState(value ?? 90);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    setCapacity(value ?? 90);
  }, [value]);
  async function submit(e) {
    e.preventDefault();
    const n = Number(capacity);
    if (!Number.isFinite(n) || n < 30 || n > 200) {
      setMessage("请输入 30–200 L 之间的油箱容量。");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api("tank-capacity", "POST", { capacityL: n });
      await reload();
      setMessage("油箱容量已保存，油耗估算会按新容量重算。");
    } catch {
      setMessage("保存失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="password-form tank-form" onSubmit={submit}>
      <h3>
        <Fuel size={18} aria-hidden="true" />
        油箱容量
      </h3>
      <label>
        油箱容量（L）· 默认 90
        <input
          type="number"
          min={30}
          max={200}
          step={1}
          value={capacity}
          onChange={(e) => setCapacity(e.target.value)}
          required
        />
      </label>
      <button className="primary" type="submit" disabled={busy}>
        {busy ? "正在保存…" : "保存油箱容量"}
      </button>
      {message && <small role="status">{message}</small>}
      <small>用于把油量百分比换算为升，影响行程油耗和加油量估算。</small>
    </form>
  );
}
function MaintenanceForm({ data, reload }) {
  const [last, setLast] = useState(data?.lastOdoKm ?? "");
  const [interval, setInterval] = useState(data?.intervalKm ?? 10000);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    setLast(data?.lastOdoKm ?? "");
    setInterval(data?.intervalKm ?? 10000);
  }, [data?.lastOdoKm, data?.intervalKm]);
  async function submit(e) {
    e.preventDefault();
    const a = Number(last), b = Number(interval);
    if (last === "" || !Number.isFinite(a) || a < 0) {
      setMessage("请输入上次保养时的总里程。");
      return;
    }
    if (!Number.isFinite(b) || b < 1000 || b > 50000) {
      setMessage("保养间隔请输入 1000–50000 km。");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api("maintenance", "POST", { lastOdoKm: a, intervalKm: b });
      await reload();
      setMessage("保养里程已保存。");
    } catch {
      setMessage("保存失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="password-form maintenance-form" onSubmit={submit}>
      <h3>
        <Wrench size={18} aria-hidden="true" />
        保养里程
      </h3>
      {data?.currentOdoKm != null && (
        <small>当前总里程：{data.currentOdoKm.toFixed(1)} km</small>
      )}
      <label>
        上次保养时总里程（km）
        <input type="number" min={0} step={1} value={last} onChange={(e) => setLast(e.target.value)} required />
      </label>
      <label>
        保养间隔（km）
        <input type="number" min={1000} max={50000} step={500} value={interval} onChange={(e) => setInterval(e.target.value)} required />
      </label>
      {data?.currentOdoKm != null && (
        <button type="button" className="link" onClick={() => setLast(data.currentOdoKm)}>
          使用当前总里程作为上次保养里程
        </button>
      )}
      {data?.remainingKm != null && (
        <p className={"maintenance-result " + (data.due ? "low" : data.soon ? "warn" : "")}>
          {data.due ? "已超出保养里程 " : "距下次保养还差 "}
          <b>{Math.abs(data.remainingKm)} km</b>
          {data.nextOdoKm != null ? " · 下次 " + Math.round(data.nextOdoKm) + " km" : ""}
        </p>
      )}
      <button className="primary" type="submit" disabled={busy}>
        {busy ? "正在保存…" : "保存保养设置"}
      </button>
      {message && <small role="status">{message}</small>}
      <small>按当前总里程与这里填写的上次保养里程计算；只在本机页面提醒。</small>
    </form>
  );
}
const reasons = {
  connection: "采集端无法连接车况接口",
  access: "车况接口拒绝访问，请核对本地授权",
  response: "车况接口返回异常",
  invalid: "采集端未取得有效车况",
};
function App() {
  const [state, set] = useState(),
    [tab, go] = useState(0),
    [detail, show] = useState(),
    [busy, spin] = useState(false),
    [fail, error] = useState(false);
  const [clock, tick] = useState(0),
    last = useRef(0),
    dialog = useRef(null);
  async function reload(action) {
    const id = ++last.current;
    spin(true);
    try {
      if (action) await api("demo/" + action, "POST");
      const next = await api("dashboard");
      if (id === last.current) {
        set(next);
        tick(0);
        error(false);
      }
    } catch (e) {
      if (id === last.current) {
        if (e.message === "401") {
          set(null);
          show(null);
        } else error(true);
      }
    } finally {
      if (id === last.current) spin(false);
    }
  }
  async function deleteTrip(start) {
    if (!window.confirm("确认删除这条行程记录？")) return;
    try {
      await api("trip/" + start, "DELETE");
      if (detail?.start === start) show(null);
      await reload();
    } catch (e) {
      if (e.message === "404") {
        if (detail?.start === start) show(null);
        await reload();
      } else {
        window.alert("删除失败，请稍后重试。");
      }
    }
  }
  async function deleteParkingPlace(place) {
    try {
      await api("parking-place", "DELETE", { lat: place.lat, lon: place.lon });
      await reload();
    } catch {
      window.alert("删除失败，请稍后重试。");
    }
  }
  const signedIn = state !== null;
  useEffect(() => {
    reload();
    const every = setInterval(() => tick((v) => v + 1), 1000);
    let stopped = false;
    let socket;
    let retry;
    let delay = 1000;

    const connect = () => {
      if (stopped || !signedIn) return;
      const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
      socket = new WebSocket(
        scheme + "//" + window.location.host + "/api/live"
      );
      socket.onopen = () => {
        delay = 1000;
      };
      socket.onmessage = (event) => {
        let next;
        try {
          next = JSON.parse(event.data);
        } catch {
          return;
        }
        if (!next || !Array.isArray(next.history)) return;
        set(next);
        tick(0);
        error(false);
      };
      socket.onclose = (event) => {
        if (stopped) return;
        if (event.code === 4401) {
          set(null);
          show(null);
          return;
        }
        retry = setTimeout(connect, delay);
        delay = Math.min(delay * 2, 15000);
      };
    };

    if (signedIn) connect();

    const focus = () => {
      if (document.hidden) return;
      reload();
      if (signedIn && (!socket || socket.readyState > 1)) {
        clearTimeout(retry);
        connect();
      }
    };
    document.addEventListener("visibilitychange", focus);
    return () => {
      stopped = true;
      clearTimeout(retry);
      clearInterval(every);
      document.removeEventListener("visibilitychange", focus);
      if (socket && socket.readyState < 2) socket.close();
    };
  }, [signedIn]);
  useModalScrollLock(Boolean(detail));
  useEffect(() => {
    if (detail) dialog.current?.showModal();
    else dialog.current?.close();
  }, [detail]);
  useEffect(() => {
    if (state && !state.tripRecording?.enabled) {
      if (tab === 1) go(0);
      if (detail?.kind === "trip") show(null);
    }
  }, [state?.tripRecording?.enabled, tab, detail]);
  const tripEnabled = Boolean(state?.tripRecording?.enabled);
  const nav = (i) => {
    if (i === 1 && !tripEnabled) return;
    go(i);
    show(null);
    window.scrollTo(0, 0);
  };
  async function openAlerts() {
    show("alerts");
    if (unreadAlerts > 0) {
      try {
        const seen = await api("alerts/seen", "POST");
        set((prev) => (prev ? { ...prev, alertsSeenAt: seen.alertsSeenAt } : prev));
      } catch {
        // leave the badge until the next successful report
      }
    }
  }
  async function logout() {
    try {
      await api("session", "DELETE");
      set(null);
      show(null);
      go(0);
    } catch {
      error(true);
    }
  }
  if (state === null) return <Login reload={() => reload()} />;
  const row = state?.history[0];
  const unreadAlerts = (state?.alerts || []).filter(
    (a) => a.time > (state?.alertsSeenAt || 0),
  ).length;
  const alertCount = unreadAlerts;
  const relay = state?.relay;
  const contacted = !fail && relay?.lastContact && state.now + clock - relay.lastContact <= 90;
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <img width="34" src="/icon.svg" alt="大众 VW 标志" />
          <strong>云·途锐</strong>
          {state?.demo && (
            <button className="demo" onClick={() => nav(3)}>
              模拟数据
            </button>
          )}
          <div className="header-actions">
            <button
              className="header-icon"
              onClick={openAlerts}
              aria-label={`离车提醒（${alertCount}）`}
            >
              <Bell size={19} />
              {alertCount > 0 && (
                <span className="count-badge">
                  {alertCount > 99 ? "99+" : alertCount}
                </span>
              )}
            </button>
            <button
              className="header-icon"
              onClick={logout}
              aria-label="退出登录"
            >
              <LogOut size={19} />
            </button>
          </div>
        </div>
      </header>
      <main>
        {fail && (
          <div className="notice" role="alert">
            <CloudOff />
            无法连接服务，{state ? "当前为上次读取结果" : "请联网后重试"}
            <button onClick={() => reload()}>重试</button>
          </div>
        )}
        {!state && !fail && <section>正在读取车辆状态…</section>}
        {state && (
          <>
          {tab === 0 && relay?.failure && !fail && (
            <div className="notice" role="status">
              <CloudOff size={20} />
              <span>{contacted ? reasons[relay.failure.reason] : "近期未收到采集端消息"}。
                {row ? "下方为历史快照。" : "等待首次有效快照。"}</span>
            </div>
          )}
          {tab === 0 &&
            <div className="overview">
              <Status
                row={row}
                now={state.now + clock}
                parking={state.parking}
                open={show}
                stale={fail || !!relay?.failure}
                controls={state.controls}
                reload={reload}
                amap={state.amap}
                maintenance={state.maintenance}
                parkingHistory={state.parkingHistory}
                parkingMissing={state.parkingMissing}
                tripEnabled={tripEnabled}
                onDeleteParking={deleteParkingPlace}
              />
            </div>}
          {tab === 1 && tripEnabled && state.freshness === "stale" && row?.data?.parked !== true && (
            <div className="notice" role="status">
              <CloudOff size={20} />
              <span>最近一条快照是行驶中，之后没有新数据，可能离线；补传成功后会重新拼出完整行程。</span>
            </div>
          )}
          {tab === 1 && tripEnabled && (
            <Records
              items={state.trips}
              mode="trips"
              open={show}
              onDelete={deleteTrip}
            />
          )}
          {tab === 2 && <FuelAnalytics data={state.fuel} trips={state.trips} analytics={state.analytics} latest={row?.data} />}
          {tab === 3 && (
            <section className="settings-page">
              <h2>云·途锐设置</h2>
              <TripRecordingToggle enabled={tripEnabled} reload={reload} />
              {!state.demo && (
                <>
                  <TankCapacityForm value={state.fuel?.tankCapacityL} reload={reload} />
                  <MaintenanceForm data={state.maintenance} reload={reload} />
                  <PasswordForm />
                  <PasskeySettings />
                </>
              )}
              {state.demo ? (
                <>
                  <h3>
                    <Radio size={18} aria-hidden="true" />
                    切换模拟场景
                  </h3>
                  {[
                    ["drive", "模拟行驶"],
                    ["park", "模拟停车"],
                    ["window", "停车时车窗未关"],
                    ["unreachable", "模拟采集端读不到车况"],
                    ["offline", "模拟离线"],
                    ["reset", "重置模拟车库"],
                  ].map(([k, t]) => (
                    <button
                      className="record"
                      disabled={busy}
                      key={k}
                      onClick={async () => {
                        await reload(k);
                        nav(0);
                      }}
                    >
                      {t}
                      <ChevronRight />
                    </button>
                  ))}
                </>
              ) : null}
              <div className="password-form home-screen-help">
                <h3>
                  <Smartphone size={18} aria-hidden="true" />
                  添加到主屏幕
                </h3>
                <small>
                  iPhone 请在 Safari
                  分享菜单中选择“添加到主屏幕”。离线不保存私人车况。
                </small>
              </div>
            </section>
          )}
          <nav aria-label="云·途锐导航">
            {tabs.map(([Icon, t], i) => {
              const disabled = i === 1 && !tripEnabled;
              return (
                <button
                  aria-current={tab === i ? "page" : undefined}
                  key={t}
                  disabled={disabled}
                  title={disabled ? "请先在设置中开启行程记录" : undefined}
                  onClick={() => nav(i)}
                >
                  <Icon size={22} />
                  {t}
                </button>
              );
            })}
          </nav>
          <dialog ref={dialog} onCancel={() => show(null)}>
            <button
              className="close"
              aria-label="关闭"
              onClick={() => show(null)}
            >
              <X />
            </button>
            {detail === "history" ? (
              <Records mode="history" items={state.history} open={show} />
            ) : detail === "alerts" ? (
              <Records mode="alerts" items={state.alerts} />
            ) : detail?.kind === "trip" ? (
              <TripDetail trip={detail} amap={state.amap} onDelete={deleteTrip} />
            ) : (
              detail && (
                <>
                  <section>
                    <button className="link" onClick={() => show("history")}>
                      返回快照列表
                    </button>
                    <h2>{date(detail.captured)}</h2>
                    <Measures d={detail.data} />
                    <Sensors d={detail.data} />
                  </section>
                  <Telemetry d={detail.data} />
                </>
              )
            )}
          </dialog>
          </>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  // 发布新版本后，新的 Service Worker 会 skipWaiting 并接管页面；
  // 这里只重新加载一次，避免首次安装时无故刷新。
  let controlled = Boolean(navigator.serviceWorker.controller);
  let reloading = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (!controlled) {
      controlled = true;
      return;
    }
    if (reloading) return;
    reloading = true;
    window.location.reload();
  });

  const checkForUpdate = (registration) =>
    registration.update().catch(() => {});
  navigator.serviceWorker
    .register("/sw.js", { updateViaCache: "none" })
    .then((registration) => {
      checkForUpdate(registration);
      window.setInterval(() => checkForUpdate(registration), 60_000);
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden) checkForUpdate(registration);
      });
      window.addEventListener("online", () => checkForUpdate(registration));
    })
    .catch(() => {});
}

// Opt-in layout diagnostic for physical browsers (?layout=1). No effect normally.
if (new URLSearchParams(window.location.search).has("layout")) {
  let tries = 0;
  const timer = setInterval(() => {
    tries += 1;
    if (!document.querySelector("main, form.login")) {
      if (tries > 80) clearInterval(timer);
      return;
    }
    clearInterval(timer);
    setTimeout(() => {
      if (document.getElementById("layoutdiag")) return;
      const doc = document.documentElement;
      const right = () => doc.scrollWidth;
      const tryScroll = () => {
        window.scrollTo(9999, window.scrollY);
        const x = window.scrollX;
        window.scrollTo(0, window.scrollY);
        return x;
      };
      const guardedWidth = right();
      const guardedMaxX = tryScroll();
      const guard = document.createElement("style");
      guard.textContent =
        "html,body{overflow-x:visible!important;overscroll-behavior-x:auto!important}";
      document.head.appendChild(guard);
      const vw = doc.clientWidth;
      const unguardedWidth = right();
      const unguardedMaxX = tryScroll();
      const bad = [...document.querySelectorAll("body *")]
        .map((el) => ({ el, r: el.getBoundingClientRect(), cs: getComputedStyle(el) }))
        .filter(({ el, r }) =>
          r.width > 0 &&
          (r.right > vw + 0.5 || r.left < -0.5 ||
            el.scrollWidth > el.clientWidth + 1))
        .sort((a, b) => b.r.right - a.r.right)
        .slice(0, 16)
        .map(({ el, r, cs }) => {
          const cls = typeof el.className === "string" && el.className.trim()
            ? "." + el.className.trim().split(/\s+/).join(".")
            : "";
          return el.tagName.toLowerCase() + cls + " L" + Math.round(r.left) + " R" +
            Math.round(r.right) + " W" + Math.round(r.width) +
            " sw" + el.scrollWidth + " cw" + el.clientWidth +
            " box=" + cs.boxSizing + " pos=" + cs.position +
            " pad=" + cs.paddingLeft + "/" + cs.paddingRight +
            " mar=" + cs.marginLeft + "/" + cs.marginRight;
        });
      guard.remove();
      const pre = document.createElement("pre");
      pre.id = "layoutdiag";
      pre.style.cssText =
        "position:fixed;inset:0;z-index:999999;background:#fff;color:#000;" +
        "font:13px/1.5 ui-monospace,monospace;white-space:pre-wrap;" +
        "overflow:auto;padding:14px;padding-top:52px;margin:0;";
      const vv = window.visualViewport;
      const box = document.querySelector("main, form.login");
      pre.textContent =
        "布局诊断（去掉 ?layout=1 返回）\n" +
        "innerWidth " + window.innerWidth +
        " clientWidth " + doc.clientWidth +
        " dpr " + window.devicePixelRatio + "\n" +
        (vv ? "visualViewport width " + vv.width + " scale " + vv.scale +
          " offsetLeft " + vv.offsetLeft + " height " + vv.height + "\n" : "") +
        (box ? "layout box " + box.tagName + " width " + Math.round(box.getBoundingClientRect().width) +
          " left " + Math.round(box.getBoundingClientRect().left) + "\n" : "") +
        "guarded: scrollWidth " + guardedWidth + " maxScrollX " + guardedMaxX + "\n" +
        "temporarily unguarded: scrollWidth " + unguardedWidth +
        " maxScrollX " + unguardedMaxX + "\n" +
        "overflowX " + getComputedStyle(doc).overflowX +
        " bodyOverflowX " + getComputedStyle(document.body).overflowX + "\n\n" +
        (bad.join("\n") || "(no element extends beyond viewport)");
      document.body.appendChild(pre);
    }, 80);
  }, 250);
}
