# CloudSense 状态采样与低功耗（2026-12-26 10:47）

- 10:36 解锁/开门后：10:36:21 doorsOpen=true, locked=true；10:36:50、10:37:20 仍为 true。
  第一次 10:37 截图正是慢采样里的旧快照。
- 10:38 车机重启：heartbeat seq 从 11 重置为 1，uptime=35。10:38:29/59 快照 windows/roof 等未知
  → 服务尚未回齐；AirconPureAir 的来源要求三项都 known 时 server 会统一置 null，不是车门真的 unknown。
- 改进：
  - DsiAllVoProbe 记录 `lastDoorMask`（doorStateDriver/CoDriver/RearDriver/RearCoDriver），mask 变化即 noteActivityWake；
    DSICarComfort 的 DoorLocking/Sunroof 回调、DSICarAirCondition.updateAirconPureAirExtended、锁车/Clamp 均触发 wake。
  - noteActivityWake 设 activityUntil=now+60s；Activator 在 lowPower 时 waitForActiveGear(epoch, lowPowerWaitMs(30000))：
    活动窗口内5秒、平时30秒；boot 后 startPersistentProbe 设 120秒 warm-up，加速 DSI 状态回齐。
  - 前端说明改为“行车约5秒，停车通常约30秒，解锁/门窗动作会即时触发采集”。
- 仍需实车验证：下次装新 VWCloudSense.jar 后，解锁/锁车后应迅速出现新快照，不会再拿 30 秒前状态。

## 实车 12:14 第二次安装后校正

- 首次 3435365 把 DSICarComfort(DoorLocking/Sunroof) 与 AirCondition.updateAirconPureAirExtended 的**所有合法回调**都无条件设为活动，结果 warm-up 过后仍持续5s（心跳 uptime 109..143 都是5~6s，直到164才变 ~25s）。
- 改成只保留：锁车/Clamp、门位掩码变化、非P/N换挡触发活动窗口；DSICarComfort/Aircon 不再无条件唤醒。
- 12:14 重新装 41369B jar 并软重启。boot后 12:14:56 uptime42 起5s warm-up；12:16:58 uptime165 → 12:17:24 uptime190（约26s），说明活动窗口结束后已回30s idle。
- 重启后门/窗/屋顶/后备箱状态均 known=false；位置恢复。首次5s阶段持续约2分钟。

## 15s 驻车空闲采样 + 刚停车 3 分钟 5s 窗口（2026-12-26 15:56）

- 按车主反馈，把 P/N 平稳驻车的空闲等待从 30000ms 调到 15000ms。
- 新增 `PARK_FAST_WINDOW_MS=180000`：`noteGearMode` 记录上一挡位，发生 行驶挡(D/R 等)→P/N 时把 activityUntil 设为 now+3min（仍走 5s），3 分钟后回 15s。
  开机就在 P、或解锁/门窗/锁车事件仍走原来的 120s warm-up / 60s activity 窗口，不另延长。
- 重新构建 VWCloudSense.jar（14 classes，class 48.0，J9 PASS），通过 SSH 替换 100 槽位 jar 后软重启。
  15:51:50 boot seq0 uptime40；15:53:39 seq17 uptime150→15:53:55 seq18 uptime166→15:54:11 seq19 uptime181，间隔约16s；
  120s warm-up 后已回到新的 15s idle（此前为30s）。D/R→P 的3分钟5秒窗口待下次行驶后切P实车确认。
- 前端文案已改为“5–15 秒”和“停车通常约15秒（刚停车3分钟内约5秒）”，并部署云端 web。
- 本轮重启还验证了 HUD2 Persist：`t=0 hook could not open state file -> slay dio_manager` 自动命中，重连后
  `/tmp/cluster_cp.state` 598B、vwcn.log 有 `state session=true route=1`，即无需 SSH 手工已自动恢复 HUD。
