"""Regression checks for the standalone iPhone diagnostic, no network required."""

from pathlib import Path
import plistlib
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shortcuts"))
from build_snapshot_check import workflow  # noqa: E402


class SnapshotShortcut(unittest.TestCase):
    def test_read_only_scope(self):
        data = plistlib.loads(plistlib.dumps(workflow(), fmt=plistlib.FMT_BINARY))
        steps = data["WFWorkflowActions"]
        self.assertEqual(
            [s["WFWorkflowActionIdentifier"] for s in steps],
            [
                "is.workflow.actions." + a
                for a in [
                    "downloadurl",
                    "detect.dictionary",
                    "getvalueforkey",
                    "getvalueforkey",
                    "getvalueforkey",
                    "alert",
                    "exit",
                ]
            ],
        )
        req, source, *fields, alert, _ = [
            s["WFWorkflowActionParameters"] for s in steps
        ]
        self.assertEqual(req["WFHTTPMethod"], "GET")
        self.assertEqual(req["WFURL"], "http://touareg.local:6001/snapshot")
        self.assertEqual(
            set(req), {"WFURL", "WFHTTPMethod", "UUID", "CustomOutputName"}
        )
        self.assertEqual(source["WFInput"]["Value"]["OutputUUID"], req["UUID"])
        self.assertEqual(
            [x["WFDictionaryKey"] for x in fields],
            ["dashValid", "airOpeningsKnown", "trunkKnown"],
        )
        for f in fields:
            self.assertEqual(f["WFInput"]["Value"]["OutputUUID"], source["UUID"])
        message = alert["WFAlertActionMessage"]["Value"]
        refs = message["attachmentsByRange"]
        self.assertEqual(
            {v["OutputUUID"] for v in refs.values()}, {f["UUID"] for f in fields}
        )
        for key in refs:
            offset = int(key[1:].split(",")[0]) * 2
            self.assertEqual(
                message["string"].encode("utf-16-le")[offset : offset + 2], b"\xfc\xff"
            )


if __name__ == "__main__":
    unittest.main()
