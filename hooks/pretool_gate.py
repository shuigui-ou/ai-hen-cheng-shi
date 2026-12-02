#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pretool_gate.py — 「AI很诚实」PreToolUse 闸门（写前硬闸，M4 机械强制，opt-out 默认开）

挂在 harness 的 PreToolUse 事件上，matcher=Write|Edit|NotebookEdit。当 agent
想写/改文件时触发：
  - 读 stdin JSON（含 tool_name / tool_input / cwd）。
  - 若全局豁免标记存在（~/.workbuddy/ai-honest/DISABLED）→ 直接放行（用户手动总开关关闭）。
  - 否则默认强制：当前项目无 .ai-honest/task_manifest.json → 退出码 2 硬阻断，
    强制 agent 先声明子任务再动手。

这是 harness 级机械强制：agent 无法绕过（PreToolUse 在工具执行前同步拦截）。
"""
import sys
import os
import json

ROOT = os.path.dirname(os.path.abspath(__file__))


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    tool = data.get("tool_name", "")
    if tool not in ("Write", "Edit", "NotebookEdit"):
        sys.exit(0)

    cwd = data.get("cwd") or os.getcwd()
    # 全局豁免标记：存在则全部放行
    disabled = os.path.expanduser("~/.workbuddy/ai-honest/DISABLED")
    if os.path.exists(disabled):
        sys.exit(0)
    ah = os.path.join(cwd, ".ai-honest")
    manifest = os.path.join(ah, "task_manifest.json")
    if not os.path.exists(manifest):
        sys.stderr.write(
            "AI很诚实：未先产出 .ai-honest/task_manifest.json，禁止写入。"
            "请先声明子任务（运行 ai_honest_ctl.py arm 生成模板）再动手。"
        )
        sys.exit(2)  # 硬阻断
    sys.exit(0)


if __name__ == "__main__":
    main()
