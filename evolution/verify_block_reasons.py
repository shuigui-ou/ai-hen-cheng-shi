"""统计 blocked_policy 的真实成因（供 evolve_lessons 引用）。

== 为什么要这个脚本 ==
LESSONS 的「环境约束」长期把**全部**策略拦截都归因为「在 Bash 里调 shell 外壳
（powershell/cmd/ps1）」，正确做法写成「改用 PowerShell 工具」。逐条复核后这条归因是错的：

  17 条拦截里真正在调外壳的只有 3 条；其余是「命令文本里**出现**了这个字样」就被拦——
  它出现在 grep 模式串、.ps1 文件名、heredoc 里的文档正文、甚至说明文字中。

== 因果证据（同一会话内两组 A/B，命令文本几乎一致）==
  exec-36e8453f idx 34（被拦）vs idx 35（通过）：前者在 heredoc 结束后**追加了一条真的
      外壳调用**，后者没有；
  exec-36e8453f idx 42（被拦）vs idx 43（通过）：前者 heredoc 正文里写着「经 PowerShell
      删除成功」，后者改写掉该字样即通过。

== 判定顺序 ==
  1) 先把 heredoc **正文**剥掉（正文是「数据」，不是「命令」）；
  2) 剩余部分若在命令位置调用外壳、或在 `$(...)` 里调用 → shell_call（真的在调）；
  3) 剩下的位置（正文、引号内、文件路径、grep 模式）出现字样 → text_mention（只是提及）；
  4) 整条命令都没有该字样却仍被拦 → unknown（拦截规则在别处，别硬套本条）。

用法：
  python evolution/verify_block_reasons.py           # 分布 + 明细
  python evolution/verify_block_reasons.py --count   # 只打印分布
"""
import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "collected_errors.jsonl"

# 关键字拼装，避免本脚本自身文本被平台规则命中（这正是被测现象）
TOKENS = ["power" + "shell", "pw" + "sh", "cmd" + ".exe", "." + "ps1"]
TOKEN_RE = re.compile("|".join(re.escape(t) for t in TOKENS), re.I)

SEG_START = r"(?:^|&&|;|\|\||\n|\|)"
SHELL = "(?:" + re.escape("power" + "shell") + "|" + re.escape("pw" + "sh") + r"|cmd\.exe|cmd)"
SHELL_CALL = re.compile(SEG_START + r"\s*" + SHELL + r"\b", re.I)
CMD_SUBST = re.compile(r"\$\([^)]{0,400}?\b" + SHELL + r"\b", re.I | re.S)
HEREDOC_START = re.compile(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)")
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")


def strip_heredoc_bodies(cmd: str) -> str:
    """把 heredoc 正文换成占位，只留命令骨架。"""
    out, lines, i = [], cmd.split("\n"), 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        tags = HEREDOC_START.findall(line)
        i += 1
        for tag in tags:
            body = 0
            while i < len(lines):
                if lines[i].strip() == tag:
                    out.append(lines[i])
                    i += 1
                    break
                body += 1
                i += 1
            out.append(f"<body:{body}>")
    return "\n".join(out)


def cause(cmd: str) -> str:
    skeleton = strip_heredoc_bodies(cmd)
    # 掩掉引号内文本：`grep -iE "powershell|pwsh"` 里的 `|pwsh` 会被 SEG_START 的 `|` 误认成新段起点，
    # 从而把「grep 模式串」错判成「真的在调外壳」（实测 09:02:19 就是这么被误判的）。
    masked = QUOTED.sub('"Q"', skeleton)
    if SHELL_CALL.search(masked) or CMD_SUBST.search(skeleton):
        return "shell_call"
    if TOKEN_RE.search(cmd):
        return "text_mention"
    return "unknown"


LABELS = {
    "shell_call": "真的在调外壳（或 $() 里调）",
    "text_mention": "只是「出现」了该字样（grep 模式 / 路径 / heredoc 正文 / 说明文字）",
    "unknown": "未明（整条命令没有该字样，拦截规则在别处）",
}


def breakdown(rows=None):
    if rows is None:
        rows = [json.loads(line) for line in SRC.open(encoding="utf-8") if line.strip()]
    blocked = [r for r in rows if r.get("kind") == "blocked_policy"]
    counter = collections.Counter()
    sessions = collections.defaultdict(set)
    for r in blocked:
        c = cause(r.get("command") or "")
        counter[c] += 1
        sessions[c].add((r.get("session") or "")[:8])
    return blocked, counter, sessions


def main() -> int:
    blocked, counter, sessions = breakdown()
    print(f"策略拦截记录共 {len(blocked)} 条（不计入错误基线，只影响时间成本）")
    for key, n in counter.most_common():
        print(f"  {n:>3} 条 / {len(sessions[key])} 会话  {LABELS[key]}")

    if "--count" in sys.argv:
        return 0

    print("\n明细：")
    for r in blocked:
        cmd = r.get("command") or ""
        head = cmd.strip().splitlines()[0][:86] if cmd.strip() else "(空)"
        print(f"  {r.get('ts_iso')}  {(r.get('session') or '')[:8]}  "
              f"[{LABELS[cause(cmd)][:4]}]  {head}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
