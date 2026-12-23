import React, { useState } from "react";

function localTime(seconds) {
  const d = new Date(seconds * 1000);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString().slice(0, 19);
}

const labels = {
  doorsOpen: "车门", windowsOpen: "车窗", roofOpen: "天窗",
  trunkOpen: "后备箱", locked: "门锁", fuelPct: "油量",
};

export default function Observation({ demo, now, api }) {
  const [values, setValues] = useState(() => ({
    stopped: demo ? localTime(now - 1800) : "",
    locked: demo ? localTime(now - 1500) : "",
    end: localTime(now),
  }));
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function analyze(e) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setResult(null);
    const period = Object.fromEntries(Object.entries(values)
      .map(([key, t]) => [key, Math.floor(new Date(t).getTime() / 1000)]));
    try {
      setResult(await api("observation", "POST", period));
    } catch (err) {
      setError(err.message === "422" ?
        "请按熄火、锁车、结束的顺序选择过去 30 天内的时间，跨度不超过 24 小时。" :
        err.message === "401" ? "请重新登录后分析" : "无法获取记录，请检查连接后重试");
    } finally {
      setBusy(false);
    }
  }

  return <details className="sources observation">
    <summary>锁车后上报分析{demo && " · 模拟"}</summary>
    <small>按手机本地时间填写，结束时间选在再次开门前。只查询已有快照，不唤醒车辆。</small>
    <form onSubmit={analyze}>
      {Object.entries({stopped: "熄火", locked: "锁车", end: "观察结束"}).map(([key, name]) =>
        <label key={key}>{name}
          <input type="datetime-local" step="1" required value={values[key]}
            disabled={busy} onChange={e => {
              setValues({...values, [key]: e.target.value});
              setResult(null);
              setError("");
            }}/>
        </label>)}
      <button className="primary" disabled={busy}>{busy ? "查询中…" : "分析已上报的快照"}</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {result && <div role="status">
      <h3>{result.captured ? "锁车后采集 " + result.captured + " 条" : "未见锁车后采集的快照"}</h3>
      <p>熄火至锁车前采集<b>{result.beforeLock} 条</b></p>
      <p>锁车同秒，不计入前后<b>{result.sameSecond} 条</b></p>
      <p>采集端报告读取失败<b>{result.failedAttempts ?? "—"} 次</b></p>
      <p>锁车后云端收到快照<b>{result.received} 条</b></p>
      <p>其中锁车前或同秒采集<b>{result.preLockDelivered} 条</b></p>
      {result.captured > 0 && <>
        <p>观察结束后才送达<b>{result.deliveredAfterEnd} 条</b></p>
        <p>最后采集<b>{localTime(result.last).replace("T", " ")}</b></p>
        {result.maxGap != null && <p>最长采集间隔<b>{result.maxGap} 秒</b></p>}
        <table>
          <thead><tr><th>锁车后</th><th>有效读数</th><th>连续变化</th></tr></thead>
          <tbody>{Object.entries(labels).map(([key, label]) =>
            <tr key={key}><th>{label}</th><td>{result.valid[key]} 条</td>
              <td>{!result.comparisons[key] ? "—" : result.changes[key] + " 次"}</td></tr>)}</tbody>
        </table>
      </>}
      <small>只比较相邻且间隔不超过 90 秒的有效读数。采集时间来自采集端，无法据此确定传感器刷新或整车休眠时间。</small>
    </div>}
  </details>;
}
