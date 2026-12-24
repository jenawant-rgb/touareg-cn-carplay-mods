#!/usr/bin/env python3
"""Assemble the three-part minimal probe USB package.

Inputs are the repository ModKit base, the existing VW_VoiceClimate module and
VW_CloudProbe. The generated package contains a secret device token; it lives
only in ignored src/out and must never be committed or shared.
"""

import argparse
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
USB = ROOT / "USB"
MODULES = USB / "未选模块"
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
    parser = argparse.ArgumentParser()
    parser.add_argument("--token-file", type=Path, required=True)
    args = parser.parse_args()

    token = args.token_file.read_text().strip()
    if len(token) < 32 or not all(c in "0123456789abcdef" for c in token):
        raise SystemExit("token must be the 64-hex DEVICE_KEY")

    usb = OUT / "usb"
    if usb.exists():
        shutil.rmtree(usb)
    usb.mkdir(parents=True)

    copy(USB / "Data", usb / "Data")
    copy(USB / "Meta", usb / "Meta")
    shutil.copy2(USB / "smartphone_env.awk", usb / "smartphone_env.awk")
    copy(USB / "Logs", usb / "Logs")

    mods = usb / "Mods"
    copy(MODULES / "VW_VoiceClimate", mods / "VW_VoiceClimate")
    # QNX cp -rf reported "Filename too long" for the longer
    # Mods/VW_CloudProbe/Persist path. The short on-disk name keeps the same
    # module content while avoiding that path through the ModKit updater.
    copy(MODULES / "VW_CloudProbe", mods / "VW_CP")
    conf = mods / "VW_CP/Update/probe.conf"
    template = (ROOT / "src/cloudprobe/probe.conf.example").read_text()
    if "REPLACE_WITH_DEVICE_KEY" not in template:
        raise SystemExit("probe.conf template has no token placeholder")
    conf.write_text(template.replace("REPLACE_WITH_DEVICE_KEY", token), encoding="utf-8")
    conf.chmod(0o600)
    shutil.copy2(ROOT / "src/cloudprobe/体检说明.md", usb / "体检说明.md")

    (usb / "请先读我.txt").write_text(
        "云·途锐 · 最小安装盘\n"
        "================================\n\n"
        "本盘只安装 ModKit 底座、VW_VoiceClimate（只读车况源）和 VW_CloudProbe\n"
        "（探针/上传）。不含 HUD、仪表、全屏 CarPlay 或控车功能。\n\n"
        "探针模块在 Mods/VW_CP，日志名为 VW_CP.log（避免 QNX 长路径复制失败）。\n\n"
        "风险：它会安装 ModKit 底座并接替启动入口。你的车此前刷过改装店的\n"
        "无线/全屏 CarPlay，请先读同目录的《体检说明.md》；建议先用单独的\n"
        "mytouareg-shopaudit-usb.zip 体检盘，再使用本盘。不要与其他功能盘混用。\n\n"
        "使用：将压缩包内容完整解压到空白 FAT32 U 盘根目录，根目录应直接看到\n"
        "Data、Meta、Mods、smartphone_env.awk 和本文件。\n"
        "macOS 解压后先运行 dot_clean -m /Volumes/你的U盘名（或删掉全部 ._* 隐藏文件），\n"
        "否则车机会报“软件更新失败”。然后在通风处启动发动机并保持运转，\n"
        "停稳挂 P 挡插前排数据 USB 口，等约 10 秒自动重启安装（不要手动点软件更新菜单）。\n"
        "安装过程中不要拔盘、断电或操作其他功能。\n\n"
        "完成后：把 U 盘拿回电脑，查看 Logs/VW_CloudProbe.log 和\n"
        "Logs/VW_VoiceClimate.log；只把与错误有关的行发回，不要把整个 U 盘、\n"
        "probe.conf（含设备凭据）或任何 backup 目录发给别人。\n",
        encoding="utf-8",
    )

    archive = OUT / "mytouareg-cloudprobe-usb.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(usb.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(usb).as_posix())
    print(archive)


if __name__ == "__main__":
    main()
