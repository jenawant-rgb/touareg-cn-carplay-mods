"""Export a short allowlist, with the phone's time, for offline Mac review."""

import argparse

from build_ota_shortcut import (
    action_output,
    get_dict_val_action,
    new_uuid,
    token_attach,
    token_string,
)
from build_snapshot_check import workflow as check_workflow, emit

FIELDS = (
    "dashValid",
    "airOpeningsKnown",
    "trunkKnown",
    "doorsOpen",
    "windowsOpen",
    "roofOpen",
    "trunkOpen",
    "parked",
    "fuelPct",
    "rangeKm",
    "speedKmh",
    "odoKm",
    "outsideTempC",
    "cabinTempC",
)


def workflow():
    wf = check_workflow()
    download, decode = wf["WFWorkflowActions"][:2]
    actions = []
    wf["WFWorkflowActions"] = actions

    def add(kind, label, **params):
        uid = new_uuid()
        actions.append(
            {
                "WFWorkflowActionIdentifier": "is.workflow.actions." + kind,
                "WFWorkflowActionParameters": dict(
                    UUID=uid, CustomOutputName=label, **params
                ),
            }
        )
        return action_output(uid, label)

    now = add("date", "手机时间", WFDateActionMode="Current Date")
    timestamp = add(
        "format.date",
        "采集时间",
        WFInput=token_attach(now),
        WFDateFormatStyle="Custom",
        WFDateFormat="yyyy-MM-dd'T'HH:mm:ssXXX",
    )
    actions.extend([download, decode])
    params = decode["WFWorkflowActionParameters"]
    source = action_output(params["UUID"], params["CustomOutputName"])
    parts = ["TOUAREG-SNAPSHOT-1\ncaptured=", timestamp]
    for key in FIELDS:
        uid = new_uuid()
        actions.append(get_dict_val_action(uid, key, source, key))
        parts.extend(["\n" + key + "=", action_output(uid, key)])
    text = add("gettext", "途锐离线快照", WFTextActionText=token_string(parts))
    named = add(
        "setitemname",
        "快照文件",
        WFInput=token_attach(text),
        WFName="touareg-snapshot.txt",
    )
    add(
        "documentpicker.save",
        "选择本地保存位置",
        WFAskWhereToSave=True,
        WFSaveFileOverwrite=False,
        WFInput=token_attach(named),
    )
    add("exit", "结束")
    return wf


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sign", action="store_true")
    emit(
        workflow(),
        "snapshot-export.plist",
        "途锐离线快照导出.shortcut",
        parser.parse_args().sign,
    )
