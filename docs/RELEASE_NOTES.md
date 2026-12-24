# 版本说明（发布时自动取对应版本的一节作为 Release 说明）

## v25.5.0

### 车主速览

- **本次主打：新增「云·途锐」私人车况云端**：用手机浏览器打开你自己的云端（可「添加到主屏幕」像 App 一样用），随时看预计续航、剩余油量、累计里程、四轮胎压、车内 / 车外 / 机油温度、车门 / 车窗 / 天窗 / 后备箱 / 门锁，以及停车位置和最近停车地点。只读车况，不控车、不阻止休眠。
- **行程、用车分析和提醒也一起有**：每次行程的轨迹、起终点、均速 / 最高车速、油量续航变化、温度、胎压与驾驶画像；本周里程 / 油耗、近 7 个有记录日里程、加油统计、胎压多日趋势与慢漏气提示、保养里程提醒，以及低油量 / 低胎压 / 忘关门窗的应用内提醒。
- **配置器新增「④ 云·途锐」页**：选装云·途锐后填 HTTPS 云端地址和设备密钥（DEVICE_KEY）即可保存，自动生成车机上传配置。只装它自动启用内置轻量只读采集，不依赖 HUD、仪表或 CarPlay；同时装仪表地图 / HUD 时按原互斥规则切换采集源（完整模式尚待实车复测）。
- **完整云端也一起开源**：Docker Compose 私有部署、可添加到主屏幕的 PWA、WebSocket 实时刷新、密码与 Face ID 登录；没有真车可本地 `DEMO=1` 用模拟数据体验。云端服务和密钥由你自己部署保管。
- **怎么升级**：首次安装或要更新电脑工具、安装脚本、皮肤模板，下载 **`touareg-cn-carplay-mods-v25.5.0.zip`**；已装新版控制台的车友见下方。本版只在当前仓库 `jenawant-rgb/touareg-cn-carplay-mods` 发布；云·途锐需要先按 `cloud/README.md` 部署自己的云端服务。

<details>
<summary>云·途锐怎么配、选包与升级、已知限制、验证记录</summary>

### 下载和安装

- **完整包** `touareg-cn-carplay-mods-v25.5.0.zip`：首次安装，或更新「改装设置」、安装脚本、皮肤模板。全部解压到空白 FAT32 U 盘根目录，运行「改装设置」保存并自检后再插车。
- **兼容包 / 扩展包**：仓库配置了 OTA 签名密钥时，本页还会提供 `touareg-ota-v25.5.0.tar` 与 `touareg-ota-plus-v25.5.0.tar`；下载后请核对 `SHA256SUMS.txt`。本版只在当前仓库发布，原上游的 CNB 镜像和车机内置在线更新源不会出现本版。
- **升级方式**：首次安装或增删模块请用完整包。已装新版控制台且本页提供签名 OTA 的，可在手机「设置 → 软件更新」在线升级或手动上传对应 `.tar`，停车后重启；老版本先上传兼容包（完整装过 Siri / 家庭控车的再用扩展包）。

### 云·途锐（本次新增）

- 配置器新增 **「④ 云·途锐」** 页，只在选装「云·途锐」时可用。填写 **HTTPS 云端地址** 和 **DEVICE_KEY**（部署云端时服务器 `.env` 里的设备写入密钥，不是车主登录密码），保存后自动生成 `VW_CloudProbe/Update/probe.conf`。
- 只装云·途锐时自动启用 `VW_CloudSense` 轻量只读采集，不装 HUD、仪表或 CarPlay 也能用。同时装仪表地图 / HUD 时按互斥规则不再装轻量采集（该完整模式未在实车复测）。
- 云端包含：车况首页（续航 / 油量 / 里程 / 四轮胎压 / 车内外与机油温度 / 门窗天窗后备箱门锁 / 停车位置）、最近停车地点、行程历史与详情（轨迹 / 起终点 / 驾驶画像）、用车分析（本周里程 / 油耗 / 加油统计 / 胎压多日趋势与慢漏气提示）、保养里程提醒与应用内提醒。
- 云端页面的车况和提醒都是只读；不控车、不阻止休眠、不上传 VIN / 语音 / 车机口令。位置仅取车机 GNSS，不读手机定位；未知字段显示「—」。
- 云端服务端含完整源码与 Docker Compose 部署（`cloud/README.md`），可本地 `DEMO=1` 模拟体验；演示里的「模拟车控」不连接实车，实车部署没有车控。
- 上传端行车约 5 秒、停车约 30 秒一次，数据来自快照而非连续实时；油耗 / 续航 / 驾驶画像为估算；12V 电压为试采字段；停车后能否继续上报取决于原厂供电窗口。

### 本版改动明细

- 配置器新增「④ 云·途锐」页、前后端校验、`state.cloud` 回填、保存时生成 `probe.conf`；未配置或配置无效时阻止保存 / 刷机。
- `probe.conf` 写入 `cloud_host` / `cloud_port` / `use_tls` / `run_uid` / `token` / `interval` / `local_snapshot_file` / `bind_interface`；`probe.conf` 已加入 `.gitignore`，发布构建不允许把私密配置打进 ZIP。
- 配置器会校验 `cloudprobe`、`VWCloudSense.jar` 与 `VW_CloudProbe/Persist/install.sh` 是否完整；CLI 会自动补齐 `cloudsense`。
- 版本标记更新到 v25.5.0：`touareg_netd`、`cl_render`、`cl_probe.so`、`clusterd`、`carlife_probe.so`、`VWClusterNav_v6.jar`、`VWPopupFilter.jar`、`web_ui_data.h` 和配置器。
- 中 / 英 / 德 README 突出云·途锐并补齐配置器入口；`cloud/README.md`、`docs/10` 增加配置器云端配置说明。
- 仓库 fork 发布：release workflow 跳过上游 CNB 同步；无 OTA 签名密钥时只发布完整 U 盘包（依赖可复现构建与发布说明核对）。

### 自动化门禁验证

- 本地 `CC=gcc sh tools/tests/pre_release_check.sh` 通过：Go `vet` + `-race` 单测、6 套 C ASan+UBSan 单测 + `vw_homekit` HAP 26/26 场景、cppcheck 12 个 C 文件、52 项遥测三端对齐 / `VERSION=v25.5.0` / `web_ui_data.h` 逐字节 SHA-256 / DOM ID / USB 脚本与仓库清洁、QNX ARMv7 ABI 8/8、QNX Shell 51/51、J9 `48.0` 4 个 JAR、`VWVoiceClimate` Java E2E 484 项、`shop-recovery` 16 场景。
- 新增 / 调整的配置器 Go 测试：`TestNormalizeCloudURL`、`TestNormalizeDeviceKey`、`TestCloudConfigRequiredForInstall`、`TestCloudConfigWrittenToProbeConf`、`TestCloudChoiceModes`。

</details>

## v25.4.3

### 车主速览

- **根治车不熄火下车再上车，无线 CarPlay 反复卡「未解锁」连不上**：开着车机自带移动热点时，原厂程序容易误认热点网卡并直接放弃连接；现已在底层过滤原车热点干扰，不关热点、不影响手机控制台与乘客上网也能顺畅重连。
- **修好停车怠速 8080 偶发「车速未知 · 设置只读」反复锁死（`#44`/`#53`）**：修正原车 P 挡静止时高频车速静默超过 2 秒以及 GPS 授时跳变误判失速的问题，挂 P 挡停稳后不再来回闪「车速未知」，一挂出 P 挡立刻恢复 2 秒严格行车锁。
- **修好冷启无流待机皮肤不显屏（含连发空列表场景），补齐黑胶/双主题歌词副行（`#32`/`#56`）**：车机刚通电原车地图还没就绪时，待机皮肤会在 60 秒冷启窗口内扛住原厂连续空屏抖动并在地图上线后自动补顶（仍保留手动切原车让权）；Ultra 双主题与黑胶皮肤在滚动歌词时，副行自动切为「歌名 — 歌手」并兼容时长小抖动。
- **新增有线 CarLife 零二次硬解仪表投屏（实车验证通过，默认关闭）**：基于 Tegra K1 硬件 VIC 直贴仪表 58 号窗，帧率稳守最跟手的 **20 fps**、默认**居中黄金框（`300,154 · 1320×485`）**零裁切对齐原厂两侧仪表；手机 8080 设置页直接提供开关与 6 档尺寸热切（依赖 `VWClusterNav_v6.jar`，投屏活跃时自动退让透明信息框/待机皮肤，断连后自动恢复）。
- **手机控制台新增多项实用功能**：控车页新增极简**「我保养了」保养倒计时卡片**（直接复用原车「累计」数据算出 200 小时 & 10,000 km 倒计时，无后台计时、车机零存盘，支持驻车一键清零原车「累计」），并补齐**主/副驾座椅按摩 5 种模式 × 3 档力度**快捷按钮（无按摩车型自动隐藏）；设置页直接开放「方向盘上下键改缩放 CarPlay 地图」与「手动切皮肤跳过越野仪表」在线开关，免再插电脑 U 盘；同步开放免 SSH 外部导航推送接口（原车与 CarPlay 导航保持最高优先让权）。
- **实车验证与已知问题**：P 挡怠速与通电未打火 8080 车速锁定、有线 CarLife 仪表投屏核心链路、冷启恢复 `[58,33]` 与无按摩硬件识别已实车验证；无线 CarPlay 热点防误报（带手机走远重连）、8080「我保养了」点击清零、新开关交互及歌词副行待车友实测反馈。**已知问题**：偶发整屏 0.1 秒瞬闪仍在定位共用显示合成底座，本版未改渲染底层。
- **怎么升级**：已装新版控制台的车友，在手机「设置 → 软件更新」直接在线升级并停车重启；旧版控制台请先手动上传**兼容包**（重启后再用**扩展包**补齐控车）；首次安装或更新电脑工具与 CarLife 下载**完整包**。

<details>
<summary>选包、全量修复与功能明细、门禁验证说明</summary>

### 下载和安装

请用本页附件或[备用镜像](https://cnb.cool/a78c7/touareg-cn-carplay-mods/-/releases)，核对同版本 `SHA256SUMS.txt` 中的摘要。不要选 GitHub 的 Source code。操作前备份原版本和配置，停稳挂 P 挡并保持供电稳定。

- **完整包** `touareg-cn-carplay-mods-v25.4.3.zip` 用于首次安装，或更新皮肤模板、安装脚本和电脑工具。全部解压到空白 FAT32 U 盘根目录，在电脑上运行「改装设置」保存并自检通过后再插车。
- **兼容包** `touareg-ota-v25.4.3.tar` 含六项，只更新已装的仪表、导航、控制台及弹窗相关程序。
- **扩展包** `touareg-ota-plus-v25.4.3.tar` 含八项，供新版控制台且已完整安装 Siri、家庭控车的车辆使用。

### 本版修复与增强明细

- **无线 CarPlay `bcm1` 竞态假报「未解锁」根治（`src/cluster-probe/cl_bonjour_filter.h` + `cl_probe.c`）**：
  - 在 `cl_probe.so` 中拦截 `DNSServiceBrowse` / `DNSServiceRefDeallocate`（仅针对 `_carplay-ctrl` 控制服务浏览），在回调包装层屏蔽原车移动热点 `bcm1`（`10.173.189.1`）的正常事件，放行无线 CarPlay `bcm0`、有线 CarPlay `carplay*`/`ncm*` 与错误恢复事件（`errorCode != 0`）；
  - 彻底阻断 `libairplay` `BonjourDevice_MergeInfo` 将 `bcm1` 覆盖至 `services[0]` 导致原厂 `dio_manager` 校验 `ifname == "bcm0"` 失败弃连并误报 `FAILED_DEVICE_LOCKED`；保留 `safe_mode` 旁路与 `/mnt/app/eso/bin/apps/cluster/bcm1_filter_off` 应急开关，日志不记录设备名，零影响 8080 控制台、HomeKit 或原车移动热点本身。
- **停车怠速 8080 偶发「车速未知 · 设置只读」反复锁死修复（`#44`/`#53`，`src/hud-java/vwcn/Dash.java` + `src/touareg_netd/touareg_netd.c`）**：
  - 移除 `Dash.freshSpeed()` 中违背 `MonoTick` 原则的墙钟（`System.currentTimeMillis()`）硬否决，杜绝 GPS/NTP 跳变或回拨误杀车速；
  - 实行分层有效期：`TurnAssist360`（`currentSpeed()`）与所有非 P 挡/行车态维持严格 2s 过期；仅在已确认挂 P 挡（`gm=1`）且表显/真速/四轮速全为 0 且订阅正常时允许遥测保持 `0.0`，一旦切出 P 挡、轮速起动或 `valid!=1` 立即切回严格锁定（并由 SHM 5s 单调时钟兜底）；新增 60s 限频掉速原因诊断日志（`reason=ttl|valid|state`）；
  - `touareg_netd` 主循环在无 SHM 文件回退态新增 2s 轻量帧号锚定，消除冷启墙钟跳变时 10s 状态轮询与 5s `obs_fresh` 窗口错配。
- **冷启无流待机皮肤 `v23_idle` 竞态修复与皮肤歌词状态机（`#32`/`#56`，`src/hud-java/vwcn/Rebind.java` + `tools/{preview,configurator/web}/{ultra_dual_theme,vinyl_music_theme}.js`）**：
  - `Rebind.java` 冷启补发窗口放宽至 60s，针对 `#56` 冷启 0.7s 内原厂连发多次空列表 `[]` 的场景保留有界重试额度（最多 5 次）不误写 `userNative=true`，原厂 `[33]` 首次就绪仍为单次补发，收到完整 `[58,33]` 确认或切非 `[33]` 原车页即刻解除；`vis1`/`st` 异常日志自动展开 `InvocationTargetException` 根因；
  - `ultra_dual_theme.js` 与 `vinyl_music_theme.js` 补齐切歌首帧歌名记忆、`±3s` 时长抖动容错及滚动歌词后副行自动切「歌名 — 歌手」状态机。
- **有线 CarLife 零二次硬解仪表投屏与 `clusterd` 窗口 58 互锁（`src/carlife/carlife_probe.c` + `src/clusterd/clusterd.c` + `src/touareg_netd/`）**：
  - 合并经实车验证的零二次硬解（Zero-Double-Decode）硬件 VIC `screen_blit` 仪表同屏能力，同时完整保留 `49b26d4` / `fd8d3f2` 全部 CarLife 修复（`keep_view` 兼容与未知转向码 `255` 区分）；
  - 默认关闭；开启后默认尺寸采用实车定案 `center`（`300,154, 1320×485` 整屏零裁切对齐原厂侧翼），帧率稳守 20 fps；新增持久化开关 `mirror_on` 与持久化尺寸 `mirror_crop`；
  - `clusterd.c` 中 `want_v23_idle` 与 `want_dash_overlay` 监测 `/tmp/carlife_mirror_active`，CarLife 投仪表活跃时自动退让 58 号窗且不发 `unhold` 抢屏，断连后自动恢复原有透明信息框/待机皮肤；
  - `8080` 设置页新增有线 CarLife 仪表投屏开关与 6 档尺寸热切（`POST /api/carlife` + `POST /api/toggle` `carlife_mirror`），注明依赖 `VWClusterNav_v6.jar` 且投屏时两侧使用原厂仪表信息、不可叠加自定义透明信息框。
- **8080 控车与在线开关升级 + 免 SSH 外部导航推送（`src/touareg_netd/` + `src/hud-java/vwcn/{Bridge.java,SiriShort.java}` + `tools/configurator/web/index.html`）**：
  - 控车页新增**「我保养了」保养倒计时与一键清零原车累计（BC2）**：零常驻后台线程、零车机持久存盘，直接复用原车「累计」遥测（`ld`/`lt`/`ls`/`cl`）经 `/api/status` 现场计算 200 小时 & 10,000 km 倒计时（自定义周期仅存手机浏览器 `localStorage`，临近变黄、超限变红）；驻车二次确认后经 `POST /api/action`（`act=reset_bc2`，受 `X-Pin` + `X-Requested-With` + 驻车锁保护）通知 `Dash.java` 反射读取 `DSICarKombi.BCMENUE_TWO` 常量调用 `resetBCMenue(int)`，兼容仅装仪表模块与双装车友；
  - 控车页补充主/副驾座椅按摩 5 模式（波浪/敲击/舒展/腰部/肩部）× 3 档力度快捷按钮，无按摩车型自动隐藏；
  - 设置页同步开放 `keys_zoom`（方向盘上下键改缩放 CarPlay 地图，D 挡低速弹出 360 期间照常缩放、挂 R 挡仍屏蔽）与 `hide_offroad`（手动切皮肤跳过越野仪表）在线开关并同步输出至 `/api/status` 与脱敏诊断包；
  - 开放 `POST /api/nav/push` 免 SSH 外部导航注入接口（复用 `X-Pin` + `X-Requested-With`、豁免行车锁、严格 JSON 白名单、原生 CarPlay/CarLife 与原车自带导航 409/读侧自动让权、15s 看门狗超时清屏、`SiriShort` 跳过 `@ext_nav` 防误判）；
  - 清理 `tools/configurator/web/index.html` 进阶折叠区残留的旧「三击 OK」文案。

### 实车验证、待反馈项与已知问题

- **已实车验证**：通电未打火（KL15=1）与 P 挡着车怠速 `8080` 车速稳为 `0.0` 且零 `speed dropped`；有线 CarLife 零二次硬解投仪表核心链路（20 fps、`center 300,154 · 1320×485`、释放回退）；冷启 `rebind` 恢复 `[58,33]`；无按摩硬件识别（`hasDrvMassage=false, hasPsgMassage=false`）。
- **待车友反馈**：开着原车热点带手机走远再回来重连（验证 `bonjour: filtered bcm1` 日志）；挂出 D 挡行车锁/回 P 挡解锁；`8080`「我保养了」点击清零原车累计（BC2）、按摩区隐藏、CarLife 开关热切与 `dash_overlay` 自动退让恢复、`keys_zoom`/`hide_offroad` 开关手感、`v23_idle` 冷启与歌词副行显示。
- **已知问题**：偶发整屏 0.1 秒瞬闪仍在定位共用显示合成底座（`58` 号窗），本版未改渲染底层。

### 自动化门禁验证

- 本地与交叉构建全量通过：Go `-race`、6 套 C ASan+UBSan（含新增 Bonjour `bcm1` 过滤、Ultra/Vinyl 歌词副行、`POST /api/nav/push` 与 `keys_zoom`/`hide_offroad` 回归测试）、`vw_homekit` 26/26 HAP R2 E2E、HUD 401 项单测、`cppcheck` 12 核、Node 控车/OTA 单测、QNX ARMv7 ABI、QNX Shell 与 J9 1.4 字节码门禁。

</details>

## v25.4.2

### 车主速览

- **彻底修好海拔显示、上下坡方向与罗盘东西方向（实车验证通过）**：对照原厂固件修正了俯仰角上下坡反转、罗盘东西镜像与海拔读取卡死，实车已稳定显示真实海拔、正确坡度与准确朝向。
- **全面修复仪表与越野体验**：统一方向盘转向进度条左右方向（实车确认），修复切到原车地图后越野弹不出、无流独立越野抢键、重连自动跳皮肤、待机圆环越顶遮挡与限滑/刹车高温误报，提升多处提示字号。
- **全面修复 Siri 语音、苹果「家庭」并升级查车顺手度**：新增 3 字「查车况」快捷指令（按方向盘语音键喊「查车况」一步播报胎压、保养、机油液位和门窗后备箱，免二次对话），原「途锐全车AI控车」改短为「途锐控车」（老快捷指令仍兼容）；手机控制台「控车」页补齐**机油液位**与**保养里程/天数**状态卡片，打开一眼看全车况；同步修好开机校时后查保养总答未知、喊「切换 ECO 模式」误开节能空调、语音切仪表地图第二次失灵、慢设备拖死「家庭」响应及在线更新检查弹窗。
- **实车验证与已知问题**：P 挡怠速与通电未打火 8080 车速锁定、有线 CarLife 仪表投屏核心链路、冷启恢复 `[58,33]` 与无按摩硬件识别已实车验证；无线 CarPlay 热点防误报（带手机走远重连）、8080「我保养了」点击清零、新开关交互及歌词副行待车友实测反馈。**已知问题**：偶发整屏 0.1 秒瞬闪仍在定位共用显示合成底座，本版未改渲染底层。
- **怎么升级**：已装新版控制台的车友，在手机「设置 → 软件更新」直接在线升级并停车重启；旧版控制台请先手动上传**兼容包**（重启后再用**扩展包**补齐控车）；首次安装或更新电脑工具与 CarLife 下载**完整包**。

<details>
<summary>选包、全量实锤修复明细、实车验证与恢复说明</summary>

### 下载和安装

请用本页附件或[备用镜像](https://cnb.cool/a78c7/touareg-cn-carplay-mods/-/releases)，核对同版本 `SHA256SUMS.txt` 中的摘要。不要选 GitHub 的 Source code。操作前备份原版本和配置，停稳挂 P 挡并保持供电稳定。

- **完整包** `touareg-cn-carplay-mods-v25.4.2.zip` 用于首次安装，或更新 CarLife、安装脚本和电脑工具。全部解压到空白 FAT32 U 盘根目录，在电脑上运行「改装设置」保存并自检通过后再插车。
- **兼容包** `touareg-ota-v25.4.2.tar` 含六项，只更新已装的仪表、导航、控制台及弹窗相关程序。旧控制台在「设置 → 无线升级 (OTA)」或「运维」手动上传签名包。
- **扩展包** `touareg-ota-plus-v25.4.2.tar` 含八项，供新版控制台且已完整安装 Siri、家庭控车的车辆使用。不会加装未选功能或覆盖配对与配置。

### 本版核心修复清单（对照原厂固件全栈体检 + 实车验收）

- **原厂传感器协议与方向全面校准（`src/hud-java/vwcn/{ExtraDSI.java,Dash.java,OriginalGps.java,Gga.java,Altitude.java}` + `src/cluster-probe/wired/altitude.h`）**：
  - **俯仰角上下坡翻正**：对照原厂 `OffroadDisplayPitchAngleController` 字节码，在 `ExtraDSI.java` 入口对 `TADCurrentPitchAngle` 统一取反，根治经典框、越野页、自定义皮肤、8080 与行车日志全链路上下坡颠倒；
  - **罗盘航向角东西修正**：对照原厂 `FixFormatBaseImpl.cnv2Orientation`，将 `PosPosition.directionAngle`（正北相对车头偏角）统一换算为标准顺时针真航向 `(360 - norm) % 360`；
  - **海拔全链路救活**：`OriginalGps.java` 解除初始 `suspended=true` 门控死锁、输出生命周期错误码与 `sPosition.elevation` 诊断、缩短重连退避并移除首帧 `priming` 吞帧；`Gga.java` 与 `wired/altitude.h` 修复多星系同帧（`$GPGGA` + `$GNGGA`）整批全杀、兼容北斗 `$BDGGA`/`$GBGGA` 与多句拆行、放宽驻车/惯导 `quality=6` 与 `HDOP <= 8.0`；`Altitude.java` 按数据源分设 TTL（GPS 3s / 有线 5s / 原厂导航 30s）；`wired/altitude.h` 修复降权写 `/tmp/vwcn_gga_alt.state` 遇 root 遗留文件 `EEXIST` 死锁；
  - **底盘与行车电脑枚举/哨兵过滤**：修正 `edsDisplay`（排除 `1=EDSNOTACTIVE`）与 `espStatusBrakeTemperature02`（排除 `COLD/WARM/WET`）误报；补齐 `CarBC*` 状态位与哨兵上限（续航 `<65532`、平均油耗 `<3276`、油箱 `0..100`、均速/里程上限、变速箱油温 `>=-40°C`）；修正空悬兜底常量与胎压告警码 `21/22`；
  - **HUD 可靠性与延迟点火启停复检**：合入行车中陈旧导航方向保护（30s 无变化自动撤下 + `hud: age_ms` 健康日志）与通电延迟点火后首次起动机自动启停复检。
- **仪表渲染、越野状态机与主题规范（`src/cl_render/` + `src/clusterd/clusterd.c` + `src/hud-java/vwcn/Rebind.java` + `tools/preview/`）**：
  - **转向角极性全链路统一**：实车确认左打 `steer > 0`，修正经典信息框双极条取反及预览器/API 文档口径；
  - **渲染稳定性与安全区**：新增纯 IEEE-754 O(1) `nav_math.h` 彻底消除 `nav_sinf`/`nav_cosf`/`nav_fmod` 暴露给 JS 主题的浮点 `while` 死循环；待机经典圆环与 `ultra_dual_theme.js` 下移缩径严守 `y=200..508` 安全区；顶部横幅、导航卡、歌词与默认 6 项信息框标签升级至 `>=24px`；
  - **状态机与降级修复**：`v23_theme_watch.h` 阻止重启重放残留 `next`/`prev` 幽灵切皮肤并补数字开头主题名尾界校验；`dash_parse` 拒收 `NaN`/`Inf` 保留哨兵；`v23_gles.c` 补齐 `gearbox < -40` 与 `cons >= 1000` 过滤；`dash.c` 胎压告警改按单轮最低判红并附 `!`、油箱钳 `0..100`；`v23_offroad.h` 补 `sm_hdg_inited` 防首帧甩动；`Rebind.java` + `clusterd.c` 修复切原车地图期间越野失效、`v23_idle` 接管漏写 `/tmp/vwcn_user_native` 及无 CarPlay 独立越野复用有流 `hold` 序列问题。
- **语音控车、Apple「家庭」与底层守护（`src/voice-climate/` + `src/cluster-probe/`）**：
  - **单调时钟防 1970→2026 校时炸穿**：新增 `vwvc.MonoTick`，彻底解决开机校时后保养整趟永久“未知”、门窗/后备箱瞬时过期及回拨锁死按需刷新；
  - **DSI 容错、语音词表与并发修复**：补齐全部 DSI 回调 `validFlag == 1` 检查、`ClimateController.isVoAvailable()` 放行 `state == 1`、语音切仪表地图改递增序号+时间戳、修正「ECO/节能模式」误开节能空调与含「当前/不/没」自然控车句误拦（同步保留「没开/未开」等纯状态零写入护栏）、后备箱复查放宽为单路有效即返回、`VehicleExtController` 补齐 9..13 挡位、`VoiceHttpServer` 提至 12 并发且满载速返 `503` 不阻塞 `accept()`；
  - **HomeKit 与有线 CarPlay 底层加固**：`vw_homekit.c` 为 `send_all()` 增加 1500 ms 超时防慢客户端冻结单线程事件循环、补齐 32 位 `Content-Length` 溢出校验、精准解析 JSON `"r"` 标志、`state_save()` 补 `fsync`、`conn_close()` 补断开原因日志、`hap_mdns.c` 补 `off < 0` 防护；`cl_wired.c` 持有 COM `AddRef`/`Release` 引用防快拔 UAF，`cl_probe.c` 为 `g_cluster_url` 加锁。
  - **快捷指令顺手化与 8080 车况卡片补齐（`build_shortcuts.py` + `VoiceParser.java` + `VehicleHealth.java` + `VehicleExtController.java` + `VoiceHttpServer.java` + `touareg_netd.c` + `web_ui.html`）**：新增 1 步直达的 `查车况.shortcut`（直接 `POST /voice` `{"q":"车况"}` 一步播报胎压/保养/机油液位/门窗后备箱，新增 `/shortcut/check` 与 `/api/car/shortcut/check`）；原 `途锐全车AI控车.shortcut` 改短为 `途锐控车.shortcut`（保留 `/shortcut/ai`、`/api/car/shortcut/ai` 与老快捷指令 100% 兼容）；`/snapshot` JSON 新增结构化 `oilLevel` 与 `service`（`oilChange`/`inspection`）字段，8080「控车」页补齐机油液位与保养里程/天数两张双主题状态卡片（无有效数据时优雅显示 `--`）。
- **8080 控制台、OTA 与 USB 安装脚本（`src/touareg_netd/` + `USB/` + `tools/`）**：
  - `web_ui.html` 将支持实时刷新缓存的 `cdn.jsdelivr.net` 置顶为 OTA 首选清单源（并对不可刷新缓存源返回的“已是当前版本”继续穿透核验），检查更新失败时同步弹顶部 `toast` 提示；`touareg_netd.c` 诊断包新增 LVDS 限量采样与安全模式文案澄清；
  - `VW_VoiceClimate` 装卸脚本补 `.ota_pending` 事务互斥检查；`VW_WiFi_Dev/Persist/install.sh` 修正 `pf` 快照 `queue`/`nat` 段顺序；`VW_FullScreenCarLife/Update/install.sh` 将 `info.txt` 预检提前到修改 `viewhandler.zip` 之前；补强 `check_qnx_sh.py` 与 `check_qnx_abi.py`。

### 实车验证与恢复说明

- **本版实车已验证**：途锐 CR7（P2878）实车通过有线调试与无线 CarPlay 验证——原厂 `EsoPosProviderFull` 海拔稳定出数（实测 27～33 m 符合当地高程）、俯仰角上下坡翻正、罗盘航向角与原车方位码一致、方向盘转向极性肉眼核对正确、8080 免梯子在线检查与升级链路通畅、mDNS 与单处语音键挂钩运行正常。
- **全量自动化门禁**：全套 7 个重编产物（`VWClusterNav_v6.jar`、`VWVoiceClimate.jar`、`vw_homekit`、`cl_probe.so`、`clusterd`、`cl_render`、`touareg_netd`）均通过 Go `-race`、6 套 C ASan+UBSan、`vw_homekit` 26/26 HAP R2 E2E、`VWVoiceClimate` 480/480 Java 1.4 E2E、HUD 382 + 海拔 75 单测、`cppcheck` 12 核、QNX ARMv7 ABI 8/8、QNX Shell 46/46、J9 字节码 4/4 与 16 场景商改沙盒门禁。
- **卸载重配提示**：`v25.4+` 卸载控车默认保留 Apple「家庭」配对状态；若离车离线时误删了「家庭」导致无法重配，可按《09-Siri与家庭控车》在车机连接状态移除桥接器或清理配对状态文件后重启。

</details>

## v25.4.1

### 车主速览

- 修复安全模式或仪表无车速信号时 8080 控制台误锁死，退出、回滚、急救 SSH 与软重启恢复可用。
- 修复国内无代理手机浏览器无法自动在线升级，改优先走 jsDelivr 多节点直连并按提交哈希校验。
- 本次为 v25.4 紧急热修，仅更新无线控制台程序，其余 9 个核心程序与 v25.4 完全一致。
- 已装 v25.4 可在「设置 → 软件更新」直接升，或手动上传兼容包/扩展包，装好后停车手动重启。

<details>
<summary>选包、热修明细、升级与恢复及验证范围</summary>

### 下载和安装

请用本页附件或[备用镜像](https://cnb.cool/a78c7/touareg-cn-carplay-mods/-/releases)，核对同版本 `SHA256SUMS.txt` 中的摘要。不要选 GitHub 的 Source code。操作前备份原版本和配置，停稳挂 P 挡并保持供电稳定。

- **完整包** `touareg-cn-carplay-mods-v25.4.1.zip` 也用于更新 CarLife、安装脚本和电脑工具。全部解压到空白 FAT32 U 盘根目录。初始目录为 `__PendingData` 和 `__PendingMeta`，在电脑上保存安装或卸载项、自检通过后才会生成 `Data` 和 `Meta`。不要手动改名。v25.3 旧包解压后就可能触发安装，切勿混用。
- **兼容包** `touareg-ota-v25.4.1.tar` 含六项，只更新已装的仪表、导航、控制台及弹窗相关程序。v22.1 至 v25.3 旧控制台在「设置 → 无线升级 (OTA)」或「运维」手动上传签名包。国内无代理且已装 v25.4 的车友，如自动检查受阻也可先通过折叠区外链手动下载本包上传，重启后即可恢复国内直连自动升级。更早版本或未装控制台请用完整 ZIP。
- **扩展包** `touareg-ota-plus-v25.4.1.tar` 含八项，仅供支持扩展包的新版控制台和已完整安装 Siri、家庭控车的车辆使用。旧版先用兼容包，按提示手动重启后再次检查更新，可补齐同版本控车程序。不会加装未选功能或覆盖配对和配置。

### 两项紧急热修与变更范围

- **修复安全模式或仪表遥测缺失时 8080 控制台自锁**：进入手动安全模式、触发崩溃自动熔断或清除安全模式等待重启期间，不再 403 锁死「退出安全模式 / 安全模式开关 / 临时急救 SSH / 一键回滚 / 软重启 / 安全模式下确认驻车后的 OTA 上传」；在 OTA 中断待恢复或刚完成回滚待重启时同样放行对应恢复与软重启。已知行车（车速 > 0 / > 3 km/h）仍严格硬拦截，非安全模式且缺车速遥测时普通行车敏感设置维持锁定。同步放宽 OTA 回滚备份清单 `count=` 条目上限（解除原 1–9 项单数字限制）。
- **修复国内无代理手机浏览器在线自动升级失败**：CNB Raw 线路因服务端跨域策略（CORS）无法供手机浏览器自动拉取，现改为优先走国内直连且支持跨域的 jsDelivr 多节点（清单与测速优先 Gcore → Fastly → CDN，大包优先 Fastly → Gcore → CDN），并按不可变提交哈希校验升级包防止缓存错配；保留 GitHub API / Raw 兜底与「设置 → 软件更新」折叠区 CNB 手动外链下载，并放宽弱网冷启动首字节超时。发版渠道保持 `schema: 2` 与既有字段向后兼容，新增发布后缓存刷新及全浏览器源 CORS + SHA-256 自动化门禁。
- **最小热修范围**：本版仅更新无线控制台 `touareg_netd`（及控制台安装脚本与渠道脚本），其余 9 个核心车机二进制与 JAR（`VWClusterNav_v6.jar`、`cl_render`、`cl_probe.so`、`clusterd`、`carlife_probe.so`、`VWPopupFilter.jar` ×2、`VWVoiceClimate.jar`、`vw_homekit`）与 `v25.4` 逐字节一致。

### 更新恢复与验证范围

- 每次更新后请停稳手动重启并核对实际功能。回滚仅覆盖最近一次操作中有备份的程序，不能一次撤销两次更新；v25.4+ 卸载控车默认保留家庭配对，转让车辆前请先解除配对。
- 本次两项热修已通过 QNX ARMv7 ABI、QNX Shell、宿主机 ASan+UBSan 单测、前端与多源 OTA 模拟测试、渠道脚本回归测试及无代理直连多源 CORS/完整性实测，尚未进行实车复测。
- 继承自 `v25.4` 的仪表防闪实际效果、原厂 GPS 持续有效海拔、360 原厂泊车接管、部分改装 CarLife 兼容性及真实断电恢复仍待实车验证；没有可靠高度时显示「--」。

</details>

## 历史版本归档

`v25.4` 及更早（`v18` ～ `v25.4`）的完整历史更新日志已移至 **[`docs/CHANGELOG_ARCHIVE.md`](CHANGELOG_ARCHIVE.md)**。
