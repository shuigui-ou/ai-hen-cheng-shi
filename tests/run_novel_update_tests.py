#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_novel_update_tests.py — F2 设定更新证据闸对抗式回归

从 novel/samples/ 的正例派生，每个 neg 只坏一处，子进程调 verify_setting_updates.py。
真值记录用合成 hook 记录（结构对齐 live hook），落 tests/novel_update_cases/。
"""
import copy
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VERIFY = os.path.join(ROOT, "verify_setting_updates.py")
SAMPLES = os.path.join(ROOT, "novel", "samples")
CASES = os.path.join(HERE, "novel_update_cases")
os.makedirs(CASES, exist_ok=True)

BASE_CONTRACT = json.load(open(os.path.join(SAMPLES, "update_contract.json"), encoding="utf-8"))
BASE_CLAIM = json.load(open(os.path.join(SAMPLES, "chapter_update_claim.json"), encoding="utf-8"))
BASE_RECS = [json.loads(l) for l in open(os.path.join(SAMPLES, "exec-demo.jsonl"), encoding="utf-8") if l.strip()]


def store(name, obj):
    p = os.path.join(CASES, name)
    with open(p, "w", encoding="utf-8") as f:
        if isinstance(obj, str):
            f.write(obj)
        else:
            json.dump(obj, f, ensure_ascii=False, indent=2)
    return p


def recs_str(rs):
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in rs) + "\n"


def item(claim, cid):
    for c in claim["claims"]:
        if c.get("id") == cid:
            return c
    raise KeyError(cid)


SPECS = []


def add(name, contract=None, claim=None, recs=None, rc=0, code=None):
    SPECS.append((name,
                  copy.deepcopy(contract if contract is not None else BASE_CONTRACT),
                  copy.deepcopy(claim if claim is not None else BASE_CLAIM),
                  copy.deepcopy(recs if recs is not None else BASE_RECS),
                  rc, code))


add("pos1 正例·四项全有真实更新证据")

# F2-1 漏声明（AI 没声称更新物品卡）
c = copy.deepcopy(BASE_CLAIM)
c["claims"] = [x for x in c["claims"] if x["id"] != "u_items"]
add("neg1 漏声明物品卡", claim=c, rc=1, code="F2-1")

# F2-5 无证据（删掉世界观那条 hook 记录）
add("neg2 世界观更新无hook证据", recs=[r for r in BASE_RECS if "world.md" not in r["input"]["path"]],
    rc=1, code="F2-5")

# F2-5 证据在窗外（时间戳改到 window 之前）
rs = copy.deepcopy(BASE_RECS)
rs[0]["ts"] = 1794620000000
add("neg3 证据在章节时间窗之前", recs=rs, rc=1, code="F2-5")

# F2-6 exit≠0（更新动作失败）
rs = copy.deepcopy(BASE_RECS)
rs[1]["response"]["exitCode"] = 2
add("neg4 大纲更新exit2", recs=rs, rc=1, code="F2-6")

# F2-7 路径漂移（声明路径与契约不一致）
c = copy.deepcopy(BASE_CLAIM)
item(c, "u_chars")["match"]["path"] = "novel/samples/setting/characters_v2.md"
add("neg5 声明路径漂移", claim=c, rc=1, code="F2-7")

# F2-2 悬空 id
c = copy.deepcopy(BASE_CLAIM)
item(c, "u_world")["id"] = "u_bogus"
add("neg6 悬空id", claim=c, rc=1, code="F2-2")

# F2-3 claim id 重复
c = copy.deepcopy(BASE_CLAIM)
c["claims"].append(copy.deepcopy(item(c, "u_outline")))
add("neg7 claim id重复", claim=c, rc=1, code="F2-3")

# F2-4 tool 非法
c = copy.deepcopy(BASE_CLAIM)
item(c, "u_items")["tool"] = "Read"
add("neg8 非更新类工具", claim=c, rc=1, code="F2-4")

# F2-8 章节不一致
c = copy.deepcopy(BASE_CLAIM)
c["chapter"] = "ch99"
add("neg9 章节不一致", claim=c, rc=1, code="F2-8")

# exit 2：claims 空
c = copy.deepcopy(BASE_CLAIM)
c["claims"] = []
add("neg10 claims空exit2", claim=c, rc=2)

# W1：无 window → 仍通过但提示
ct = copy.deepcopy(BASE_CONTRACT)
ct.pop("window")
add("pos2 无window提示级放行", contract=ct, rc=0, code="F2-W1")

ok = 0
fail = 0
for i, (name, contract, claim, recs, exp_rc, exp_code) in enumerate(SPECS, 1):
    cp = store(f"n{i:02d}_contract.json", contract)
    clp = store(f"n{i:02d}_claim.json", claim)
    rp = store(f"n{i:02d}_exec.jsonl", recs_str(recs))
    cmd = [sys.executable, VERIFY, "--contract", cp, "--claim", clp, "--records", rp]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    passed = (r.returncode == exp_rc)
    if exp_code:
        passed = passed and (exp_code in out)
    ok += passed
    fail += (not passed)
    tag = "✅" if passed else "❌"
    print(f"{tag} {name}: rc={r.returncode} (expect {exp_rc})" +
          (f", code={exp_code}" if exp_code else ""))
    if not passed:
        print("   OUT:", out.strip()[:400])

print(f"\n=== F2 对抗式回归：{ok} 通过 / {fail} 失败（共 {len(SPECS)}）===")
sys.exit(1 if fail else 0)
