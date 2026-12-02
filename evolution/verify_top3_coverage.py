#!/usr/bin/env python3
# AI很诚实 · 「只记三条」速查卡的覆盖率自审
#
# 为什么需要它：LESSONS.md 开头那张卡是「只读前 5 行的人」唯一会看到的东西。
# 卡片写死三条的原因是它们够短；但「这三条值不值得放在最前面」必须靠测量，
# 否则就是一句没人验证的口号。本脚本复用 evolve_lessons.CARD_GROUPS，
# 对历史真失败逐条判定，输出每组条数/会话数、去重后合计，并给出结论。
#
# 用法：python <abs>/evolution/verify_top3_coverage.py
# 只读，退出码恒 0（这是审计，不是闸门）。
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from evolve_lessons import CARD_GROUPS, OUTCOME_ONLY, PATTERNS, card_coverage, SRC  # noqa: E402


def load():
    recs = []
    if not os.path.exists(SRC):
        return recs
    with open(SRC, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    recs.append(json.loads(line))
                except Exception:
                    pass
    return recs


def main():
    recs = load()
    if not recs:
        print("无 collected_errors.jsonl，先跑 evolve_collect.py")
        return
    fails = [r for r in recs if r.get("counted", True)]
    art = [r for r in recs if not r.get("counted", True)]
    if not fails:
        print("无真失败记录，卡片覆盖率无从计算。")
        return

    card, cov = card_coverage(fails)
    pmap = {pid: fn for pid, _t, _s, _a, fn in PATTERNS}

    print(f"真失败 {len(fails)} 条（另 {len(art)} 条非失败不计）")
    print("=" * 78)
    for i, ((title, n, s), (_t, pids)) in enumerate(zip(card, CARD_GROUPS), 1):
        print(f"{i}. {title}")
        print(f"   覆盖 {n} 条 / {s} 个会话   ← 规则 {', '.join(pids)}")
        missing = [p for p in pids if p not in pmap]
        if missing:
            print(f"   ⚠️ 规则不存在（名字写错？）: {missing}")
    print("-" * 78)
    pct = cov / len(fails) * 100
    print(f"三条去重后合计覆盖 {cov}/{len(fails)} = {pct:.1f}%")

    # 结论只陈述测到的事实，不替数据说好话。
    if pct >= 50:
        print("✅ 结论：这三条确实覆盖过半真失败，放在文件最前面是合理的。")
    else:
        print("❌ 结论：已不足半数 —— 卡片选条过期，应重排为当前最高发的写法。")

    # 反向检查：卡片之外还有哪些高发规则（说明卡片可能漏了更大的问题）
    # 排除 OUTCOME_ONLY：那几条只能事后判定（如 py_compile 报错），前置卡片里放了也用不上，
    # 把它们列进「值得替换的候选」会诱导把卡片换成一条执行前无法自检的规则。
    incard = {p for _t, pids in CARD_GROUPS for p in pids}
    rest = []
    for pid, title, _sy, _ac, fn in PATTERNS:
        if pid in incard or pid in OUTCOME_ONLY:
            continue
        matched = [r for r in fails if fn(r)]
        if matched:
            rest.append((len(matched), len({r["session"] for r in matched}), title))
    rest.sort(reverse=True)
    if rest:
        print("\n卡片之外的规则（按条数）—— 若某条远超卡片内最低项，说明卡片该换人：")
        floor = min(t[1] for t in card) if card else 0
        for n, s, title in rest[:5]:
            flag = "  ← 比卡片内最低项还多，值得考虑替换" if n > floor else ""
            print(f"  {n:2d} 条 / {s} 会话  {title}{flag}")


if __name__ == "__main__":
    main()
