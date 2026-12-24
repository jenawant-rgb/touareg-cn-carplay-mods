"""Run on a Mac with ksh and cc. All startup tests use a stub, never the network."""
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

here = Path(__file__).resolve().parent


class Check(unittest.TestCase):
    def test_startup(self):
        for online, watch in [(False, False), (True, False), (False, True), (True, True)]:
            with self.subTest(online=online, watch=watch), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                entry = root / "failsafe.sh"
                script = (here / entry.name).read_text().replace("/fs/usb0_0/failsafe.sh", str(entry))
                entry.write_text(script.replace("sleep 45", ":").replace("sleep 30", ":"))
                helper = root / "garage_check"
                helper.write_text('#!/bin/sh\necho "MODE-$1"\n')
                helper.chmod(0o755)
                log = root / "REPORT/RESULT.txt"
                def start():
                    subprocess.run(["ksh", str(entry)], check=True)
                start()
                self.assertFalse(log.exists())
                (root / "GARAGE.CHK").touch()
                if online:
                    (root / "ONLINE.ON").touch()
                if watch:
                    (root / "WATCH.ON").touch()
                start()
                for _ in range(250):
                    if "检测结束 车机" in log.read_text().replace("基础检测结束", ""):
                        break
                    time.sleep(.02)
                else:
                    self.fail(log.read_text())
                report = log.read_text()
                self.assertEqual(report.count("MODE-local"), 2)
                self.assertEqual(report.count("MODE-online"), int(online))
                self.assertEqual(report.count("MODE-clock"), 20 if watch else 0)
                start()
                self.assertEqual(report, log.read_text())

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "sample.c"
            exe = src.with_suffix("")
            src.write_text('#define main check_main\n#include "garage_check.c"\n#undef main\n'
                           'int main(int argc,char **argv){if(argc!=2)return 1;summarize(argv[1]);return 0;}')
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-I", str(here), str(src), "-o", str(exe)], check=True)
            def sample(data):
                return subprocess.check_output([str(exe), data], text=True)
            data = sample('{"dashValid":true,"fuelPct":0,"airOpeningsKnown":true,"doorsOpen":false,"vin":"PRIVATE"}')
            self.assertIn("油量：有有效数据", data)
            self.assertIn("车门组：有有效数据", data)
            self.assertIn("门锁：未见", data)
            self.assertNotIn("PRIVATE", data)
            data = sample('{"dashValid":true,"fuelPct":-1,"doorsOpen":false,"locked":false}')
            self.assertIn("车门组：未知", data)
            self.assertIn("油量：未知", data)
            self.assertIn("门锁：发现候选", data)
            self.assertIn("未识别", sample('{}'))


if __name__ == "__main__":
    unittest.main()
