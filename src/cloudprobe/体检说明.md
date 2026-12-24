# 体检说明（商改残留排查）

这份说明对应项目里的 `tools/shop-recovery/VW_ShopAudit` 模块。

## 先看这一条

体检脚本自身严格只读，不会改动车机文件。**但它要通过 ModKit 的 U 盘
Update 阶段运行**：只要启用了 `Data` / `Meta`，安装流程本身就可能写入
ModKit 常驻目录并替换服务启动入口。所以它不是“完全零写入”的检查，
不能因为只放体检模块就认为没有风险。

## 它查什么

`VW_ShopAudit` 会把只读扫描结果写到 U 盘
`ShopAudit/audit_N/REPORT.txt`，包括：

- `servicemgrmibhigh` / `servicemgrmibhigh0` 是否为原厂 ELF、是否缺失
- `servicemgrmibhigh_orgapp`、`dio_manager.org` 等商业双件套替换痕迹
- `.j`、`challenge.pub`、`autorunner`、可疑开机脚本和残留 SSH 公钥
- 是否存在定时还原或循环杀 `sshd` 的改装店脚本

## 结果怎么处理

- 有 `WARN: suspected shop`、`servicemgrmibhigh0 is MISSING`、
  `dio_manager.org` 等告警时，**不要连续重刷，也不要只改/删
  `servicemgrmibhigh`**。
- 报告显示是商业变体时，按项目文档处理：
  - 变体 A（`servicemgrmibhigh` 被底层定时还原、`servicemgrmibhigh0`
    与 `dio_manager` 为原厂 ELF）：使用 `VW_ShopBypassA`；
  - 变体 B（`servicemgrmibhigh_orgapp` + `dio_manager.org`）：
    使用 `VW_ShopTakeover`；
  - 两者都有对应回滚工具 `VW_ShopBypassARollback` / `VW_ShopRollback`。
- 不建议手写 `Post/install.sh` 改启动入口，也不要把闭源 `.j` 强拉回启动链。

## 体检盘怎么用

1. 用另一个**空白 FAT32 U 盘**，把体检盘包的全部内容解压到根目录，
   根目录应直接看到 `Data`、`Meta`、`Mods`。
2. **用 macOS 解压后，先清掉 AppleDouble 隐藏文件**（`._*`）。本例曾在
   U 盘上出现 34 个 `._*`（包括 `Meta/._auto.mnf`），车机随即提示
   “软件更新失败。请稍后重试”，`Logs/` 里没有生成任何模块日志。
   在终端执行 `dot_clean -m /Volumes/你的U盘名`，或删除全部 `._*` 和
   `__MACOSX`；确认清理干净后再拔盘。Windows 电脑解压通常不会有这个问题。
3. 在通风处**启动发动机并保持运转**，停稳、P 挡；把 U 盘插入前排数据 USB 口（不要用后排
   充电口、转接头或延长线）。
4. **插盘后不要手动进「软件更新」菜单点设备**：等约 10 秒车机应自动重启
   并开始执行；过程中不要拔盘、断电或熄火。等屏幕提示可移除介质后再拔盘。
5. 完成后把 U 盘拿回电脑，查看 `ShopAudit/audit_N/REPORT.txt`。
   不要公开整个 U 盘或原始日志；先自己检查是否含 VIN、位置、设备名。
6. 看完报告再决定是否继续安装 `mytouareg-cloudprobe-usb.zip`。
   两者不要放在同一只 U 盘或同一次刷机里。

## 官方原文

- 项目仓库 `docs/07-无线控制台与SSH开发.md` 第 12 节：「已改装车与二手车
  冲突排查（改装店锁死入口与残留公钥）」
- 项目仓库 `tools/shop-recovery/README.md`

请以仓库原文和该模块的 `install.sh` 为准。本说明只是现场操作摘要。
