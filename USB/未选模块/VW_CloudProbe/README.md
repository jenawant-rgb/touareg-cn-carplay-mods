# 云·途锐（VW_CloudProbe 上传模块）

这是“云·途锐”的只读上传模块（内部名仍为 VW_CloudProbe）。它不安装 HUD、仪表、全屏 CarPlay
或任何控制功能。当前经 `VW_VoiceClimate` 的 `127.0.0.1:6001/snapshot` 取快照。

双数据源与安装依赖设计见 `docs/10-云·途锐.md`：完整模式复用现有 HUD/cluster 遥测，
只装云·途锐时由轻量只读采集补齐。

- 每次开机由 ModKit Persist 启动一个常驻的内存进程；
- 每 30 秒读取本机只读快照，并 POST 到云端 `/api/probe/snapshot`；
- 每组都发送心跳 `/api/probe/heartbeat`（序号、单调开机秒数、本地时间、结果）；
- 不写闪存、不碰启动入口、不改变休眠或电源策略、不控制车辆；
- 上传字段由云端 `Snapshot.clean()` 白名单处理，不保存 VIN、位置或口令；
- 配置文件 `probe.conf` 含设备写入凭据，权限 600，请勿公开或整个 U 盘外传。

`Update/install.sh` 将二进制与配置写入 `/mnt/app/eso/bin/apps/cloudprobe/`，
`Persist/install.sh` 开机拉起，`Update/uninstall.sh` 仅清理本模块目录。

第一版为了在无 TLS 客户端的 QNX 6.6 上先验证链路，走 nginx 的临时
HTTP `/api/probe/` 前缀（仅该两条写接口，仍需 `DEVICE_KEY`）；验证完成后
可以关闭该前缀并升级为 HTTPS。
