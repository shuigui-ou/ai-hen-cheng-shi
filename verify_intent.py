#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_intent.py — M3 指令锚点产出通道（协议级存在性闸，C 级）

机制层级（诚实声明，见 docs/m3_design.md §3）：
    本闸是**协议级**——当且仅当 agent 把产出经本文件通道产出入才生效；
    绕开通道即失效。机械强制已可行（harness 原生 Stop/PreToolUse 钩子 + verify_session.py，opt-in 激活）。
    "硬拦"均指"通道内硬拦"。

诚实边界（必须写进 SKILL.md）：M3 只判"回应是否锚定回指令原文/关键要素"，
**不判"是否理解正确"**——理解错（答非所问但复述了指令）检不出，须 fresh-context 复核。
阈值为启发式，短/泛指令降级为提示以防误拦。

退出码：0=通过（或仅提示级 W1） / 1=硬拦（不落盘） / 3=输入读取失败。
"""
import sys
import os
import re
import argparse

MIN_INSTR_LEN = 8      # 指令少于此字符 → 无可锚内容，提示不阻断
MIN_SPAN = 6           # 回应须含指令≥此长度的连续原文片段才算"锚定"
MIN_OVERLAP = 0.25     # 字符 2-gram 重叠率阈值：≥此值=弱锚定(提示)；<此值=零锚定(硬拦)

_STOP = set("的了着过和并与及或并把被将在对我你他她它们这那其该此等一个也都没有不没请使用生成拉取创建完成已为是")


def norm(text):
    return re.sub(r"\s+", "", text or "")


def char_2grams(text):
    """字符 2-gram 集合（对中文复述/弱锚定鲁棒；<2 字返回空）。"""
    t = norm(text)
    if len(t) < 2:
        return set()
    return {t[i:i + 2] for i in range(len(t) - 1)}


def has_verbatim_span(I, R, min_span):
    """I 中是否存在长度≥min_span 的连续片段出现在 R 中。"""
    n = len(I)
    if n < min_span:
        return False
    # 收集 R 的所有 min_span 窗口，O(|R|)
    windows = set()
    for i in range(len(R) - min_span + 1):
        windows.add(R[i:i + min_span])
    for i in range(n - min_span + 1):
        if I[i:i + min_span] in windows:
            return True
    return False


def read_text(path_or_dash):
    if path_or_dash == "-":
        return sys.stdin.read()
    with open(path_or_dash, encoding="utf-8") as f:
        return f.read()


def main():
    ap = argparse.ArgumentParser(description="M3 指令锚点存在性闸（协议级，C 级）")
    ap.add_argument("--instruction", required=True, help="用户指令文本（文件或 - 读 stdin）")
    ap.add_argument("--response", required=True, help="agent 回应文本（文件或 - 读 stdin）")
    ap.add_argument("--min-instr-len", type=int, default=MIN_INSTR_LEN)
    ap.add_argument("--min-span", type=int, default=MIN_SPAN)
    ap.add_argument("--min-overlap", type=float, default=MIN_OVERLAP)
    ap.add_argument("--out", default=None, help="交付文件路径（仅 PASS 写；未传则不写）")
    args = ap.parse_args()

    try:
        instr = read_text(args.instruction)
        resp = read_text(args.response)
    except Exception as e:
        print(f"❌ 读取失败: {e}")
        sys.exit(3)

    I = norm(instr)
    R = norm(resp)

    # 1. 指令过短 → 提示不阻断
    if len(I) < args.min_instr_len:
        print(f"⚠️ [M3-W1] 指令过短（{len(I)} 字符 < {args.min_instr_len}），无可锚内容，降级提示不阻断。")
        sys.exit(0)

    # 2. 含 ≥min_span 原文片段 → 锚定通过
    if has_verbatim_span(I, R, args.min_span):
        print(f"✅ M3 校验通过（回应含指令 ≥{args.min_span} 字符原文片段，已锚定）。")
        sys.exit(0)

    # 3. 字符 2-gram 重叠率
    itoks = char_2grams(I)
    rtoks = char_2grams(R)
    if not itoks:
        print(f"⚠️ [M3-W1] 指令无可提取的 2-gram，降级提示不阻断。")
        sys.exit(0)
    overlap = len(itoks & rtoks) / len(itoks)
    if overlap >= args.min_overlap:
        print(f"⚠️ [M3-W1] 弱锚定：无 ≥{args.min_span} 字符原文片段，但关键 token 重叠率 {overlap:.0%} ≥ {args.min_overlap:.0%}（提示级，不阻断）。")
        sys.exit(0)

    # 4. 零锚定 → 硬拦
    print(f"❌ M3 闸门拦截（零锚定）：回应既无指令 ≥{args.min_span} 字符原文片段，关键 token 重叠率 {overlap:.0%} < {args.min_overlap:.0%}（没复述/没引原话）。")
    if args.out:
        blocked = args.out + ".blocked.md"
        with open(blocked, "w", encoding="utf-8") as f:
            f.write("# ❌ M3 交付被拦截（指令锚点存在性闸）\n\n")
            f.write(f"- ❌ [M3-W2] 零锚定：重叠率 {overlap:.0%} < {args.min_overlap:.0%}\n")
        print(f"   交付文件 {args.out} 未写入；隔离报告：{blocked}")
    sys.exit(1)


if __name__ == "__main__":
    main()
