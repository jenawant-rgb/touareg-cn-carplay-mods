# VW_CloudSense（云·途锐轻量只读采集）

当前状态：**已通过真 U 盘/实车轻量模式验证（2026-12-24）**。只能与“云·途锐”上传器一起用于轻量模式。
使用 OSGi 槽位 **100**（2026-12-26 起；旧版为 97）。100 在原车 bundles.properties 中为空，可与 97 槽位的 `VW_HUD_2_ClusterNav`/HUD 共存；旧版 97 的 VWCloudSense 注册会被新安装脚本自动迁移。

`Update/VWCloudSense.jar` 由 `src/cloudsense/build.sh` 产出：每 30 秒做一次只读 DSI
体检（临时订阅，查完释放），将结果映射为 `/tmp/cloudsense_snapshot.json` 统一快照。
需要 `VW_CloudProbe` 的 `local_snapshot_file=/tmp/cloudsense_snapshot.json` 回退读取。

bundle 97 注册和 jar 加载已实车验证；后续替换临时全量体检为长期低开销订阅。
