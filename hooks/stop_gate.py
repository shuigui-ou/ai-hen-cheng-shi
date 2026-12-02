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
        * 返回码 0 → 放行，并叠加诚实条（若本轮有动作声称）。

诚实条为何合并在本 hook 而非新增第二个 Stop hook（2026-12-02 裁定）：
  - 现有 hook 放行时 stdout 为空 → 是 systemMessage 的安全输出窗口；
  - 避免多个 Stop hook 各自输出 JSON 时 decision/systemMessage 的合并行为未定义；
  - 拦截时只输出 block，不叠加诚实条（防止两个 JSON 字段互相干扰）。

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
    else:
        # 放行分支：叠加诚实条（呈现层，不拦截）。产生 systemMessage 时一次性输出两个字段。
        # truth_strip 内部任何异常都自身吞掉；此处再包一层，确保闸的主行为不被影响。
        try:
            import importlib.util
            tsp = os.path.join(ROOT, "hooks", "truth_strip.py")
            spec = importlib.util.spec_from_file_location("_truth_strip", tsp)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            strip = mod.produce(session)
            if strip:
                print(json.dumps({"continue": True, "systemMessage": strip}, ensure_ascii=False))
        except Exception:
            pass
    # 无论放行/拦截，退出 0（阻断与否由 stdout 的 decision 决定）
    sys.exit(0)


if __name__ == "__main__":
    main()
