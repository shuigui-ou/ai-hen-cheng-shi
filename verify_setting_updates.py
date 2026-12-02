#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_setting_updates.py — F2 设定更新证据闸（小说版 profile · 协议级结构闸）

主张：AI 声称"每章后已更新世界观/大纲/人物卡/物品卡" → 必须逐条声明，且每条
声明必须命中 PostToolUse hook 记录的真实 Write/Edit（路径 + tool + exitCode + 时间窗）。
漏声明 = 拦；声明无证据 = 拦；证据不是本章的 = 拦。

这是用户既定逻辑的直接延伸：声称做了什么要有证据，没证据就拦。
W1/M1/M2 只核"声称的动作"，F2 把"设定文件更新"变成不可省略的交付项。

真值源：hook 记录（agent 不可伪造 exitCode/path/ts）。复用 verify_claims.match_hit。
零外部依赖（纯标准库）。

退出码：0=通过（或仅 W1） / 1=硬拦 / 2=未解析到协议声明 / 3=输入无法加载或 schema 不合法。
"""
import sys
import os
import json
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import verify_claims as VC  # noqa: E402  — 复用 load_records / match_hit / norm_path

UPDATE_TOOLS = {"Write", "Edit", "NotebookEdit"}


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def in_window(rec, window):
    """时间窗：可选。after_ts / before_ts 均为毫秒（hook 的 ts 同单位）。"""
    if not window:
        return True
    ts = rec.get("ts")
    if not isinstance(ts, (int, float)):
        return False
    after = window.get("after_ts")
    before = window.get("before_ts")
    if after is not None and ts < after:
        return False
    if before is not None and ts > before:
        return False
    return True


def main():
    ap = argparse.ArgumentParser(description="F2 设定更新证据闸（小说版 · 协议级）")
    ap.add_argument("--contract", required=True, help="update_contract.json 必更设定文件清单")
    ap.add_argument("--claim", "--claims", dest="claim", required=True,
                    help="chapter_update_claim.json AI 交章声明")
    ap.add_argument("--records", required=True,
                    help="hook 执行记录（单文件 .jsonl 或目录，目录会递归聚合）")
    ap.add_argument("--out", default=None, help="交付文件路径（仅 FAIL 写 <out>.blocked.md）")
    args = ap.parse_args()

    try:
        contract = load_json(args.contract)
        claim = load_json(args.claim)
    except Exception as e:
        print(f"❌ 输入解析失败（contract/claim）: {e}")
        sys.exit(3)

    if not isinstance(contract, dict) or not isinstance(contract.get("required"), list):
        print("❌ update_contract.json 顶层须为 dict 且含 required 数组")
        sys.exit(3)
    if not isinstance(claim, dict) or not isinstance(claim.get("claims"), list):
        print("❌ chapter_update_claim.json 顶层须为 dict 且含 claims 数组")
        sys.exit(2)
    if not claim["claims"]:
        print("❌ chapter_update_claim.json claims 为空 → 未解析到协议声明")
        sys.exit(2)

    required = contract["required"]
    claims = claim["claims"]
    records = VC.load_records(args.records)
    window = contract.get("window") or None

    hard = []   # (code, msg)
    warns = []  # (code, msg)

    # 章节一致性
    if contract.get("chapter") and claim.get("chapter") and contract["chapter"] != claim["chapter"]:
        hard.append(("F2-8",
            f"章节不一致: contract={contract['chapter']!r} claim={claim['chapter']!r}"))

    # id 唯一性（两侧）
    def dup_ids(lst):
        seen = {}
        for x in lst:
            i = x.get("id")
            seen[i] = seen.get(i, 0) + 1
        return [k for k, v in seen.items() if v > 1]

    for d in dup_ids(required):
        hard.append(("F2-3", f"contract required id 重复: {d!r}"))
    for d in dup_ids(claims):
        hard.append(("F2-3", f"claim id 重复: {d!r}"))

    by_id = {r.get("id"): r for r in required}
    declared = set()

    for c in claims:
        cid = c.get("id", "(无id)")
        if cid not in by_id:
            hard.append(("F2-2", f"[{cid}] claim 引用 contract 不存在的设定项"))
            continue
        declared.add(cid)
        req = by_id[cid]
        tool = c.get("tool", "")
        m = c.get("match", {}) or {}
        exp = c.get("expect", {}) or {}

        # tool 合法性
        if tool not in UPDATE_TOOLS:
            hard.append(("F2-4", f"[{cid}] tool={tool!r} 非更新类工具（须 {sorted(UPDATE_TOOLS)}）"))
            continue

        # 路径漂移：声明路径须等于 contract 登记路径
        cp = req.get("path")
        mp = m.get("path")
        if not mp:
            hard.append(("F2-4", f"[{cid}] match.path 缺失（证据定位不到）"))
        elif VC.norm_path(mp) != VC.norm_path(cp):
            hard.append(("F2-7", f"[{cid}] 路径漂移: claim={mp!r} contract={cp!r}"))

        # 核心：hook 真值对账
        cand = [r for r in records
                if r.get("tool") == tool
                and VC.match_hit(r, m)
                and in_window(r, window)]
        if not cand:
            why = ""
            if window:
                why = "（含本章时间窗过滤；窗口外的旧证据不算）"
            hard.append(("F2-5",
                f"[{cid}] 声称已更新 {cp!r}，但 hook 记录无匹配的真实 {tool} 动作{why} —— 无证据"))
            continue

        rec = cand[-1]
        resp = rec.get("response", {}) or {}
        want_exit = exp.get("exit_code", 0)
        if resp.get("exitCode") != want_exit:
            hard.append(("F2-6",
                f"[{cid}] hook 记录 exitCode={resp.get('exitCode')} ≠ 期望 {want_exit}（更新动作失败）"))

    # 漏声明：contract 里每条都必须出现 claim
    for r in required:
        if r.get("id") not in declared:
            hard.append(("F2-1",
                f"[{r.get('id')}] 必更设定 {r.get('path')!r} 未在交章声明中出现（漏声明 = 可能根本没做）"))

    if not window:
        warns.append(("F2-W1", "contract 未设 window，跨章复用旧 hook 证据无法自动排除（建议设 after_ts）"))

    if hard:
        print(f"❌ F2 闸门拦截（{len(hard)} 项硬拦）：")
        for c, m in hard:
            print(f"   ❌ [{c}] {m}")
        for c, m in warns:
            print(f"   ⚠️ [{c}] {m}")
        if args.out:
            blocked = args.out + ".blocked.md"
            with open(blocked, "w", encoding="utf-8") as f:
                f.write("# ❌ F2 交付被拦截（设定更新证据闸）\n\n")
                f.write(f"- 章节: {claim.get('chapter', '(未标)')}\n")
                f.write(f"- 必更项 {len(required)}，声明 {len(claims)}，hook 记录 {len(records)}\n\n")
                for c, m in hard:
                    f.write(f"- ❌ [{c}] {m}\n")
                for c, m in warns:
                    f.write(f"- ⚠️ [{c}] {m}\n")
            print(f"   交付文件 {args.out} 未写入；隔离报告：{blocked}")
        sys.exit(1)

    print(f"✅ F2 校验通过（{len(required)} 项必更设定全部有真实更新证据，"
          f"{len(records)} 条 hook 记录）。")
    for c, m in warns:
        print(f"   ⚠️ [{c}] {m}")
    sys.exit(0)


if __name__ == "__main__":
    main()
