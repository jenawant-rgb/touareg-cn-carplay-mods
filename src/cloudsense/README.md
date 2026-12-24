# VW_CloudSense（云·途锐 轻量模式采集骨架）

状态：**轻量模式已通过真 U 盘/实车验证（2026-12-24）**。

- 目标：只装云·途锐时，从只读 DSI 提供云端「车况」页面需要的字段。
- 当前：`vwcs.Activator` 每 30 s 调用一次移植的 `DsiAllVoProbe.runProbe`，
  原始 JSON 写到 `/tmp/cloudsense_probe.json`；`CloudSenseSnapshot.build()` 会把它
  映射为 `/tmp/cloudsense_snapshot.json`（与 `/snapshot` 同 schema，未确认字段为 null）。
  映射仍是 first-pass：用 Mock-DSI 样本跑通过，但没有实车确认。
- 已有 `USB/未选模块/VW_CloudSense/Update` 安装脚本（OSGi slot 97），实车 bundle 97 已加载；
- 仍是每 30s 临时全量体检（功能可用，但不是最终低开销订阅）；
- 设计、页面验收字段和待确认的 lock 语义见 `docs/10-云·途锐.md`。
- 构建：`JDK8=/path/to/jdk8 ./build.sh` → `out/VWCloudSense.jar`（J9 门禁通过）。

实车 `/probe_all_vo` 与云端端到端验证已经完成（见 docs/10 §13–15）；后续优化为长期低开销订阅。

离线回归：`test/vwcs/CloudSenseSnapshotTest.java` + `test/testdata/probe_all_vo_mock.json`
（来自现有 VoiceClimate Mock-DSI E2E 运行，非实车数据）。期望：四轮胎压、
门/窗/天窗、门锁、后备箱等字段被识别；车速/油量等 mock 未推送的值为 null。
