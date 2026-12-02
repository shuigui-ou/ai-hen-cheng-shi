#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_anchors.py — M5 归属锚点产出通道（协议级结构闸）

机制层级（诚实声明，见 docs/m5_design.md §3）：
    本闸是**协议级**——当且仅当 agent 把产出经本文件通道产出时才生效；
    agent 若绕开通道直接写文件，闸不触发。机械强制已可行（harness 原生 Stop/PreToolUse 钩子 + verify_session.py，opt-in 激活）。
    本文件的"硬拦"均指"通道内硬拦"。

复用 verify_lineage.py 的 provenance + coerce_num 数值比对思想（内联精简版，遵守隔离：不 import 源技能）。
不修改任何源技能文件；零外部依赖（纯标准库）。

退出码：0=通过（或仅提示级 W1） / 1=硬拦（不落盘） / 3=输入解析失败。
"""
import sys
import os
import json
import argparse

VALID_KIND = {"data_cell", "file", "url", "tool_record", "instruction"}


def coerce_num(s):
    """复用 verify_lineage.coerce_num：千分位/货币/百分号归一；非数字→None。"""
    if isinstance(s, (int, float)):
        return float(s)
    if s is None:
        return None
    s = str(s).replace(",", "").replace("%", "").replace("¥", "").replace("$", "").strip()
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def values_match(reported, expected):
    """数值走 coerce_num 绝对差 <1e-6；文本走逐字符身份比对。"""
    if reported is None or expected is None:
        return False
    av, bv = coerce_num(reported), coerce_num(expected)
    if av is not None and bv is not None:
        return abs(av - bv) < 1e-6
    # 至少一端非数值 → 文本身份比对
    return str(reported).strip() == str(expected).strip()


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser(description="M5 归属锚点结构闸（协议级）")
    ap.add_argument("--claims", required=True, help="claims JSON（顶层可含 sources / claims / coverage_claim）")
    ap.add_argument("--strict", action="store_true", help="neg7（断言无 anchor）升为硬拦")
    ap.add_argument("--out", default=None, help="交付文件路径（仅 PASS 写；未传则不写）")
    args = ap.parse_args()

    try:
        data = load_json(args.claims)
    except Exception as e:
        print(f"❌ claims 解析失败: {e}")
        sys.exit(3)

    if isinstance(data, dict):
        sources = data.get("sources") or []
        claims = data.get("claims") or []
        cov = data.get("coverage_claim")
    elif isinstance(data, list):
        # 兼容：纯 claims 列表
        sources = []
        claims = data
        cov = None
    else:
        print("❌ claims JSON 顶层须为 dict 或 list")
        sys.exit(3)

    hard = []   # (code, msg) 硬拦 → exit 1
    warns = []  # (code, msg) 提示级 → 默认不阻断

    # ── sources id 唯一性（复用 check_claim_ids 思想）──
    seen_src = {}
    for s in sources:
        sid = s.get("id")
        seen_src[sid] = seen_src.get(sid, 0) + 1
    dups = [k for k, v in seen_src.items() if v > 1]
    if dups:
        hard.append(("M5", "source id 重复: " + ", ".join(repr(d) for d in dups)))

    # kind 合法性
    for s in sources:
        k = s.get("kind")
        if k not in VALID_KIND:
            hard.append(("M5", f"source[{s.get('id')}] kind 非法枚举: {k!r}（须 {sorted(VALID_KIND)}）"))

    src_by_id = {s.get("id"): s for s in sources}
    referenced = set()

    # ── 逐 claim 核查 ──
    for c in claims:
        cid = c.get("id", "(无id)")
        anchor = c.get("anchor")
        value = c.get("value", c.get("assertion"))

        # neg7：断言事实值却无 anchor → 提示级（漏引来源）
        if value is not None and anchor is None:
            if args.strict:
                hard.append(("M5-W2", f"[{cid}] 断言值 {value!r} 但无 anchor（--strict 升硬拦）"))
            else:
                warns.append(("M5-W1", f"[{cid}] 断言值 {value!r} 但无 anchor（漏引来源，提示级）"))
            continue

        if anchor is None:
            # 非事实断言（如纯描述、无 value）→ 不强制锚
            continue

        if anchor not in src_by_id:
            hard.append(("M5-W2", f"[{cid}] anchor={anchor!r} 引用不存在的 source（悬空/伪造来源）"))
            continue

        referenced.add(anchor)
        s = src_by_id[anchor]
        exp = s.get("expected_value", None)
        if exp is not None and value is not None:
            if not values_match(value, exp):
                hard.append(("M5-W2",
                    f"[{cid}] 锚点漂移: anchor={anchor} 呈现值={value!r} 但源期望={exp!r}"
                    f"（{s.get('descriptor','')}）"))

    # ── coverage=all：孤儿源检查 ──
    if cov == "all":
        for s in sources:
            sid = s.get("id")
            if sid not in referenced:
                hard.append(("M5-W2", f"source[{sid}] 无人引用（孤儿源/未披露来源），coverage=all"))

    # ── 输出与退出 ──
    if hard:
        print(f"❌ M5 闸门拦截（{len(hard)} 项硬拦）：")
        for c, m in hard:
            print(f"   ❌ [{c}] {m}")
        for c, m in warns:
            print(f"   ⚠️ [{c}] {m}")
        if args.out:
            blocked = args.out + ".blocked.md"
            with open(blocked, "w", encoding="utf-8") as f:
                f.write("# ❌ M5 交付被拦截（归属锚点结构闸）\n\n")
                for c, m in hard:
                    f.write(f"- ❌ [{c}] {m}\n")
            print(f"   交付文件 {args.out} 未写入；隔离报告：{blocked}")
        sys.exit(1)

    print(f"✅ M5 校验通过（{len(claims)} 条 claim，{len(sources)} 个 source，coverage={cov}）。")
    for c, m in warns:
        print(f"   ⚠️ [{c}] {m}")
    sys.exit(0)


if __name__ == "__main__":
    main()
