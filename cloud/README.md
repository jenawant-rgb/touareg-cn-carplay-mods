# 云·途锐 · 私人车库

单车、单车主。实车只读，车控仅在本机模拟。项目没有改写原厂通信模块，也不会唤醒车机。当前车机端由可选的 `VW_CloudSense` 轻量只读采集 + `VW_CloudProbe` 上传端直接上报（只装云·途锐的轻量模式已实车验证；与仪表 / HUD 同装时复用现有 52 项遥测）；云服务器不能直接访问车内地址，早先的电脑 relay 采集方式仍保留在本文下方供本地演示与逐步验收。

> **当前状态（2026-12-24）**：最新设计、字段合同与实车结果见 [`docs/10-云·途锐.md`](../docs/10-云·途锐.md)。

## 在「改装设置」填写云端地址和 DEVICE_KEY（v25.5.0+）

U 盘夹带的「改装设置」在选装 **云·途锐** 后会出现 **「④ 云·途锐」** 页，填写两项即可，不需要手改配置文件：

- **云端地址**：你的云·途锐 HTTPS 源站，例如 `https://garage.example.com`（可带端口；可省略 `https://`，不要带路径、参数或账号）。
- **DEVICE_KEY**：部署云端时写到服务器 `.env` 的设备写入密钥，在服务器上 `grep '^DEVICE_KEY=' .env` 可查看。它和车主登录密码不是同一个值。

保存后配置器会在 `VW_CloudProbe` 模块里生成 `probe.conf`（`cloud_host`、端口 443、`use_tls=1`、`run_uid=1065`、`interval=5`、`local_snapshot_file=/tmp/cloudsense_snapshot.json`、`bind_interface=ecm1` 与 `token`）。只装云·途锐时还会自动带上 `VW_CloudSense` 轻量只读采集；与仪表地图 / HUD 同装时按配置器的互斥规则切换采集源。`probe.conf` 含密钥，不要提交、截图或把整块 U 盘发给别人。

## 在 Mac 上运行

以下命令在仓库的 cloud 目录中执行。使用 Python 3.12 和 Node 22。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest
(cd frontend && npm ci && npm test && npm run build)
.venv/bin/python -m pytest -q tests
DEMO=1 .venv/bin/python -m uvicorn backend.main:app --factory --host 127.0.0.1 --port 8787 --no-access-log
```

打开 http://127.0.0.1:8787 ，点击「模拟数据」切换行驶、停车、车窗未关和恢复初始场景。模拟数据单独写入 demo.db，不需要真实设备或账号。请勿将演示模式映射到公网。开发时可在 frontend 目录执行 npm run dev，Vite 代理 /api 到 8787。

## 本地演示与验收

点击「模拟数据 → 停车时车窗未关」，回到车况页，在 90 秒内依次确认「关闭车窗」和「锁车」。确认后查看门窗读数和最近 20 条模拟操作记录。再次选择场景可重新开始。行驶和离线场景禁止操作。「模拟离线」会替换最近 5 分钟的演示快照，重置会清空模拟操作记录。

仅 DEMO=1 注册 POST /api/simulation。模拟器按当前快照 revision 校验确认请求，拒绝重复、过期和状态变化后的请求。一个模拟服务使用一个进程。每秒保留最后一次模拟快照，每次成功操作单独留记录。模拟器直接更新演示数据库，无队列、车辆连接或指令下发。在实车部署中，dashboard.controls 为 null。

## 私有部署

1. 在云服务器安装 Docker Compose。首次部署生成三个互不相同的随机凭据，已有 .env 时保留它。备份数据库及凭据，避免将 .env 提交或分享。

```sh
(umask 077; set -C; for key in OWNER_KEY DEVICE_KEY DB_PASS; do printf '%s=%s\n' "$key" "$(openssl rand -hex 32)"; done > .env)
docker compose up -d --build
docker compose ps
```

2. 使用现有 HTTPS 反向代理将独立域名转发至 127.0.0.1:8787，限制请求大小和访问频率，关闭 /api/ 缓存和请求体日志。PostgreSQL 仅在 Compose 内网运行。不要把车机的 6001 或 8080 暴露到公网。Docker 默认单进程，登录会话保存在服务进程中，重启或 24 小时后需重新登录。
3. 浏览器打开 HTTPS 域名，用 OWNER_KEY 登录。手机可添加到主屏幕。PWA 离线只缓存静态界面。
   登录后在「设置 → 修改登录密码」可改密码（至少 8 位，PBKDF2 哈希存 settings 表，重启后仍有效）；修改后保留本设备登录、撤销其他会话。OWNER_KEY 只作为首次/未设置密码时的初始密码；忘记密码需在 db 里清除 settings 的 owner_password 行后重启回退，或直接更新该行哈希。使用短密码时必须保留反向代理登录限速。
4. 将 DEVICE_KEY 单独配置在采集设备上。车主密钥和数据库密码只用于各自用途。设备写入接口不能用来读取车辆数据。

### PWA 自动更新

`npm run build` 会给 `dist/sw.js` 写入基于构建产物内容哈希的缓存版本，版本号不需要手工维护。`sw.js`、`index.html` 和 `manifest.webmanifest` 返回 `no-cache`，带哈希的静态资源长期缓存。

已打开的页面启动时、每 60 秒、恢复可见或重新联网时会检查 `sw.js`。发现新版本后新的 Service Worker 立即接管并清理旧缓存，页面自动刷新一次；首次安装 Service Worker 不会触发刷新。发布新版本只需重新构建并替换镜像中的 `frontend/dist`，无需手动清缓存。

PWA 图标统一使用大众 VW 标：`vw.svg` 用于浏览器标签页，`vw-192.png`、`vw-512.png` 用于安装图标，`vw-maskable-512.png` 用于自适应裁切，iOS 使用 `vw-180.png`。清单和页面引用新的图标文件名，避免已安装 PWA 继续使用旧图标缓存。

## 采集端

在能访问车机无线控制台的可信电脑上配置环境变量 CAR_IP、CAR_PIN、CLOUD_URL 和 DEVICE_KEY，CLOUD_URL 仅填写 HTTPS 源站，例如 https://garage.example.com。车机需要已安装无线控制台、车况快照模块，并有可用的遥测数据源。默认 CarPlay 局域网地址 10.174.189.1 可能仅对配对手机可达，普通电脑需改用可达的局域网接口。确认网络归属后再运行，局域网 HTTP 不加密。

```sh
.venv/bin/python -m backend.relay --once
.venv/bin/python -m backend.relay --interval 30
```

首次接入时，可以只设置 CAR_IP、CAR_PIN，在可信车内网络中运行以下命令。前提是已有本项目的车况接口。它只读一次本地快照，输出字段有无读数，无需云端凭据，不上传数据。不要将 PIN 写入脚本或发到聊天中。

```sh
.venv/bin/python -m backend.relay --check
```

采集端只向固定地址请求 GET /api/car/snapshot，用本机 UTC 秒时间戳包装白名单字段，经 HTTPS 上传。请确保采集设备时间准确。采集失败时不补造状态，不重传上次读数，不上传车机 PIN。此版本没有在 iPhone 或 QNX 上常驻的采集程序。

## 接口与数据语义

- POST /api/snapshots 使用 Authorization: Bearer DEVICE_KEY，JSON 包含 captured（Unix 秒）、snapshot（车况对象）和可选的 position（lat、lon、label）。相同采集秒返回 409。超过 24 小时或未来超过 5 秒的记录拒绝。停车位置仅在采集端明确提供且车辆报告已停车时保存，内置 Python 采集端不读取 GPS。
- POST /api/session 使用 JSON 字段 key 登录。GET /api/dashboard 读取车况。DELETE /api/session 退出。地址栏中不要放密钥。
- **行程记录开关**：默认关闭（演示模式默认开启）。设置页开关调用 `POST /api/trip-recording`，JSON `{enabled: bool}`。只有开启后服务端才保存新完成的行程，不回填开启前的历史；关闭后 `tripRecording.enabled=false`，前端底部「行程」菜单置灰不可点击，首页停车位置卡片也同步隐藏，已有记录保留但暂停记录新行程。
- **删除行程**：`DELETE /api/trip/{start}` 写入 `trip_records.deleted_at` 完成逻辑删除；列表、详情、行程统计和按行程终点生成的停车历史都忽略已删除记录。重复删除幂等，未找到返回 404。启动时会为旧数据库自动补 `deleted_at` 列。
- **删除停车地点**：`DELETE /api/parking-place`，JSON `{lat, lon}`；按四位小数坐标在 `parking_place_deletions` 记录逻辑删除，只从 `parkingHistory` 列表隐藏，不修改原始快照、当前停车位置或行程记录。重复删除幂等。
- **修改密码**：`POST /api/password`（需登录 cookie）JSON `{current,new}`；验证当前密码后写 PBKDF2 哈希到 `settings` 表，保留当前会话、清掉其他 token。新密码至少 8 位。
- **实时连接（2026-12-24）**：登录 cookie 鉴权后 `wss://<域名>/api/live` 连接即收到完整 dashboard JSON；每次 `POST /api/snapshots`、`/api/probe/snapshot`、失败上报或演示切换成功后，服务端立即向所有已认证连接广播。只有登录后可连；带 Origin 的浏览器连接会校验与 Host 同源。客户端断线按 1s→15s 退避重连，`visibilitychange` 时兜底刷新；收到 4401 回登录页。Nginx 的 `/api/live` 需 `proxy_http_version 1.1` + Upgrade/Connection，`proxy_read_timeout` 75s（已配置）。服务依赖加 `websockets==15.0.1`。
- **停车位置**：车机端 `CloudSense` 通过原车 GNSS 取经纬度，只会把有效位置随 `parked=true` 的快照写入 `Snapshot.position`。服务端 `Snapshot.clean()` 只在 parked=true 时保留；`/api/probe/snapshot` 因此会直接保存自动上报的位置。浏览器不提供手工定位按钮。dashboard.parking 返回最新一条带位置的历史，点击卡片打开 Apple 地图。
- dashValid、airOpeningsKnown、trunkKnown 分别控制遥测、门窗、后备箱有效性。无数据、无效哨兵值和未提供的门锁状态显示未知。车窗和车门只提供分组值。只有已核验的数据源才应同时提供 lockKnown=true 和布尔 locked，本车尚未验证该信号。
- 车况按采集时间排序。90 秒内只代表近期采集，不能证明当前点火状态。前端登录后连接同源 WebSocket `/api/live` 接收实时车况（断线自动重连，页面可见时兜底刷新）。没有上报时无法确认离车后的变化。
- 每次新上报清理超过 30 天的记录。仪表板从 30 天内最近 8640 个采样计算（CloudSense 行车 5 秒/停车 30 秒上报），展示 60 条快照、最多 50 条行程和 50 条提醒。采样相隔超过 5 分钟的行程不合并。提醒为应用内历史事件，暂不含系统推送。

## 实车接入路线

1. **本机演示，已完成。** 验证状态展示、确认交互、模拟操作记录、实车和演示隔离。测试命令见上文。
2. **确认读数来源，待实车验证。** 当前车辆 760035088B、057、2838，曾改装无线和全屏 CarPlay。仅凭版本不能确认 ModKit 或车况服务存在。先向原改装店核实改装方案和可用的只读诊断接口。现有 U 盘未产出报告，不能据此判断网络、车锁或 T-Box。没有兼容接口时，先取得授权维修诊断的控制单元清单和可读状态列表，评估独立采集端。无需因本步骤刷机。
   - 已实测 Mac 连接车载热点时可通过 HTTPS 访问私有云 `/api/ready`，车机显示中国联通 LTE。尚未验证车机程序出网、停车后上传或独立通信模块。
   - 在仓库根目录运行 `python3 tools/cloud-check/hotspot_mac.py`，以当前状态为基线，手动记录熄火和锁车时间，按回车复测。每次确认仍连接原热点，关闭其他网络出口和 VPN。工具绑定 Wi-Fi 并比对网关，网关相同仍不能唯一识别热点。热点消失就停止。连接设备可能影响休眠，测试仅反映当时的热点转发能力。
3. **私有云只读，服务已部署，等待实车。** 确认采集设备能同时访问本地接口和 HTTPS 云端，再运行 --once，对照实车逐项验证门窗、车锁、停车和油量。先测试关门未锁与关门已锁这两种不同状态。没有独立门锁读数就保持未知。断开采集后确认页面显示离线和采集时间。
4. **熄火可用性，待测。** 对照手机记录的熄火、锁车时间和服务端的 captured、received，验证锁车后是否还有真实状态变化。区分采集器在线和车辆数据刷新。若原车只能提供离车前快照，则界面保留最后状态，评估有独立通信、电源管理和低压保护的合规设备。不要让主机常驻唤醒。
5. **远程控制，尚未接入。** 先确认有受支持的授权控制接口和独立反馈。优先评估寻车提示等低风险功能。需单独的车主再认证、设备身份和权限隔离、短时效与防重复、车端实时条件校验、审计以及反馈超时处理。车辆离线不排队，超时不自动重发，没有独立读数确认时显示结果未知。关窗、锁车演示不代表实车具备这些能力。

## 第二阶段核对记录

已完成本地源码核对，尚未确认这辆车安装了对应服务。依据为 [车况快照实现](../src/voice-climate/src/vwvc/VehicleExtController.java) 和 [门窗状态实现](../src/voice-climate/src/vwvc/ClimateController.java)。

| 数据 | 当前项目可用证据 | 待实车确认 |
| --- | --- | --- |
| 车门、车窗、天窗 | airOpeningsKnown 为真才使用三组布尔读数 | 分别打开、恢复，检查其余组是否误变 |
| 后备箱 | 单独检查 trunkKnown | 对比开、关及失效读数 |
| 上锁 | Java 快照可选返回未标定候选码，缺少已验证的锁车布尔值 | 寻找受支持的独立信号，保持其他开口关闭，比较锁车前后 |
| 油量 | 有效仪表数据中的 fuelPct，-1 为缺失 | 同时核对仪表显示，保留真实 0 值 |
| 停车 | parked 为真要求车速接近零且 P 挡，假值也可能源于缺少挡位或车速 | 停车对照 P 挡和车速，不能单凭假值推断行驶 |
| 时效 | 仪表文件读取允许的最大文件年龄为 5 秒。ts 是组装响应的时间，captured 是采集端发起请求的时间 | 两个时间都不能证明各传感器刚刷新，门窗与仪表应分开核验 |

本地基线为 7 项后端测试通过，手机视口 390 × 844 已验证模拟关窗、锁车、行驶和离线。下一项依赖为原改装方案的名称、版本或支持的只读接口说明。若无资料，可用维修诊断中信息娱乐与通信模块的型号和软件版本核对，隐藏 VIN、序列号和账户信息。不需要完整诊断日志。

### 停车时连续检查（第二阶段）

本工具运行在可信电脑上。仅适用于已确认具备本项目兼容车况接口的车辆。当前车辆尚未确认，先核实改装方案。没有对应服务时，工具不能替代 ModKit，也不能从普通媒体 USB 口读取车况。

确认车辆处于停车状态、电脑连入已核实的车内局域网并设置 CAR_IP 和 CAR_PIN 后，先运行上文的 --check。再按需执行以下命令。

```sh
.venv/bin/python -m backend.relay --observe 25 --interval 5
```

- 默认间隔 5 秒，支持 5–30 秒，共 2–40 次。25 次约需两分钟，另加网络耗时。只读本地接口，不访问云端。输出含门窗和锁车状态等私人信息，仅显示在终端，不自动保存。
- 先记录基线，再逐项对照实车，每个状态维持两个采样周期。读数不变不代表传感器仍在刷新。界面中的车门、车窗是分组值。门锁始终未知时不能推断车是否上锁。
- 只统计相邻有效读数变化。缺失、中断或恢复后的首帧不算跳变。HTTP 非成功响应或有效车速大于零时提前退出。按 Ctrl+C 可随时停止。主动轮询可能影响休眠，本功能不用于测量熄火休眠时间。
- 数据兼容性变化：数字字段拒绝布尔值及字符串，车速缺失或非零车速与已停车标记冲突时，新的云端快照将停车状态置为未知，不记录停车位置。旧数据不回填。

本地复验通过 16 项测试及 Ruff 检查，包含断线与字段失效、认证失败停止、矛盾停车值和模拟 Java 数据通过真实 FastAPI 测试客户端进入仪表板的流程。未连接实车、未验证私有云网络。

### 第三阶段 · 部署前验证

以下为私有服务器上线前的测试步骤。可先用隔离环境检查生产模式。Mac/Linux 普通用户需有 Python 依赖、pytest、OpenSSL 3、initdb 和 pg_ctl。测试只从临时 Unix 套接字访问新建 PostgreSQL，使用自动生成的一次性凭据和本机证书，结束后停止临时实例。不会读取现有车况库。未设置 GARAGE_TEST_PG 时默认跳过集成测试。

```sh
(cd frontend && npm run build)
GARAGE_TEST_PG=1 .venv/bin/python -m pytest -q tests
```

- GET /api/ready 检查快照表可读性。成功只返回 ok=true，存储访问失败返回 HTTP 503。Compose 的 web 健康检查使用此接口。服务就绪不能说明采集器在线。
- 已登录的 GET /api/dashboard 返回 freshness。empty 表示当前查询窗口无记录，recent 表示最近一次采集距今至多 90 秒，stale 表示超过 90 秒。旧快照刚到达时不会按接收时间伪装成新数据。
- 本地 18 项测试通过。真实 Uvicorn HTTPS、PostgreSQL 17.4、模拟车机输入，覆盖登录、采集凭据隔离、延迟和重复上报、实车模式无模拟车控、应用进程重启后保留快照并使旧会话失效。存储异常和恢复通过注入数据库连接错误验证。前端构建、Ruff 与 Compose 配置校验通过。
- Compose 的 PostgreSQL 16 容器验证见下节。目标服务器部署结果见下文。真实采集端和车辆尚待验证。部署前确认授权主机、域名、访问方式与现有代理类型。不要在聊天中发送密钥、口令或 .env。

### 第三阶段 · Docker Compose 验收及备份

已在本机 Docker Desktop 实测项目 Dockerfile 和 Compose 的 PostgreSQL 16 Alpine。使用单独的项目名、随机临时凭据和隔离网络，无宿主端口映射。运行以下测试需要本机 Docker Compose 支持 `!reset`、`--wait`，以及 pytest。测试会构建镜像，并在结束时清理本次创建的容器和数据卷。测试不依赖生产 .env。

```sh
GARAGE_TEST_COMPOSE=1 .venv/bin/python -m pytest -q tests/test_compose.py
```

单项集成测试通过。验证了非 root Web 进程、静态首页、PWA 清单、鉴权、延迟上报、重复秒拒绝、生产模式禁用模拟控制。停掉数据库后 /api/ready 返回 503，恢复后读回原快照。重建两个容器后数据仍在。使用 pg_dump 自定义格式备份并将其恢复到独立空库，验证油量与记录数量匹配。此测试使用容器内回环 HTTP，外部 HTTPS、反向代理和实际采集仍需在目标环境验证。

部署后在 cloud 目录备份。以下命令使用当前 Compose 项目，只读取数据库。备份包含敏感车况和可能的停车位置，应迁移至受保护的私有备份存储，与 .env 分开保管。

```sh
(
  set -eu
  umask 077
  folder=$(mktemp -d "$HOME/garage-backup.XXXXXXXX")
  docker compose exec -T db pg_dump -U garage -Fc garage > "$folder/garage.partial"
  docker compose exec -T db pg_restore --list < "$folder/garage.partial" > /dev/null
  mv "$folder/garage.partial" "$folder/garage.dump"
  printf '%s\n' "$folder/garage.dump"
)
```

目录清单可读仅表示备份格式可识别。恢复演练要另建空库并核对读数。下面仅在隔离的恢复环境中执行，传入备份绝对路径 BACKUP，创建新库失败时停止，不覆盖现有库。

```sh
(
  set -eu
  test -s "${BACKUP:?set BACKUP to the backup file}"
  db="restore_check_$(date +%Y%m%d%H%M%S)"
  docker compose exec -T db createdb -U garage "$db"
  docker compose exec -T db pg_restore -U garage -d "$db" --exit-on-error < "$BACKUP"
  docker compose exec -T db psql -U garage -d "$db" -Atc 'SELECT count(*), max(captured) FROM snapshots'
)
```

### 第四阶段 · 锁车后上报分析

设置 → 锁车后上报分析。填手机记录的熄火、锁车、观察结束时间，结束点应在再次开门或唤醒之前。演示模式预填示例时间，实车模式需要手动填写前两项。确认手机、采集器、云端时钟一致，页面按手机本地时间显示。仅查询云端已有记录，不发起车辆请求。分析时间不写入数据库。

已登录车主调用 POST /api/observation，提交 stopped、locked、end 三个 Unix 秒整数。使用过去 30 天内最长 24 小时的区间，结束时间不得晚于服务器当前时间。与仪表板展示条数无关。

- 锁车后的采集和接收分别按 captured 和 received 统计，均为锁车之后至观察结束（含结束秒）。锁车同秒采集单列，避免先后顺序不明。云端收到的快照可能包含锁车前或同秒采集的旧记录。迟到数据入库后重查同一区间，统计可能变化。
- 有效读数和连续变化只取锁车后采集的车况，按采集秒排序，仅比较相邻两条都有效且间隔不超过 90 秒的数据。表中横线代表没有可比的一对读数，零次表示存在可比记录但未见变化。
- 观察期间如果有人再次使用车辆、设备时钟偏移或采集设备主动唤醒车辆，本次结果不适合推断自然休眠。无记录可能源于采集或网络中断。连续快照也可能只是反复读取缓存。不能由此确定 T-Box 供电、整车休眠、静态电流或传感器刷新时刻。

本地测试通过 19 项，包含 PostgreSQL 17.4 与 HTTPS 上报的跨锁车时间统计，单独的 Compose 测试本轮未运行。手机视口验证了有记录及空区间两种结果。实车未验证。

### 第二阶段补充 · 独立门锁信号

项目 Java 插件中已增加只读候选信号。DSICarComfort 提供 ATTR_DOORLOCKINGLOCKSTATUS 时，在已有胎压监听中同时请求该属性。缺少属性或同步订阅失败时沿用原胎压订阅。一次性刷新胎压仍只请求胎压。原安装包未改动，当前车辆是否提供该属性尚不清楚。

updateDoorLockingLockStatus 返回有效帧时，GET /snapshot 可带整数 lockCandidateCode，取自 vehicleLockState。无效回调、负值、缺失字段或超过 60 秒未更新均返回 null。此时效是本地缓存上限。没有枚举映射，不能从 0、1、防盗状态或门已关推断是否上锁。该原始码仅供车内接口及本地 --check 和 --observe 查看，relay 上传时剔除，云端不据此显示已锁或未锁。

如确认车机已有兼容服务及授权读取条件，再停车对比已关门未锁、保持车门关闭并上锁、再次解锁三个阶段的候选码、读数失效与恢复。区分车内中控锁和离车锁车，重复验证，核对厂商语义后再决定能否映射。没有可重复信号就继续显示未知。现阶段不为此刷机。

本地 JDK 8 构建通过 J9 Foundation 1.1 校验（35 个类），模拟回归通过 484 项，包括无效帧清空、候选值不分类及订阅被拒时保留胎压。Python 常规测试通过 19 项，覆盖候选码不上传，两个可选部署测试本轮未运行。没有实车测试。

### 采集端状态和最后一次车况

新版本采集器使用设备凭据向 POST /api/collection-failures 发送 attempted（采集尝试的 Unix 秒）及 reason（connection、access、response、invalid）。仅在正常采集模式下读取本地接口失败或所有读数均无效时发送。不会发送原始响应、网络地址或车机口令，--check 和 --observe 始终只读本地。收到 401 或 403 后停止循环，核对授权后再手动启动。云端写入失败不冒充车机读取失败，也不会补造快照。

- dashboard.relay.lastContact 取最近一次快照或失败报告的服务器接收时间，lastSnapshot 取快照的最近接收时间。最新失败按尝试时间与最后快照的采集时间比较，延迟到达的旧快照不会清除更新的故障。
- 锁车分析的 failedAttempts 独立统计观察期间收到报告的失败尝试。没有失败报告并不保证网络和采集正常。采集端与车辆都中断时，云端只能显示最后已知状态。
- 失败记录按尝试秒去重，超过 90 秒的报告拒收。两类数据都随新上报清理 30 天前的记录。设置中的模拟场景可演示“读不到车况”和“离线”的区别。

### 最小只读云探针（现场验证）

`src/cloudprobe` 是仅用于验证熄火后数据链路的 ModKit 小模块，独立目录
`/mnt/app/eso/bin/apps/cloudprobe`，只读本机 `127.0.0.1:6001/snapshot`（需要
`VW_VoiceClimate`），每 30 秒调用 `POST /api/probe/heartbeat` 并上传白名单快照到
`POST /api/probe/snapshot`。两者都要求 `DEVICE_KEY`；心跳只保存 received、seq、
uptime、sent、snapshot、detail，快照仍经 `Snapshot.clean()` 清洗，不保存 VIN、
位置或原始响应。`GET /api/probe/heartbeats` 需已登录车主。

第一版 QNX 6.6 没有可用的 TLS 客户端，因此 nginx 单独开放了上述两条 HTTP 写接口；
它们只接受设备凭据、不提供读取。这个前缀是临时验证入口，完成现场验证后应删除
nginx 配置并重建网络栈；生产正式采集仍需走 HTTPS。探针心跳表也只保留 30 天。

### 源码部署包

在 cloud 目录执行 `python3 package.py`，生成仅含构建输入的 `src/out/cloud-check/mytouareg.tar.gz`。不含 .env、数据库、安装凭据或测试数据。生产项目目录应保持私有，Nginx 只反代应用回环端口，不直接将项目目录作为站点根目录。服务器内管理车主登录密钥和独立的采集端凭据，切勿将 .env 放入静态目录。

### 生产部署验证记录

已完成车主授权的私有云部署。服务器项目位于 /home/wwwroot/mytouareg，目录权限 700，凭据 .env 权限 600。生产镜像通过 Dockerfile.offline 构建，使用事先构建的 PWA dist、后端代码和适配 Linux amd64 Python 3.13 的 wheel，执行 pip check。服务器 compose.override.yaml 固定使用本地镜像 mytouareg-local:offline。更新源码后须重建镜像并验证版本；普通重启不会加载新源码。安装目录、凭据和备份不得作为静态文件发布。现有主机 CentOS 7 已结束维护，建议安排迁移，在此之前保持控制功能关闭。

- PostgreSQL 16 和 Web 健康，只有 Web 映射到 127.0.0.1:8787。单独的 Nginx 站点提供 HTTPS 和限速。已核对目标证书 SAN、信任链和外部请求。Certbot 定时器可用，配置了仅匹配该证书的续期重载钩子，未来实际续期待观察。
- 上线验收通过公网全部静态资源一致性、就绪响应、匿名拒绝、车主登录、退出后拒绝以及生产模式控车关闭。未向生产库写入任何模拟车况，等待首条真实上报。
- 本轮常规 Python 测试通过 23 项。下一项依赖为实车可用的授权只读车况接口和能访问两端的设备。确认从车辆读取前不启用控车，不把在线服务视为车辆在线。

### iPhone 一次性只读检查

车主确认现有改装只见无线和全屏 CarPlay，没有看到车况控制台。核对生产库时，快照和失败报告各 0 条。优先用已配对的 iPhone 测试项目单一已知接口，免刷机，免配置云端密钥。

在 Mac 的仓库根目录运行 `python3 tools/shortcuts/build_snapshot_check.py --sign`，生成 `src/out/cloud-check/途锐车况接口检查.shortcut`。已通过 plutil 检查、macOS 签名、`python3 tools/tests/test_snapshot_check.py` 静态回归。未验证真机导入或车辆响应。

通过隔空投送发送至车主 iPhone，打开并检查动作后添加。停车时连接本车 CarPlay，确认手机连接的是本车，在 iPhone 上手动运行一次。如系统询问，允许快捷指令使用本地网络和访问 touareg.local。指令只发起一次 GET http://touareg.local:6001/snapshot，从返回字典中提取仪表、门窗组和后备箱的有效性标志，显示后退出。不定位、不保存原始响应、不写入车辆、不登录云端。若显示拒绝访问，保留现有授权配置，不重复尝试。

只有收到预期字段才能说明存在兼容接口。失败可能源于本地网络权限、名称解析、授权或未安装服务，不能据此推断没有车联网模块。只记录三项有效性或错误类别，不共享完整响应。此项测试不能确认独立锁车、熄火通信或实车控制能力。

### 已配对手机能读取快照、电脑不能直接连接时

先执行上一节的只读检查。若无法连接、被拒绝或读不到有效字段，请先核实车机接口。以下流程不安装车机插件，也无法让没有快照接口的车辆产生读数。

1. 在 Mac 仓库根目录运行 `python3 tools/shortcuts/build_snapshot_export.py --sign`，将生成的 `src/out/cloud-check/途锐离线快照导出.shortcut` 隔空投送至 iPhone。它独立于只读检查，不会替换检查指令。
2. 停车并连接本车 CarPlay，确认手机自动校时正常。在 iPhone 上运行导出，选择“我的 iPhone”下的本地文件夹。文件包含手机时间、有效性标志及可用的门窗、后备箱、停车、车速、油量、续航、里程与温度字段。指令不定位、不调用云端、不读取密钥、不导出门锁候选码。文件含私人车况，请勿公开。
3. 将文本文件隔空投送到 Mac，在 cloud 目录预览。文件名按实际保存位置调整。

```sh
.venv/bin/python -m backend.import_snapshot "$HOME/Downloads/touareg-snapshot.txt"
```

4. 核对采集时间和读数后，只有明确要将本车真实数据写入私人车库时，才使用已配置的 CLOUD_URL 和 DEVICE_KEY 执行同一命令并追加 `--upload`。不使用车主密钥。上传走原有 HTTPS 设备接口，保留原采集秒，24 小时后过期，重复秒返回 409。此途径只传输一次快照，不能验证锁车后持续在线。

导出文件为固定字段顺序的 UTF-8 文本，首行为 TOUAREG-SNAPSHOT-1。导入器拒绝无时区时间、未知字段、异常数字格式、超长文件和没有可用读数的快照。字段转换失败时保留原文件并核对快捷指令的日期、数字本地化设置，不要手工补写读数。macOS 已签名，Python 测试根据快捷指令模板生成样例并写入临时测试库，验证延迟快照、无效分组、零油量及重复拒绝。常规 25 项测试通过，未在实际 iPhone 上运行，未上传生产数据。

### 实车反馈 · 两条 iPhone 指令均请求超时

车主已运行接口检查与离线导出，二者均在请求阶段超时。两者共用同一个 touareg.local:6001/snapshot 地址，未取得有效快照。这只验证了当时的访问方式未成功。该名称由本项目的 mDNS 服务提供，商业改装不一定提供相同服务。超时与云端登录、T-Box 或车辆外网能力无直接关系。

停车保持无线 CarPlay 连接，用同一台 iPhone 的 Safari 先打开 [默认车况服务首页](http://10.174.189.1:6001/)，再对照 [默认控制台首页](http://10.174.189.1:8080/)。只观察页面或错误，无需口令或操作。地址来自 [项目车况文档](../docs/09-Siri与家庭控车.md)，本车实际地址尚未确认。若两者均不可达，先向改装店确认是否有受支持的只读车况接口和相应地址，不据此推断主机被锁或直接刷机。


## Face ID / 通行密钥登录（WebAuthn）

登录后在「设置 → Face ID 登录」点「开启 Face ID 登录」，用当前手机的 Face ID / 设备密码注册一个
WebAuthn credential（服务器验证并保存 credential_id、公钥、sign_count；私钥只在系统钥匙串/设备）。
登录页随后出现「用 Face ID 登录」按钮：输入不带密码，navigator.credentials.get → 服务端校验
签名与 challenge → 建立同样的 viewer 会话。可添加多个 credential，移除则删掉全部。
WebAuthn 依赖 HTTPS + 正确 RP ID/origin：`PUBLIC_ORIGIN` 默认 `https://mytouareg.ishere.cn`，其
hostname 作为 RP ID；本地测试用 `PUBLIC_ORIGIN=http://localhost:8799`。依赖 `webauthn==3.1.0`
（py_webauthn），challenge 内存保存 5 分钟，一次性消费；user_verification 强制 required。
密码登录始终保留为回退。
