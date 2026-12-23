import Observation from "./Observation.jsx";
import React, { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  CarFront,
  Route,
  Bell,
  Settings2,
  RefreshCw,
  MapPin,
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
} from "lucide-react";
import "./style.css";

const tabs = [
  [CarFront, "车况"],
  [Route, "行程"],
  [Bell, "提醒"],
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
const age = (s) =>
  s < 60
    ? "刚刚"
    : s < 3600
      ? Math.floor(s / 60) + " 分钟前"
      : s < 86400
        ? Math.floor(s / 3600) + " 小时前"
        : Math.floor(s / 86400) + " 天前";
const directions = (p) =>
  "https://maps.apple.com/?ll=" +
  p.lat +
  "," +
  p.lon +
  "&q=" +
  encodeURIComponent(p.label || "停车位置");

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
function Parking({ row }) {
  if (!row)
    return (
      <section>
        <h3>
          <MapPin />
          停车位置
        </h3>
        <small>暂无已授权的停车坐标</small>
      </section>
    );
  const p = row.data.position;
  return (
    <a
      className="card parking"
      href={directions(p)}
      target="_blank"
      rel="noreferrer"
    >
      <span className="symbol">
        <MapPin />
      </span>
      <div>
        <small>最后停车 · {date(row.captured)}</small>
        <strong>
          {p.label || p.lat.toFixed(4) + " , " + p.lon.toFixed(4)}
        </strong>
      </div>
      <ArrowUpRight />
    </a>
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

function Status({ row, now, parking, open, stale, controls, reload }) {
  const d = row?.data ?? EMPTY,
    captured = row?.captured ?? null,
    delta = captured == null ? null : now - captured,
    recent = delta != null && delta <= 90 && !stale;
  const left = Object.keys(sensors).filter(
    (k) => k !== "locked" && d[k] === true,
  );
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
        <div className="fuel">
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
        <Parking row={parking} />
        <Telemetry d={d} />
      </div>
    </>
  );
}
function Records({ items, open, mode }) {
  const title =
    mode === "history"
      ? "历史快照"
      : mode === "trips"
        ? "行程记录"
        : "离车提醒";
  return (
    <section>
      <h2>{title}</h2>
      <small>
        {mode === "history"
          ? "最近 60 次采集 · 点击查看详情"
          : mode === "trips"
            ? "按连续移动与停车读数估算，数据中断可能漏记。"
            : "仅记录采集时已停车且门窗未关的事件。"}
      </small>
      {!items.length && <div className="empty">暂无记录</div>}
      {items.map((r) =>
        mode === "trips" ? (
          <div className="record" key={r.start}>
            <span className="symbol">
              <Route />
            </span>
            <div>
              <strong>
                {date(r.start)} — {date(r.end).slice(-5)}
              </strong>
              <small>
                {Math.ceil((r.end - r.start) / 60)} 分钟 ·{" "}
                {r.position?.label || "未提供位置"}
              </small>
            </div>
            <b>{r.km} km</b>
          </div>
        ) : mode === "alerts" ? (
          <div className="record" key={r.time}>
            <span className="symbol warning">
              <TriangleAlert />
            </span>
            <div>
              <strong>
                {r.fields.map((k) => sensors[k][0]).join("、")}未关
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
function Login({ reload }) {
  const [err, setErr] = useState(false);
  return (
    <form
      className="card login"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await api("session", "POST", { key: e.target.elements.secret.value });
          reload();
        } catch {
          setErr(true);
        }
      }}
    >
      <img src="/icon.svg" width="46" />
      <h2>登录云·途锐</h2>
      <label>
        车主访问密钥
        <input
          name="secret"
          type="password"
          required
          autoComplete="current-password"
        />
      </label>
      {err && <p role="alert">无法登录，请检查访问密钥和连接。</p>}
      <button className="primary">进入云·途锐</button>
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
  useEffect(() => {
    reload();
    const timer = setInterval(() => {
      if (!document.hidden) reload();
    }, 30000);
    const every = setInterval(() => tick((v) => v + 1), 1000);
    const focus = () => {
      if (!document.hidden) reload();
    };
    document.addEventListener("visibilitychange", focus);
    return () => {
      clearInterval(timer);
      clearInterval(every);
      document.removeEventListener("visibilitychange", focus);
    };
  }, []);
  useEffect(() => {
    if (detail) dialog.current?.showModal();
    else dialog.current?.close();
  }, [detail]);
  const nav = (i) => {
    go(i);
    show(null);
    window.scrollTo(0, 0);
  };
  if (state === null) return <Login reload={() => reload()} />;
  const row = state?.history[0];
  const relay = state?.relay;
  const contacted = !fail && relay?.lastContact && state.now + clock - relay.lastContact <= 90;
  return (
    <main>
      <header>
        <img width="34" src="/icon.svg" alt="大众 VW 标志" />
        <strong>云·途锐</strong>
        {state?.demo && (
          <button className="demo" onClick={() => nav(3)}>
            模拟数据
          </button>
        )}
        <button
          className="refresh"
          disabled={busy}
          onClick={() => reload()}
          aria-label="刷新车况"
        >
          <RefreshCw size={19} className={busy ? "spin" : ""} />
        </button>
      </header>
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
              />
            </div>}
          {tab === 1 && <Records items={state.trips} mode="trips" />}
          {tab === 2 && <Records items={state.alerts} mode="alerts" />}
          {tab === 3 && (
            <section>
              <h2>云·途锐设置</h2>
              <p>
                数据来源 <b>{state.demo ? "本机模拟车辆" : "私有车辆采集端"}</b>
              </p>
              <p>
                最近收到车况 <b>{relay?.lastSnapshot ? date(relay.lastSnapshot) : "尚未接收"}</b>
              </p>
              <p>采集端消息 <b>{fail ? "暂无法查询" : contacted ? "90 秒内收到" : "近期未收到"}</b></p>
              {relay?.failure && <p>{reasons[relay.failure.reason]} <b>{date(relay.failure.received)}</b></p>}
              <p>
                最新采集 <b>{row ? date(row.captured) : "暂无数据"}</b>
              </p>
              <small>
                每 30 秒查询云端。超过 90
                秒无新数据标为离线，刷新不会唤醒车辆。门锁需要独立读数。
              </small>
              <Observation demo={state.demo} now={state.now} api={api} />
              <Sources row={row} />
              {state.demo ? (
                <>
                  <h3>
                    <Radio />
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
              ) : (
                <button
                  className="record"
                  onClick={async () => {
                    try {
                      await api("session", "DELETE");
                      set(null);
                      nav(0);
                    } catch {
                      error(true);
                    }
                  }}
                >
                  <LogOut />
                  退出登录
                </button>
              )}
              <h3>添加到主屏幕</h3>
              <small>
                iPhone 请在 Safari
                分享菜单中选择“添加到主屏幕”。离线不保存私人车况。
              </small>
            </section>
          )}
          <nav aria-label="云·途锐导航">
            {tabs.map(([Icon, t], i) => (
              <button
                aria-current={tab === i ? "page" : undefined}
                key={t}
                onClick={() => nav(i)}
              >
                <Icon size={22} />
                {t}
              </button>
            ))}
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
  );
}
createRoot(document.getElementById("root")).render(<App />);
if (import.meta.env.PROD && "serviceWorker" in navigator)
  navigator.serviceWorker.register("/sw.js");
