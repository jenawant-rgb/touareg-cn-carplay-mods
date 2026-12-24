"""Build an iPhone check for the project's CarPlay-only read interface."""

import argparse
from pathlib import Path
import plistlib
import subprocess
import tempfile

from build_ota_shortcut import (
    action_output,
    get_dict_val_action,
    new_uuid,
    token_attach,
    token_string,
)

URL = "http://touareg.local:6001/snapshot"


def workflow():
    actions = []

    def add(kind, **params):
        actions.append(
            {
                "WFWorkflowActionIdentifier": "is.workflow.actions." + kind,
                "WFWorkflowActionParameters": params,
            }
        )

    http, data = new_uuid(), new_uuid()
    add(
        "downloadurl",
        UUID=http,
        CustomOutputName="本地响应",
        WFURL=URL,
        WFHTTPMethod="GET",
    )
    add(
        "detect.dictionary",
        UUID=data,
        CustomOutputName="车辆快照",
        WFInput=token_attach(action_output(http, "本地响应")),
    )
    source = action_output(data, "车辆快照")
    parts = ["以下仅表示数据是否有效，不能代表门窗开关或锁车状态。\n"]
    for key, title in (
        ("dashValid", "仪表数据"),
        ("airOpeningsKnown", "车门、车窗及天窗"),
        ("trunkKnown", "后备箱"),
    ):
        uid = new_uuid()
        actions.append(get_dict_val_action(uid, title, source, key))
        parts.extend(["\n" + title + "  ", action_output(uid, title)])
    parts.append("\n\n真或 1 表示有效，假或 0 表示无效，空白表示未知。未上传数据。")
    add(
        "alert",
        WFAlertActionTitle="途锐 · 车况接口检查",
        WFAlertActionMessage=token_string(parts),
        WFAlertActionCancelButtonShown=False,
    )
    add("exit")
    return {
        "WFWorkflowClientVersion": "2605.0.5",
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowHasOutputFallback": False,
        "WFWorkflowHasShortcutInputVariables": False,
        "WFWorkflowIcon": {
            "WFWorkflowIconGlyphNumber": 59722,
            "WFWorkflowIconStartColor": 463140863,
        },
        "WFWorkflowImportQuestions": [],
        "WFWorkflowInputContentItemClasses": ["WFStringContentItem"],
        "WFWorkflowOutputContentItemClasses": [],
        "WFWorkflowTypes": [],
        "WFWorkflowActions": actions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sign", action="store_true")
    args = parser.parse_args()
    emit(workflow(), "snapshot-check.plist", "途锐车况接口检查.shortcut", args.sign)


def emit(payload, plist_name, filename, sign):
    out = Path(__file__).resolve().parents[2] / "src/out/cloud-check"
    out.mkdir(parents=True, exist_ok=True)
    plist = out / plist_name
    plist.write_bytes(plistlib.dumps(payload, fmt=plistlib.FMT_BINARY))
    subprocess.run(["plutil", "-lint", str(plist)], check=True)
    if sign:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "unsigned.shortcut"
            source.write_bytes(plist.read_bytes())
            signed = Path(tmp) / filename
            subprocess.run(
                [
                    "shortcuts",
                    "sign",
                    "-m",
                    "anyone",
                    "-i",
                    str(source),
                    "-o",
                    str(signed),
                ],
                check=True,
            )
            payload = signed.read_bytes()
            if not payload.startswith(b"AEA1"):
                raise ValueError("Unrecognized signed file")
            (out / signed.name).write_bytes(payload)
            print(out / signed.name)


if __name__ == "__main__":
    main()
