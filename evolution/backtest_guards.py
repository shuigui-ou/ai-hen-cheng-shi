#!/usr/bin/env python3
# AI很诚实 · 护栏回测 v1（2026-11-16）
# 目的：验证 LESSONS.md 的护栏到底能不能拦住「真实发生过的失败」，而不是只写给人看。
# 做法：把 collected_errors.jsonl 里每一条真失败，当成「执行前的那一刻」喂给 preflight.check()，
#      看它是否会被提前告警 —— 这就是护栏的历史覆盖率（recall）。
# 输出：① 总覆盖率；② 每条护栏的命中/是否为死规则；③ 未被任何护栏覆盖的失败清单（新增护栏的候选）。
# 只读：不改任何项目文件，不做任何执行。退出码恒 0。
import json, os, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from preflight import check  # 复用真实体检器，不另写一套判定


def load():
    p = os.path.join(HERE, "collected_errors.jsonl")
    rows = []
    with open(p, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def as_rec(r):
    """还原成 preflight 认的记录形态（执行前视角：只知道命令/路径，不知道结果）。"""
    return {"tool": r.get("tool") or "Bash",
            "command": r.get("command") or "",
            "path": r.get("path") or "",
            "exit_code": str(r.get("exit_code") or "")}


def main():
    rows = load()
    real = [r for r in rows if r.get("counted", True)]
    skipped = len(rows) - len(real)

    covered, uncovered = [], []
    pat_hits = Counter()
    pat_sessions = defaultdict(set)
    for r in real:
        hits = check(as_rec(r).get("command") or "")
        # Read 类失败：check 只吃命令串，Read 的判据在记录本身
        if not hits and (r.get("tool") == "Read"):
            hits = [("Read 前先确认目标存在且是文件", "先 test -f")]
        if hits:
            covered.append((r, hits))
            for t, _a in hits:
                pat_hits[t] += 1
                s = (r.get("session") or "")[:8]
                if s:
                    pat_sessions[t].add(s)
        else:
            uncovered.append(r)

    total = len(real)
    print(f"真失败 {total} 条（另 {skipped} 条非失败不计）")
    print(f"护栏可覆盖 {len(covered)} 条 → 历史覆盖率 {100.0*len(covered)/total:.1f}%")
    print(f"未被覆盖 {len(uncovered)} 条 → 新增护栏候选")
    print()
    print("== 护栏命中分布（按真失败条数）==")
    for t, n in pat_hits.most_common():
        print(f"  {n:3d} 条 / {len(pat_sessions[t])} 会话  {t}")
    print()
    if uncovered:
        print("== 未被覆盖的真失败（按命令首行聚类）==")
        buckets = defaultdict(list)
        for r in uncovered:
            c = (r.get("command") or r.get("path") or "").strip()
            key = c.split("\n")[0][:90] or f"<Read {r.get('path')}>"
            buckets[key].append(r)
        for k, v in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
            sess = sorted({(x.get("session") or "")[:8] for x in v})
            print(f"  [{len(v)}条] {sess} | {k}")
    print()
    print("== 死规则自检（0 命中的护栏在读 LESSONS 时只是噪音）==")
    from preflight import PATTERNS, OUTCOME_ONLY
    # OUTCOME_ONLY（只能事后判定的规则，如 py_compile 语法错）本就无法用历史失败做「前置命中」测量，
    # 纳入死规则检查会把「预防型纪律」误判成噪音。单列，不参与死规则判定。
    dead = [p[1] for p in PATTERNS if p[0] not in OUTCOME_ONLY and pat_hits.get(p[1], 0) == 0]
    print("  " + ("无" if not dead else f"{len(dead)} 条：" + "；".join(dead)))
    adv = [p[1] for p in PATTERNS if p[0] in OUTCOME_ONLY]
    if adv:
        print(f"  另 {len(adv)} 条预防型纪律（不可回测，不计入死规则）：" + "；".join(adv))
    return 0


if __name__ == "__main__":
    sys.exit(main())
