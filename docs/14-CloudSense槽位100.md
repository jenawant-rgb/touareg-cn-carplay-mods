# CloudSense 迁到自由 OSGi 槽位 100（2026-12-26）

- 目标：让 VW_CloudSense 与 HUD 共存。HUD 的 VW_HUD_2_ClusterNav 固定占 97（VWClusterNav），
  旧 CloudSense 也占 97（VWCloudSense），VW_HUD_2 安装会因 CONFLICT 中止。
- 实车 bundles.properties 当前: `Bundle.Startup.Lateload = 61,62,95,97`，97=VWCloudSense；
  100 未被占用（101=ESOOnlineJXELoader，原厂 ID）。选择 **100**。
- 修改 `USB/未选模块/VW_CloudSense/Update/{install,uninstall}.sh`：BID 97→100；
  install 检测到 slot97 恰为旧 VWCloudSense 时把 97 从 Lateload/Name/Activator 中清掉并注册100；
  只有 Name.97=VWClusterNav 时仍不动 97。uninstall 同时清理旧97注册（仅精确匹配旧 CloudSense）。
- HUD 安装脚本按 `bid=97` 处理，会保留未知 100 槽位。因此两模块可在独立槽位并存。
- 注意：HUD 的 Dash 遥测在检测到 wifi_dev 时仍会订阅，CloudSense 也订阅少量 DSI；两套只读读取可能重复，但不是槽位冲突。
  如果未来要避免重复订阅，可在确认 HUD 稳定后让云端改从 HUD 遥测取值（尚未实车验证）。
- 已计划在实车用新 install.sh 迁移（先移除97再注册100），重启验证云数据继续正常。
