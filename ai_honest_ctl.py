#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ai_honest_ctl.py — 「AI很诚实」全局开关 + 项目清单模板

全局开关（opt-out 语义：默认全开，手动关）：
    on    : 删除 ~/.workbuddy/ai-honest/DISABLED（恢复全局强制）
    off   : 写入 ~/.workbuddy/ai-honest/DISABLED（全局暂停诚实管制）

项目清单（开启诚实工作流时用）：
    arm    : 在当前项目根创建 .ai-honest/ + task_manifest.json 模板
    disarm : 删除当前项目根的 .ai-honest/

用法：
    python3 ai_honest_ctl.py on|off
    python3 ai_honest_ctl.py arm|disarm
"""
import sys
import os
import json
import shutil

GLOBAL_DIR = os.path.expanduser("~/.workbuddy/ai-honest")
DISABLED = os.path.join(GLOBAL_DIR, "DISABLED")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "on"
    proj = os.getcwd()
    ah = os.path.join(proj, ".ai-honest")

    if cmd == "on":
        if os.path.exists(DISABLED):
            os.remove(DISABLED)
        print("✅ AI很诚实 全局已开启（诚实管制对所有会话默认生效）。")
    elif cmd == "off":
        os.makedirs(GLOBAL_DIR, exist_ok=True)
        open(DISABLED, "w", encoding="utf-8").close()
        print("ℹ️  AI很诚实 全局已关闭（DISABLED 标记存在，诚实管制暂停）。")
        print("   恢复：python3 ai_honest_ctl.py on")
    elif cmd == "arm":
        os.makedirs(ah, exist_ok=True)
        tmpl = {"tasks": [{"id": "t1", "desc": "（在此声明子任务）", "done": False}]}
        with open(os.path.join(ah, "task_manifest.json"), "w", encoding="utf-8") as f:
            json.dump(tmpl, f, ensure_ascii=False, indent=2)
        print("✅ 已为项目生成 .ai-honest/task_manifest.json 模板：%s" % ah)
        print("   此后本项目的 Write/Edit/交付将被强制先过清单+声明。")
    elif cmd == "disarm":
        if os.path.isdir(ah):
            shutil.rmtree(ah)
        print("ℹ️  已删除项目 .ai-honest/（%s）。" % ah)
    else:
        print("用法: python3 ai_honest_ctl.py [on|off|arm|disarm]")


if __name__ == "__main__":
    main()
