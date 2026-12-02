#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M5 对抗式回归：正例应 exit 0；阴性应 exit 1；neg7 双模式。"""
import os
import sys
import json
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CASE_DIR = os.path.join(HERE, "m5_cases")
VERIFIER = os.path.join(ROOT, "verify_anchors.py")

# (case_file, expected_exit, extra_args, label)
CASES = [
    ("pos1.json", 0, [], "正例：c1/s1、c2/s2 值一致，coverage=all → 通过"),
    ("pos2.json", 0, [], "正例：外部 url 源(expected_value=null)仅存在性 → 通过"),
    ("neg1.json", 1, [], "阴性：anchor 引用不存在的 source → 拦截"),
    ("neg2.json", 1, [], "阴性：source id 重复 → 拦截"),
    ("neg3.json", 1, [], "阴性：锚点漂移(c1 值20.10≠s1期望19.80) → 拦截"),
    ("neg4.json", 1, [], "阴性：coverage=all 但 s2 孤儿源(无人引用) → 拦截"),
    ("neg5.json", 1, [], "阴性：source kind 非法枚举 → 拦截"),
    ("neg6.json", 1, [], "阴性：两 claim 同锚 s1 但值冲突(漂移) → 拦截"),
    ("neg7.json", 0, [], "阴性：c2 断言无 anchor → 默认 W1 提示不拦截"),
    ("neg7.json", 1, ["--strict"], "阴性：neg7 + --strict → 升硬拦"),
]


def run():
    ok = True
    for fname, exp, extra, label in CASES:
        path = os.path.join(CASE_DIR, fname)
        cmd = [sys.executable, VERIFIER, "--claims", path] + extra
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            code = r.returncode
        except Exception as e:
            print(f"❌ {label}\n    运行异常: {e}")
            ok = False
            continue
        status = "✅" if code == exp else "❌"
        if code != exp:
            ok = False
        print(f"{status} [{code}/{exp}] {label}")
        if code != exp:
            print("    stdout:", r.stdout.strip().replace("\n", " | "))
            print("    stderr:", r.stderr.strip().replace("\n", " | "))
    return ok


if __name__ == "__main__":
    ok = run()
    print("\n=== M5 回归结果:", "全部通过 ✅" if ok else "存在失败 ❌", "===")
    sys.exit(0 if ok else 1)
