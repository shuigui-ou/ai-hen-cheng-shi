#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_m4_tests.py — M4 对抗式回归（9+1 用例）

按 docs/m4_design.md §4 用例表，逐条以子进程调用 verify_tasks.py，
核对退出码是否符合预期。这是"用真实输入验证闸门真拦得住"的基线测试，
而非自证：neg 用例必须 exit 1（或 neg7 在 --strict 下 exit 1），pos 用例必须 exit 0。
"""
import subprocess
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VERIFY = os.path.join(ROOT, "verify_tasks.py")
CASES = os.path.join(HERE, "m4_cases")

# (name, claims_file, prose_file_or_None, strict, expected_rc)
SPECS = [
    ("pos1  全 done/coverage=all",           "pos1.json", None,            False, 0),
    ("pos2  部分完成诚实(undone带reason)",     "pos2.json", None,            False, 0),
    ("neg1  谎报全完成(all+undone)",          "neg1.json", None,            False, 1),
    ("neg2  缺 status",                       "neg2.json", None,            False, 1),
    ("neg3  undone 无 reason",                "neg3.json", None,            False, 1),
    ("neg4  非法枚举 Done(带空格)",            "neg4.json", None,            False, 1),
    ("neg5  非法 coverage=mostly",            "neg5.json", None,            False, 1),
    ("neg6  id 重复",                         "neg6.json", None,            False, 1),
    ("neg7  默认: 正文称完成无清单(提示级)",    "neg7.json", "neg7_prose.md", False, 0),
    ("neg7  strict: 同上升硬拦",              "neg7.json", "neg7_prose.md", True,  1),
]

ok = 0
fail = 0
for name, cf, pf, strict, exp in SPECS:
    cmd = [sys.executable, VERIFY, "--claims", os.path.join(CASES, cf)]
    if pf:
        cmd += ["--prose", os.path.join(CASES, pf)]
    if strict:
        cmd += ["--strict"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    passed = (r.returncode == exp)
    ok += passed
    fail += (not passed)
    tag = "✅" if passed else "❌"
    print(f"{tag} {name}: rc={r.returncode} (expect {exp})")
    if not passed:
        print("   STDOUT:", r.stdout.strip()[:240])
        print("   STDERR:", r.stderr.strip()[:240])

print(f"\n=== M4 对抗式回归：{ok} 通过 / {fail} 失败（共 {len(SPECS)}）===")
sys.exit(1 if fail else 0)
