#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""将 AI很诚实 的 Stop + PreToolUse 闸门合并进全局 ~/.workbuddy/settings.json。
保留已有条目（含系统 guard.js 的 PreToolUse）；若已存在 gate 命令则跳过，避免重复。"""
import json
import os

SETTINGS = os.path.expanduser("~/.workbuddy/settings.json")
PY = "~/.workbuddy/binaries/python/versions/3.13.12/python3"
SKILL = "<SKILL_DIR>"
STOP_CMD = "%s %s/hooks/stop_gate.py" % (PY, SKILL)
PRETOOL_CMD = "%s %s/hooks/pretool_gate.py" % (PY, SKILL)


def has_cmd(hook_list, needle):
    for entry in hook_list:
        for h in entry.get("hooks", []):
            if needle in h.get("command", ""):
                return True
    return False


def main():
    with open(SETTINGS, encoding="utf-8") as f:
        cfg = json.load(f)
    hooks = cfg.setdefault("hooks", {})

    added = []
    if not has_cmd(hooks.get("Stop", []), "stop_gate.py"):
        hooks.setdefault("Stop", []).append({
            "hooks": [{"type": "command", "command": STOP_CMD, "timeout": 10}]
        })
        added.append("Stop")
    if not has_cmd(hooks.get("PreToolUse", []), "pretool_gate.py"):
        hooks.setdefault("PreToolUse", []).append({
            "matcher": "Write|Edit|NotebookEdit",
            "hooks": [{"type": "command", "command": PRETOOL_CMD, "timeout": 10}]
        })
        added.append("PreToolUse")

    with open(SETTINGS, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    print("MERGED OK. 新增闸门: %s" % (added or "无（已存在）"))
    print("Stop 条目数: %d, PreToolUse 条目数: %d"
          % (len(hooks.get("Stop", [])), len(hooks.get("PreToolUse", []))))


if __name__ == "__main__":
    main()
