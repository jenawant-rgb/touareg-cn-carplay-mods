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
