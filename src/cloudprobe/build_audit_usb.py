#!/usr/bin/env python3
"""Assemble a separate audit-only USB package (ModKit base + VW_ShopAudit)."""

import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
USB = ROOT / "USB"
OUT = ROOT / "src/out/cloud-probe"


def copy(src: Path, dst: Path):
    if not src.is_dir():
        raise SystemExit(f"missing directory: {src}")
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns("._*", ".DS_Store", "__pycache__", "*.pyc"),
    )


def main():
    usb = OUT / "audit-usb"
    if usb.exists():
        shutil.rmtree(usb)
    usb.mkdir(parents=True)
    copy(USB / "Data", usb / "Data")
    copy(USB / "Meta", usb / "Meta")
    shutil.copy2(USB / "smartphone_env.awk", usb / "smartphone_env.awk")
    copy(USB / "Logs", usb / "Logs")
    copy(ROOT / "tools/shop-recovery/VW_ShopAudit", usb / "Mods/VW_ShopAudit")
    shutil.copy2(ROOT / "src/cloudprobe/体检说明.md", usb / "体检说明.md")
    (usb / "请先读我.txt").write_text(
        "途锐 · 商改残留体检盘\n"
        "=======================\n\n"
        "本盘只放 ModKit 底座 + VW_ShopAudit。VW_ShopAudit 脚本自身严格只读，\n"
        "但通过 ModKit U 盘 Update 运行，底座仍会写启动入口和常驻目录。\n"
        "完整说明见同目录《体检说明.md》。\n\n"
        "将压缩包解压到空白 FAT32 U 盘根目录，根目录应直接看到 Data、Meta、Mods。\n"
        "macOS 解压后先运行 dot_clean -m /Volumes/你的U盘名 清掉 ._* 隐藏文件；\n"
        "然后在通风处启动发动机并保持运转、停稳挂 P 挡，插前排数据 USB 口；\n"
        "等约 10 秒自动重启安装（不要手动点软件更新菜单）。\n"
        "完成后把 U 盘拿回电脑，看 ShopAudit/audit_N/REPORT.txt。\n"
        "不要公开整个 U 盘或原始报告。看完报告后，才决定是否使用\n"
        "mytouareg-cloudprobe-usb.zip。\n",
        encoding="utf-8",
    )
    archive = OUT / "mytouareg-shopaudit-usb.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(usb.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(usb).as_posix())
    print(archive)


if __name__ == "__main__":
    main()
