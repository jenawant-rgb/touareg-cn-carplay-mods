#!/usr/bin/env python3
"""Build the VW_CloudProbe QNX ARMv7 executable in the existing local SDK image."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "USB/未选模块/VW_CloudProbe/Update/cloudprobe"


def main():
    qnx = Path(
        os.environ.get(
            "QNX_TARGET", "/private/tmp/touareg-qnx65/sdp/target/qnx6"
        )
    ).resolve(strict=True)
    image = os.environ.get("QNX_BUILD_IMAGE", "touareg-qnx-build:local")
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    script = """
set -eu
L=/qnx/armle-v7/lib
CF="--target=armv7a-none-eabi -mfloat-abi=softfp -mfpu=neon -mthumb -fPIC -O2 \
  -D__QNX__ -D__QNXNTO__ -D__ARM__ -D__LITTLEENDIAN__ -nostdinc \
  -I/common -isystem $(clang -print-resource-dir)/include -isystem /qnx/usr/include \
  -fno-stack-protector"

M=/src/third_party/mbedtls
mkdir -p /tmp/mb
for f in $M/library/*.c; do
  clang $CF -w -I$M/include -I$M/library -c "$f" -o "/tmp/mb/$(basename "$f" .c).o"
done

clang $CF -Wall -Wextra -Werror -DCLOUDPROBE_TLS -I$M/include -I$M/library \
  -c /src/cloudprobe.c -o /tmp/cloudprobe.o
arm-linux-gnueabi-ld --hash-style=both -o /out/cloudprobe \
  --dynamic-linker=/usr/lib/ldqnx.so.2 $L/crt1.o $L/crti.o $L/crtbegin.o \
  -L$L /tmp/cloudprobe.o /tmp/mb/*.o -lsocket -lc $L/crtend.o $L/crtn.o
arm-linux-gnueabi-strip /out/cloudprobe
"""
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "-v",
            f"{ROOT / 'src/cloudprobe'}:/src:ro",
            "-v",
            f"{ROOT / 'src/common'}:/common:ro",
            "-v",
            f"{qnx}:/qnx:ro",
            "-v",
            f"{TARGET.parent}:/out",
            image,
            "sh",
            "-ec",
            script,
        ],
        check=True,
    )
    subprocess.run(
        [sys.executable, str(ROOT / "tools/check_qnx_abi.py"), str(TARGET)],
        cwd=ROOT,
        check=True,
    )
    print(TARGET)


if __name__ == "__main__":
    main()
