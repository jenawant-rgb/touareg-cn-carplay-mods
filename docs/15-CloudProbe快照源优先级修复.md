# CloudProbe 快照源优先级修复：VoiceClimate 安装后门窗/GPS 丢失（2026-12-26）

- 安装 SIRI / 家庭控车（VW_VoiceClimate，99）后，本机 `:6001 /snapshot` 可用。
  CloudProbe 原逻辑先取 HTTP `/snapshot`，成功就不再读 CloudSense 文件。
- 实测 VoiceClimate `/snapshot` 顶层 `airOpeningsKnown=false`、`trunkKnown=false`，
  且没有顶层 GPS `position`（只有 `sound.position` 音量位置）；server 的 Snapshot.clean
  因 air/trunk flags=false 把门窗设为 null，位置也没有上传，所以截图全部 —、停车位置停在旧值。
- 同时 /tmp/cloudsense_snapshot.json 有正确的 airOpeningsKnown=true、trunkKnown=true 和 position。
- 修复 `src/cloudprobe/cloudprobe.c::fetch_local_snapshot`：优先读取配置的 CloudSense 文件，
  文件缺失/不可用时再回退 VoiceClimate HTTP `/snapshot`（完整模式）。两源并存也能工作。
- 重新生成 `USB/未选模块/VW_CloudProbe/Update/cloudprobe` 并通过 QNX ABI 检查；
  在车机备份旧 binary 后替换重启。15:45:11 起新快照恢复 doors/windows/roof/trunk=false、position=有效坐标，
  server parkingMissing=None。
- 门锁 locked 仍为未知（lockKnown=false），所以“门锁 —”是正常待验证，不是这次回归。
