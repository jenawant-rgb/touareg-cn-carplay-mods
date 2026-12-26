# CloudProbe 时钟与离线队列修复（2026-12-26 上午）

## 现象

- 12-26 09:58 安装带 SD 队列的 CloudProbe 后，心跳恢复但云端快照一直停在 09:52:31。
- Heartbeat 的 `sent` 字段等于 `uptime`（43、44、...），说明车机没有 RTC 校时，
  `snapshot.ts` 只是从 1970 起的开机秒数（例如 311834）。
- `/api/probe/snapshots` 只用 captured 原时间来校验 3 天窗口；这些“1970 秒数”被 server
  rejected，接口仍返回 200 且带 `accepted=0`。CloudProbe 只看 2xx 就把文件删了 → 无最新快照。

## 云端临时兼容（已上线）

- `probe_snapshots`: 如果整批 captured 都小于 30 天（明显 boot-relative，而不是真实 1970 时间戳），
  以 `shift=now-max(raw_caps)` 平移整批 → 最新一条=现在，保留相对间隔。
- 真正 4 天前的 captured 仍 rejected（已有测试覆盖）。正常可信时间不受影响。
- 10:02:59 起恢复 accepted=1，最新快照继续更新；这只当作旧客户端兼容，相对跨重启时间不好。

## CloudProbe 客户端修正（已构建，待实车装）

- 心跳响应本来有 `now`（server epoch）。新增 response_server_now() 解析，`clock_offset = server_now - now`。
- 新快照入队前：若 snapshot.ts 与 server_now 差 >3天，则用 `ts_sec + clock_offset`。
- spool_flush：对旧 raw 队列中的 captured 做同样校准，按校准后的 captured 排序后批量发送（保持跨 boot 的顺序）；
  已有外部存储自动选择（/fs/sda0 .../cloudprobe_spool，否则 /tmp 平铺）不变。
- 首次 heartbeat 的 detail 设为 `spool=<实际目录>`（<=40 字符），可通过 `/api/probe/heartbeats` 确认选了 SD 还是 /tmp。
- 仍需下一次装 U盘后观察：第一跳 detail 出现 spool=/fs/sda0/... 即 SD 生效；跨重启记录也应带正确时间。

## 10:21 安装后仍无上报：ts 被二次×1000

- 10:21 新时钟版重启。heartbeat 恢复，但 10:21–10:24 没新快照。
- 根因：CloudSense 的 `ts` 是毫秒（未校时时例如 43123），旧 `snapshot_ts_ms` 里
  `if (v < 1e11) v *= 1000` 把它当“秒”再次×1000 → 43123000。加完 server clock_offset 后
  得到 `server_now + 999*uptime`（未来几十小时），被 server 的 >now+5 拒绝。2xx accepted=0 仍删文件。
- 修：`snapshot_ts_ms` 永远按毫秒（CloudSense 契约就是 System.currentTimeMillis），删掉秒转换启发式。
- 过渡：云端对于整批 min(captured)>now+5 的旧校准版数据也临时 `shift=now-max(captured)` 拉回现在，
  已使 10:24:01 起恢复；客户端修好后会传正常时间，server fallback 不再触发。
- 仍需再装 U盘 的 CloudProbe；首次 detail spool=... 仍待验证。

## 10:24 后补充：detail 每次带 spool 路径

- 10:21 首条心跳 `detail=pending`：第一次网络请求失败后，原本只放在初始 detail 里的 spool 路径丢了。
- 改为**每次** heartbeat 的 detail 都拼成 `<状态>;spool=<spool_dir>`，截断在 server 的 40 字符上限内。
  现在查最新 heartbeat 就能知道 SD 是否生效（如 `ok;spool=/fs/sda0/cloudprobe_spool` 或 `.../tmp`）。
