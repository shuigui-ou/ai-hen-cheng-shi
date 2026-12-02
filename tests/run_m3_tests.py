#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M3 对抗式回归：正例/弱锚定应 exit 0；零锚定应 exit 1；短指令降级提示。"""
import os
import sys
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CASE_DIR = os.path.join(HERE, "m3_cases")
VERIFIER = os.path.join(ROOT, "verify_intent.py")

# (instr_file, resp_file, expected_exit, label)
CASES = [
    ("pos1_instr.txt", "pos1_resp.txt", 0, "正例：回应含指令≥6字符原文片段 → 锚定通过"),
    ("pos2_instr.txt", "pos2_resp.txt", 0, "正例：引号引原话片段 → 锚定通过"),
    ("neg1_instr.txt", "neg1_resp.txt", 1, "阴性：零锚定(好已完成该任务) → 硬拦"),
    ("neg2_instr.txt", "neg2_resp.txt", 0, "阴性：指令过短(做表) → W1 提示不阻断"),
    ("neg3_instr.txt", "neg3_resp.txt", 0, "阴性：弱锚定(部分token重叠) → W1 提示不阻断"),
]


def run():
    ok = True
    for instr_f, resp_f, exp, label in CASES:
        icmd = os.path.join(CASE_DIR, instr_f)
        rcmd = os.path.join(CASE_DIR, resp_f)
        cmd = [sys.executable, VERIFIER, "--instruction", icmd, "--response", rcmd]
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
    print("\n=== M3 回归结果:", "全部通过 ✅" if ok else "存在失败 ❌", "===")
    sys.exit(0 if ok else 1)
