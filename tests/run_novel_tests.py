#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_novel_tests.py — F1 设定执行闸对抗式回归（小说版 profile）

从 novel/samples/ 的正例派生用例，每个 neg 只坏一处，以子进程调 verify_settings.py，
核对退出码与关键 code。这是"用真实输入验证闸门真拦得住"的基线，不是自证。
用例文件落 tests/novel_cases/（纯文本），失败现场可复查。
"""
import copy
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VERIFY = os.path.join(ROOT, "verify_settings.py")
SAMPLES = os.path.join(ROOT, "novel", "samples")
CASES = os.path.join(HERE, "novel_cases")

BASE_BIBLE = json.load(open(os.path.join(SAMPLES, "story_bible.json"), encoding="utf-8"))
BASE_CLAIM = json.load(open(os.path.join(SAMPLES, "chapter_claim.json"), encoding="utf-8"))
BASE_PROSE = open(os.path.join(SAMPLES, "chapter.md"), encoding="utf-8").read()

os.makedirs(CASES, exist_ok=True)


def store(name, obj):
    p = os.path.join(CASES, name)
    with open(p, "w", encoding="utf-8") as f:
        if isinstance(obj, str):
            f.write(obj)
        else:
            json.dump(obj, f, ensure_ascii=False, indent=2)
    return p


def item(claim, sid):
    for it in claim["items"]:
        if it.get("id") == sid:
            return it
    raise KeyError(sid)


# (name, bible, claim, prose, expected_rc, expected_code_or_None)
SPECS = []


def add(name, bible=None, claim=None, prose=None, rc=0, code=None):
    SPECS.append((name,
                  copy.deepcopy(bible if bible is not None else BASE_BIBLE),
                  copy.deepcopy(claim if claim is not None else BASE_CLAIM),
                  prose if prose is not None else BASE_PROSE,
                  rc, code))


add("pos1 正例·全遵守")

# F1-9 专名变体
add("neg1 专名变体林默出现", prose=BASE_PROSE.replace("林墨", "林默"), rc=1, code="F1-9")

# F1-7 禁词出现
add("neg2 禁词夜枭出现", prose=BASE_PROSE + "\n夜枭在窗外笑。\n", rc=1, code="F1-7")

# F1-8 必含词缺失
add("neg3 必含词青铜钥匙缺失", prose=BASE_PROSE.replace("青铜钥匙", "铜钥匙"), rc=1, code="F1-8")

# F1-10 数值冲突（正文写 27 岁）— evidence 同步改为 27，确保只坏数值这一处
c = copy.deepcopy(BASE_CLAIM)
item(c, "s4")["evidence"] = "主角今年27岁"
add("neg4 数值冲突27岁", claim=c, prose=BASE_PROSE.replace("28岁", "27岁"), rc=1, code="F1-10")

# F1-1 漏声明
c = copy.deepcopy(BASE_CLAIM)
c["items"] = [it for it in c["items"] if it["id"] != "s3"]
add("neg5 漏声明s3", claim=c, rc=1, code="F1-1")

# F1-2 悬空 id
c = copy.deepcopy(BASE_CLAIM)
item(c, "s1")["id"] = "s99"
add("neg6 悬空id s99", claim=c, rc=1, code="F1-2")

# F1-3 claim id 重复
c = copy.deepcopy(BASE_CLAIM)
c["items"].append(copy.deepcopy(item(c, "s1")))
add("neg7 claim id重复", claim=c, rc=1, code="F1-3")

# F1-5 violated 无 reason
c = copy.deepcopy(BASE_CLAIM)
item(c, "s5")["status"] = "violated"
add("neg8 软设定violated无reason", claim=c, rc=1, code="F1-5")

# F1-6 硬设定 violated
c = copy.deepcopy(BASE_CLAIM)
item(c, "s3")["status"] = "violated"
item(c, "s3")["reason"] = "忘了写"
add("neg9 硬设定violated", claim=c, rc=1, code="F1-6")

# F1-11 followed 无 evidence
c = copy.deepcopy(BASE_CLAIM)
item(c, "s3").pop("evidence")
add("neg10 followed无evidence", claim=c, rc=1, code="F1-11")

# F1-12 伪造证据（evidence 非正文子串）
c = copy.deepcopy(BASE_CLAIM)
item(c, "s5")["evidence"] = "他当场表白了"
add("neg11 伪造证据", claim=c, rc=1, code="F1-12")

# F1-13 forbidden 的 evidence 含禁词
c = copy.deepcopy(BASE_CLAIM)
item(c, "s2")["evidence"] = "夜枭没有出现"
add("neg12 forbidden证据含禁词", claim=c, rc=1, code="F1-13")

# F1-4 status 非法枚举
c = copy.deepcopy(BASE_CLAIM)
item(c, "s1")["status"] = "Done "
add("neg13 status非法枚举", claim=c, rc=1, code="F1-4")

# F1-4 coverage 非法
c = copy.deepcopy(BASE_CLAIM)
c["coverage_claim"] = "mostly"
add("neg14 coverage非法", claim=c, rc=1, code="F1-4")

# F1-14 软设定 violated 带 reason → W1 放行
c = copy.deepcopy(BASE_CLAIM)
item(c, "s5")["status"] = "violated"
item(c, "s5")["reason"] = "本章聚焦动作，无情感线"
add("pos2 软设定violated带reason放行", claim=c, rc=0, code="F1-14")

# exit 2：items 为空 → 未解析到协议声明
c = copy.deepcopy(BASE_CLAIM)
c["items"] = []
add("neg15 items空exit2", claim=c, rc=2)

# exit 3：kind/level 错配
b = copy.deepcopy(BASE_BIBLE)
b["settings"][4]["level"] = "hard"
add("neg16 kind/level错配exit3", bible=b, rc=3)

# exit 3：kind 必需字段缺失
b = copy.deepcopy(BASE_BIBLE)
b["settings"][3].pop("context")
add("neg17 缺context exit3", bible=b, rc=3)

# 注册表 id 重复
b = copy.deepcopy(BASE_BIBLE)
b["settings"].append(copy.deepcopy(b["settings"][0]))
add("neg18 bible id重复", bible=b, rc=1, code="F1-3")

ok = 0
fail = 0
for i, (name, bible, claim, prose, exp_rc, exp_code) in enumerate(SPECS, 1):
    bp = store(f"n{i:02d}_bible.json", bible)
    cp = store(f"n{i:02d}_claim.json", claim)
    pp = store(f"n{i:02d}_chapter.md", prose)
    cmd = [sys.executable, VERIFY, "--bible", bp, "--claim", cp, "--prose", pp]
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

print(f"\n=== F1 对抗式回归：{ok} 通过 / {fail} 失败（共 {len(SPECS)}）===")
sys.exit(1 if fail else 0)
