#!/usr/bin/env python3
# AI很诚实 · 逐条护栏的「精准度」测量（只读，不改任何项目文件）
#
# 背景：LESSONS 曾写「把体检器接成对每条 Bash 自动告警」这条路被否掉，依据是
#   「1427 条成功命令里 938 条（65.7%）会被命中」—— 这是**汇总口径**（任何一条规则命中即算命中）。
#   汇总口径只能证明「全部规则一起当闸门」不可行，不能证明「每一条规则」都不可行。
#   闸门噪音通常由少数几条宽规则贡献（例如「多行 shell」会命中所有成功执行的多行命令）。
#
# 本脚本按**规则**拆开算：
#   hit_fail = 真失败命令里命中该规则的条数（该拦的）
#   hit_ok   = 成功命令里命中该规则的条数（误伤）
#   precision = hit_fail / (hit_fail + hit_ok)
# precision 高且 hit_ok 少的规则，才具备「前置硬闸门」资格；其余只能做「事后反查/清单纪律」。
#
# 用法：python measure_rule_precision.py [--min-fail 2] [--min-precision 0.9]
import glob, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evolve_lessons import PATTERNS, OUTCOME_ONLY

LOGDIR = os.path.expanduser("~/.workbuddy/ai-honest")


def load_cmds():
    """返回 [(cmd, ok_bool)]；只看 Bash，且只保留有命令文本的记录。"""
    rows = []
    for p in sorted(glob.glob(os.path.join(LOGDIR, "exec-*.jsonl"))):
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get("tool") != "Bash":
                    continue
                cmd = (r.get("input") or {}).get("command") or ""
                if not cmd.strip():
                    continue
                resp = r.get("response") or {}
                ec = resp.get("exitCode")
                if ec is None:
                    continue
                rows.append((cmd, ec == 0))
    return rows


def main():
    min_fail = 2
    min_prec = 0.9
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--min-fail" and i + 1 < len(argv):
            min_fail = int(argv[i + 1])
        if a == "--min-precision" and i + 1 < len(argv):
            min_prec = float(argv[i + 1])

    rows = load_cmds()
    fails = [c for c, ok in rows if not ok]
    oks = [c for c, ok in rows if ok]
    print(f"样本：Bash 命令 {len(rows)} 条（失败 {len(fails)} / 成功 {len(oks)}）")

    table = []
    for pid, title, _sym, _act, fn in PATTERNS:
        if pid in OUTCOME_ONLY:
            continue
        hf = sum(1 for c in fails if _safe(fn, c))
        ho = sum(1 for c in oks if _safe(fn, c))
        tot = hf + ho
        prec = (hf / tot) if tot else float("nan")
        table.append((pid, title, hf, ho, prec))

    # 汇总口径（任何一条规则命中即算命中）：复算一次，验证旧结论
    agg_ok = sum(1 for c in oks if any(_safe(fn, c) for p, _t, _s, _a, fn in PATTERNS if p not in OUTCOME_ONLY))
    agg_fail = sum(1 for c in fails if any(_safe(fn, c) for p, _t, _s, _a, fn in PATTERNS if p not in OUTCOME_ONLY))
    print(f"汇总口径：成功命令被命中 {agg_ok}/{len(oks)}"
          f"（{100*agg_ok/max(len(oks),1):.1f}%）；失败命令被命中 {agg_fail}/{len(fails)}"
          f"（{100*agg_fail/max(len(fails),1):.1f}%）")
    print()

    table.sort(key=lambda x: (-(x[4] if x[4] == x[4] else -1), -x[2]))
    print(f"{'precision':>9}  {'拦到失败':>8}  {'误伤成功':>8}  规则")
    print("-" * 100)
    gate, advisory = [], []
    for pid, title, hf, ho, prec in table:
        ps = "   n/a  " if prec != prec else f"{prec*100:6.1f}%"
        print(f"{ps:>9}  {hf:>8}  {ho:>8}  {title}")
        if prec == prec and prec >= min_prec and hf >= min_fail:
            gate.append((pid, title, hf, ho, prec))
        else:
            advisory.append((pid, title, hf, ho, prec))

    print()
    print(f"== 具备前置硬闸门资格（precision ≥ {min_prec:.0%} 且拦到失败 ≥ {min_fail} 条）：{len(gate)} 条 ==")
    for pid, title, hf, ho, prec in gate:
        print(f"  ✅ {prec*100:5.1f}%  {hf}拦/{ho}误  {title}")
    print()
    print(f"== 只能做事后反查 / 清单纪律（precision 不足）：{len(advisory)} 条 ==")
    for pid, title, hf, ho, prec in advisory:
        ps = "n/a" if prec != prec else f"{prec*100:.1f}%"
        print(f"  ⚠️ {ps:>6}  {hf}拦/{ho}误  {title}")


def _safe(fn, cmd):
    try:
        return bool(fn({"tool": "Bash", "command": cmd, "exit_code": "1"}))
    except Exception:
        return False


if __name__ == "__main__":
    main()
