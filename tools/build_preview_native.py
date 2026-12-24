"""Build QNX binaries in an isolated Linux container. Never replace USB payloads."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from check_qnx_abi import parse_elf32

ROOT = Path(__file__).resolve().parents[1]
USB = ROOT / "USB/未选模块"
RENDER = USB / "VW_HUD_3_CarPlayCluster/Update/cl_render"
NETD = USB / "VW_WiFi_Dev/Update/touareg_netd"


def build(args, work):
    shutil.copytree(ROOT / "src", work / "src", ignore=shutil.ignore_patterns("out"))
    out = work / "src/out"
    out.mkdir()
    # Derive link-only exports from the known working renderer. Never ship the stubs.
    imports = parse_elf32(RENDER)["undef"]
    commands = []
    for prefix, lib in (("screen_", "libscreen.so.1"), ("egl", "libEGL.so.1"), ("gl", "libGLESv2.so.2")):
        names = sorted(n for n in imports if re.fullmatch(prefix + r"[A-Za-z0-9_]+", n))
        # GLES functions are resolved at runtime via eglGetProcAddress.
        if not names and prefix != "gl":
            raise ValueError("No imports for " + lib)
        (out / (lib + ".c")).write_text("".join(f"void {n}(void) {{}}\n" for n in names))
        commands.extend([
            f"clang --target=armv7a-none-eabi -fPIC -c src/out/{lib}.c -o src/out/{lib}.o",
            f"arm-linux-gnueabi-ld --hash-style=both -shared -soname {lib} -o src/out/{lib} src/out/{lib}.o",
        ])
    commands.append("sh src/build.sh")
    subprocess.run(["docker", "run", "--rm", "--network=none",
                    "-v", f"{work}:/work", "-v", f"{ROOT}/tools:/work/tools:ro",
                    "-v", f"{ROOT}/USB:/work/USB:ro", "-v", f"{args.qnx.resolve()}:/qnx:ro",
                    "-v", f"{args.screen.resolve()}:/screen:ro", "-w", "/work",
                    "-e", "QNX_TARGET=/qnx", "-e", "SCREEN_INC=/screen",
                    args.image, "sh", "-ec", "\n".join(commands)], check=True)
    subprocess.run(["python3", ROOT / "tools/check_qnx_abi.py", out / "cl_render",
                    out / "touareg_netd", out / "cl_probe.so", out / "clusterd"], check=True)
    for original in (RENDER, NETD):
        binary = out / original.name
        added = set(parse_elf32(binary)["undef"]) - set(parse_elf32(original)["undef"])
        if added:
            raise ValueError(f"{binary.name}: review additional imports {sorted(added)}")
    args.dest.mkdir(parents=True, exist_ok=False)
    for original in (RENDER, NETD):
        shutil.copy2(out / original.name, args.dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("qnx", "screen", "dest"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--image", default="touareg-qnx-build:local")
    with tempfile.TemporaryDirectory(dir="/private/tmp" if Path("/private/tmp").exists() else "/tmp") as tmp:
        build(parser.parse_args(), Path(tmp))
