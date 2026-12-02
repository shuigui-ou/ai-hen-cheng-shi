#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
stop_gate.py — 「AI很诚实」Stop 闸门（交付前硬闸，opt-out 默认开）

挂在 harness 的 Stop 事件上。当 agent 想停（交付结论）时触发：
  - 读 stdin JSON（含 session_id / cwd）。
  - 若全局豁免标记存在（~/.workbuddy/ai-honest/DISABLED）→ 直接放行（用户手动总开关关闭）。
  - 否则默认强制：调用 verify_session.py：
        * 返回码 2（校验未过）→ 输出 {"decision":"block","reason":...}
          强制 agent 继续干活、不许停，直到清单/声明通过。
        * 返回码 0 → 放行。

注：这是 harness 级机械强制——agent 无法绕过（它不能阻止 Stop 钩子执行）。
"""
import sys
import os
import json
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # hooks/ 的父目录 = 项目根


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    session = data.get("session_id") or data.get("sessionId")
    cwd = data.get("cwd") or os.getcwd()
    # 全局豁免标记：存在则全部放行（用户手动总开关关闭）
    disabled = os.path.expanduser("~/.workbuddy/ai-honest/DISABLED")
    if os.path.exists(disabled):
        sys.exit(0)

    p = subprocess.run(
        [sys.executable, os.path.join(ROOT, "verify_session.py"),
         "--session", session or "", "--project", cwd],
        capture_output=True, text=True,
    )
    if p.returncode == 2:
        msg = (p.stdout or p.stderr).strip()
        print(json.dumps({
            "decision": "block",
            "reason": "AI很诚实：交付前校验未通过，须修正后再停。\n" + msg,
        }, ensure_ascii=False))
    # 无论放行/拦截，退出 0（阻断与否由 stdout 的 decision 决定）
    sys.exit(0)


if __name__ == "__main__":
    main()
