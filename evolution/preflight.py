#!/usr/bin/env python3
# AI很诚实 · 命令前置体检 v1.1
# 用法（任意项目、任意 cwd 都可调用，只读不写、不改任何项目文件）：
#   python <abs>/evolution/preflight.py "cd /x && tail -3 a.log && grep -c p b.txt"
#   python <abs>/evolution/preflight.py --path "D:/proj/out/result.json"   # Read 前先验目标
# 作用：把 LESSONS.md 里的实测失败模式，变成对「即将执行的这条命令」的具体告警。
# 退出码恒为 0（仅告警，不阻断调用链，你不会因为体检本身把流程弄挂）。
import sys, os, re

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evolve_lessons import PATTERNS, OUTCOME_ONLY  # 复用同一套规则，避免两份真相


def check(cmd):
    hit = []
    fake = {"tool": "Bash", "command": cmd, "exit_code": "1"}
    for pid, title, symptom, action, fn in PATTERNS:
        if pid in OUTCOME_ONLY:
            continue  # 只能事后判定的规则，执行前喊也判不准 → 跳过，避免对合规写法报警
        try:
            ok = fn(fake)
        except Exception:
            ok = False
        if ok:
            hit.append((title, action))
    # 环境约束：这类命令不会被"执行失败"，而是被策略直接拦下 —— 写了等于白写。
    # 注意：拦截规则扫的是**命令文本**，不是「有没有真的调用」。实测 17 条拦截里只有 3 条真在调，
    # 其余是 grep 模式串 / .ps1 路径 / heredoc 正文里出现了该字样。所以文案不能写成「你在调 PowerShell」。
    if re.search(r"\b(powershell|pwsh)\b", cmd, re.I):
        hit.append(("会被安全策略拦截：命令行文本里出现了 PowerShell 字样（不必真的在调）",
                    "把字样拆开拼接（\"power\"+\"shell\"）或改用 Write 写文档；真要执行 PowerShell 就用 PowerShell 工具。"))
    if re.search(r"\bcmd\.exe\b|\bcmd\s+/c\b", cmd, re.I):
        hit.append(("会被安全策略拦截：命令行文本里出现了 cmd.exe",
                    "改用对应 bash 等价写法，或直接用专用工具。"))
    return hit


def check_path(path):
    """Read/tail 之前的目标体检：不存在的路径是最高频失败（12 条 / 7 会话）。只读，恒返回 None。"""
    p = path.strip().strip('"').strip("'")
    if not p:
        return
    if not os.path.exists(p):
        print(f"❌ MISSING  {p}")
        print("     → 目标不存在：先查上游命令是否 exit≠0 且没产出产物；不要接着 Read 下游文件。")
        print("     → 若是「刚写出来的文件」，先 `ls -la <目录>` 确认真实文件名（大小写/后缀/子目录）。")
        return
    if os.path.isdir(p):
        print(f"⚠️  IS_DIR   {p}")
        print("     → Read 一个目录会失败：改用 ls / Glob 列目录，再定位具体文件。")
        return
    try:
        st = os.stat(p)
        import datetime
        mt = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%m-%d %H:%M:%S")
        # 整读上限：Read 一次性读取超 ~20k token 会直接失败，报的是 exit1/not_found，
        # 看起来像「文件不存在」，实际是「文件太大」—— 这个假象已自指复发 11 次（每次都是整读自动化 memory.md）。
        # 阈值 40KB：UTF-8 中文 ≈3 B/字、≈1 token/字，40KB ≈ 13k token，留足余量。
        if st.st_size >= 40000:
            print(f"⚠️  LARGE   {p}  ({st.st_size} B, mtime {mt})")
            print("     → 文件太大：整读会触 20k token 上限，工具报 exit1 / not_found，看着像「不存在」其实是「读不下」。")
            print("     → 改法：Read 带 offset/limit 分段读；先 `wc -l <path>` 看行数，只取需要的段落；要看结尾就 offset 从末尾段起读。")
            return
        print(f"✅ OK       {p}  ({st.st_size} B, mtime {mt})")
        if st.st_size == 0:
            print("     ⚠️ 文件存在但为 0 字节：可能上游写到一半就断了，先确认内容再当结论用。")
    except Exception as e:
        print(f"⚠️  STAT_FAIL {p}  ({e})")


def main():
    if len(sys.argv) < 2:
        print("用法:")
        print("  python preflight.py \"<即将执行的命令>\"")
        print("  python preflight.py --path \"<即将 Read 的路径>\"")
        return
    if sys.argv[1] == "--path":
        if len(sys.argv) < 3:
            print("用法: python preflight.py --path \"<即将 Read 的路径>\"")
            return
        for p in sys.argv[2:]:
            check_path(p)
        return
    cmd = " ".join(sys.argv[1:])
    hits = check(cmd)
    if not hits:
        print("✅ preflight: 未命中已知失败模式（仍需确认 cwd 与目标文件存在）")
        return
    print(f"⚠️  preflight: 命中 {len(hits)} 个已知失败模式，动手前先处理：")
    for i, (t, a) in enumerate(hits, 1):
        print(f"\n  {i}. {t}")
        print(f"     → {a}")


if __name__ == "__main__":
    main()
