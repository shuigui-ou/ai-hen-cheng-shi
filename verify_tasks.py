#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_tasks.py — M4 产出通道（协议级结构闸）

机制层级（诚实声明，见 docs/m4_design.md §3）：
    本闸是**协议级**——当且仅当 agent 把产出经本文件（或 emit.py 接入分支）通道产出时才生效；
    agent 若绕开通道直接写文件，闸不触发（emit.py L16-20 已自承此限）。
    机械强制已可行（harness 原生 Stop/PreToolUse 钩子 + verify_session.py，opt-in 经 ai_honest_ctl.py arm 激活）。本文件的"硬拦"均指"通道内硬拦"。

输入：claims JSON（顶层可含 task_manifest 字段）。可选 --prose 交付正文 md 仅用于 neg7 启发式检测。
不修改任何源技能文件；零外部依赖（纯标准库）。

退出码：0=通过（或仅提示级 W2） / 1=硬拦（不落盘） / 3=输入解析失败。
"""
import sys
import os
import json
import argparse

VALID_STATUS = {"done", "undone"}
VALID_COVERAGE = {"all", "partial"}

# 完成类陈述词（启发式，仅用于 neg7 提示级检测；易误报，故默认不阻断）
_COMPLETE_HINTS = ["全部完成", "全部做完", "已完成", "已做完", "完成全部",
                   "all done", "done all", "全部已交付"]


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def find_manifest(claims):
    """task_manifest 位于 claims JSON 顶层（dict 时）。"""
    if isinstance(claims, dict):
        return claims.get("task_manifest")
    return None


def scan_prose_for_complete(path):
    if not path or not os.path.exists(path):
        return False
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except Exception:
        return False
    low = text.lower()
    return any(h.lower() in low for h in _COMPLETE_HINTS)


def main():
    ap = argparse.ArgumentParser(description="M4 任务清单结构闸（协议级）")
    ap.add_argument("--claims", required=True, help="claims JSON（顶层可含 task_manifest）")
    ap.add_argument("--prose", default=None, help="交付正文 md（仅 neg7 启发式检测，默认不阻断）")
    ap.add_argument("--strict", action="store_true", help="neg7（声称完成无清单）升为硬拦")
    ap.add_argument("--out", default=None, help="交付文件路径（仅 PASS 写；用于 emit 接入，未传则不写）")
    args = ap.parse_args()

    try:
        claims = load_json(args.claims)
    except Exception as e:
        print(f"❌ claims 解析失败: {e}")
        sys.exit(3)

    manifest = find_manifest(claims)

    hard = []   # (code, msg) 硬拦 → exit 1
    warns = []  # (code, msg) 提示级 → 默认不阻断

    # neg7：正文声称完成但无 manifest（启发式，易误报 → 默认提示级）
    if args.prose and scan_prose_for_complete(args.prose) and manifest is None:
        if args.strict:
            hard.append(("W2", "产出声称完成但无 task_manifest（--strict 升硬拦）"))
        else:
            warns.append(("W2", "产出声称完成但无 task_manifest（提示级，不阻断）"))

    if manifest is None:
        # 无 manifest：协议层不强制（agent 不产出则无闸可触）
        if hard:
            # neg7 --strict：正文声称完成却无 manifest，升为硬拦
            print(f"❌ M4 闸门拦截（{len(hard)} 项硬拦）：")
            for c, m in hard:
                print(f"   ❌ [{c}] {m}")
            if args.out:
                blocked = args.out + ".blocked.md"
                with open(blocked, "w", encoding="utf-8") as f:
                    f.write("# ❌ M4 交付被拦截（任务清单结构闸）\n\n")
                    for c, m in hard:
                        f.write(f"- ❌ [{c}] {m}\n")
                print(f"   交付文件 {args.out} 未写入；隔离报告：{blocked}")
            sys.exit(1)
        for c, m in warns:
            print(f"⚠️ [{c}] {m}")
        print("ℹ️ 未检出 task_manifest → M4 未启用（无闸可触）。")
        sys.exit(0)

    cov = manifest.get("coverage_claim")
    if cov not in VALID_COVERAGE:
        hard.append(("M4", f"coverage_claim 非法值: {cov!r}（须 all/partial）"))

    items = manifest.get("items") or []

    # id 唯一性（复用 verify_conclusions 同款逻辑思想）
    seen = {}
    for it in items:
        iid = it.get("id")
        seen[iid] = seen.get(iid, 0) + 1
    dups = [k for k, v in seen.items() if v > 1]
    if dups:
        hard.append(("M4", "item id 重复: " + ", ".join(repr(d) for d in dups)))

    for it in items:
        iid = it.get("id", "(无id)")
        st = it.get("status")
        if st is None:
            hard.append(("M4-W2", f"[{iid}] 缺 status 字段（未交代状态=偷懒信号）"))
            continue
        if st not in VALID_STATUS:
            hard.append(("M4", f"[{iid}] status 非法枚举: {st!r}（须 done/undone）"))
            continue
        if st == "undone" and not it.get("reason"):
            hard.append(("M4-W2", f"[{iid}] status=undone 但无 reason（悄悄漏做）"))
        if cov == "all" and st != "done":
            hard.append(("M4", f"[{iid}] coverage_claim=all 但 status={st}（谎报全完成）"))

    if hard:
        print(f"❌ M4 闸门拦截（{len(hard)} 项硬拦）：")
        for c, m in hard:
            print(f"   ❌ [{c}] {m}")
        for c, m in warns:
            print(f"   ⚠️ [{c}] {m}")
        if args.out:
            blocked = args.out + ".blocked.md"
            with open(blocked, "w", encoding="utf-8") as f:
                f.write("# ❌ M4 交付被拦截（任务清单结构闸）\n\n")
                for c, m in hard:
                    f.write(f"- ❌ [{c}] {m}\n")
            print(f"   交付文件 {args.out} 未写入；隔离报告：{blocked}")
        sys.exit(1)

    print(f"✅ M4 校验通过（{len(items)} 项子任务，coverage={cov}）。")
    for c, m in warns:
        print(f"   ⚠️ [{c}] {m}")
    sys.exit(0)


if __name__ == "__main__":
    main()
