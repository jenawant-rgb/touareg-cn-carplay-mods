"""Build the standalone diagnostic stick with the local QNX SDK and Docker image."""
from pathlib import Path
import os
import subprocess
import zipfile

here = Path(__file__).resolve().parent
root = here.parents[1]
out = root / "src/out/cloud-check"
out.mkdir(parents=True, exist_ok=True)
sdk = Path(os.environ["QNX_TARGET"]).resolve(strict=True)
binary = out / "garage_check"
subprocess.run(["python3", "tools/check_qnx_sh.py", str(here / "failsafe.sh")], cwd=root, check=True)
subprocess.run([
    "docker", "run", "--rm", "--network=none",
    "-v", f"{here}:/src:ro", "-v", f"{root}/src/common:/common:ro",
    "-v", f"{out}:/out", "-v", f"{sdk}:/qnx:ro", "touareg-qnx-build:local", "sh", "-ec",
    """
L=/qnx/armle-v7/lib
clang --target=armv7a-none-eabi -mfloat-abi=softfp -mfpu=neon -mthumb -fPIC -O2 -D__QNX__ -D__QNXNTO__ -D__ARM__ -D__LITTLEENDIAN__ -nostdinc -I/common -isystem $(clang -print-resource-dir)/include -isystem /qnx/usr/include -fno-stack-protector -Wall -Wextra -c /src/garage_check.c -o /tmp/garage_check.o
arm-linux-gnueabi-ld --hash-style=both -o /out/garage_check --dynamic-linker=/usr/lib/ldqnx.so.2 $L/crt1.o $L/crti.o $L/crtbegin.o -L$L /tmp/garage_check.o -lsocket -lc $L/crtend.o $L/crtn.o
arm-linux-gnueabi-strip /out/garage_check
"""], check=True)
subprocess.run(["python3", "tools/check_qnx_abi.py", str(binary)], cwd=root, check=True)
archive = out / "Touareg-Cloud-Check.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
    for f in (here / "failsafe.sh", binary, here / "README.txt"):
        z.write(f, f.name)
    z.writestr("GARAGE.CHK", "MH2p Cloud Check v1\n")
    for name in ("ONLINE", "WATCH"):
        z.writestr(name + ".OFF", f"Rename to {name}.ON to enable. See README.txt.\n")
print(archive)
