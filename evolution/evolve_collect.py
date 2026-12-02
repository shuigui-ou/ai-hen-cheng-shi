#!/usr/bin/env python3
# AI很诚实 · 自进化收集器 v1
# 作用：扫描全局执行记录 ~/.workbuddy/ai-honest/exec-*.jsonl（覆盖所有会话），
#       抽取错误信号（非零退出码 + 错误关键词），按 (tool, 错误类型) 归类，
#       产出结构化 collected_errors.jsonl 与人类可读 ERROR_REPORT.md。
# 设计原则：零人工搬运——agent 自己跑本脚本即可汇总跨会话错误，再据以改进。
import argparse, json, os, re, sys
from collections import Counter, defaultdict

REC_DIR = os.path.expanduser("~/.workbuddy/ai-honest")
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)))

# 错误类型桶（按优先级从上到下匹配，命中即记）。flag 统一在 re.search(..., re.I) 传。
BUCKETS = [
    ("exit_nonzero",   ""),  # 占位，由 exitCode 单独判定
    ("traceback",      r"traceback|exception|\berror:\s|raise\s+\w+error"),
    ("not_found",      r"no such file|not found|command not found|module not found|file does not exist|could not find"),
    ("permission",     r"permission denied|access is denied|eacces|eperm"),
    ("syntax",         r"syntax error|parse error|invalid syntax|jsondecodeerror|valueerror|typeerror"),
    ("network",        r"econnrefused|timeout|could not resolve|getaddrinfo|network is unreachable|connection reset"),
    ("auth",           r"unauthorized|authentication failed|\b401\b|\b403\b|invalid api key|permission"),
    ("generic_error",  r"\berror\b|failed|denied|fatal"),
]

def _iso(ms):
    """原始日志 ts 是毫秒时间戳；转成本地可读时间，转不了就返回空串（不猜）。"""
    try:
        import datetime
        v = float(ms)
        if v > 1e11:  # 毫秒
            v /= 1000.0
        return datetime.datetime.fromtimestamp(v).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def session_of(path):
    m = re.search(r"exec-([0-9a-fA-F\-]+)\.jsonl$", os.path.basename(path))
    return m.group(1) if m else "unknown"

def text_of(rec):
    """仅抽取响应输出文本（用于错误分类），避免把命令里出现的 'error' 字样误判为错误。"""
    parts = []
    resp = rec.get("response")
    if isinstance(resp, dict):
        for k in ("output", "stdout", "stderr", "stdout_tail", "stderr_tail", "error", "message"):
            v = resp.get(k)
            if isinstance(v, str) and v.strip():
                parts.append(v[:400])
    return "\n".join(parts)

def cmd_of(rec):
    """仅用于报告展示的上下文（命令/路径），不参与分类。"""
    inp = rec.get("input") or {}
    if isinstance(inp, dict):
        for k in ("command", "path", "pattern"):
            if inp.get(k):
                return str(inp[k])
    return ""

def classify(rec):
    """返回 (primary_type, [all_types], exit_code, snippet)。"""
    resp = rec.get("response") or {}
    exit_code = resp.get("exitCode") if isinstance(resp, dict) else None
    text = text_of(rec)
    types = []
    if exit_code is not None and exit_code != 0:
        types.append("exit_nonzero")
    for name, pat in BUCKETS[1:]:
        # 必须带 re.I：Python 的 "Traceback (most recent call last)" 首字母大写，
        # 不加忽略大小写会漏判，导致 LESSONS 里 [traceback] 长期显示「累计0次」。
        if pat and re.search(pat, text, re.I):
            types.append(name)
    # 次要类型：命令本身就在访问网络共享盘（\\host\share 或 //1.2.3.4/share）。
    # 这类失败多为挂起/超时/拒绝访问，stderr 未必带 timeout 字样，只靠文本分类会漏成纯 exit_nonzero，
    # 导致 LESSONS 里「[network] 累计0次」与模式段「网络共享盘 实测 2 次」自相矛盾。
    # 只加次要类型、不动 primary（primary 始终 exit_nonzero），保证跨轮可比。
    cmd_s = str((rec.get("input") or {}).get("command") or "")
    if types and "network" not in types and re.search(r"(\\\\[A-Za-z0-9_.\-]+\\|//\d{1,3}(?:\.\d{1,3}){3}/)", cmd_s):
        types.append("network")
    if not types:
        return (None, [], exit_code, "")
    primary = types[0]
    # 找到 snippet
    snippet = ""
    for name, pat in BUCKETS[1:]:
        if pat and re.search(pat, text):
            m = re.search(pat, text, re.I)
            s = m.start()
            snippet = text[max(0, s-60):s+120].replace("\n", " ")
            break
    return (primary, types, exit_code, snippet)


def artifact_kind(rec, text):
    """判定这条「非零退出」到底是不是真的失败。

    这一层是准确性的地基：把「策略拦截 / 用户取消 / 超时被杀 / 探针式 grep -c」
    从真实失败里摘出去，否则错误数会被系统性放大，护栏也会去防根本不存在的问题。
    返回 (kind, reason)。kind == "failure" 才算真失败。
    """
    err = str((rec.get("response") or {}).get("error") or "")
    cmd = str((rec.get("input") or {}).get("command") or "")
    # 自指噪音：agent 启动时去 Read 本自动化框架分配的私有 memory.md（automations/<id>/memory.md），
    # 多数会话里该文件此刻尚未生成 → Read 非零退出。这是框架自身行为，不是用户业务失败，
    # 也不代表「Read 前没确认存在」的写法问题（框架要求它读）。历史 61 条曾全被计入真失败，
    # 占真失败基线 30.8%、占 Read 真失败 69.8%，把头号护栏「Read 前确认存在」的数据灌了水。
    # 只匹配 tool=Read 且 path 指向 automations/<id>/memory.md；命令文本里「提到」该路径的
    # Bash 诊断命令不算（那是真的在分析，不是读文件），避免误伤。
    tool = rec.get("tool", "")
    pth = str((rec.get("input") or {}).get("path") or "").replace("\\", "/")
    if tool == "Read" and re.search(r"automations/[^/]+/memory\.md$", pth):
        return ("self_automation_memory", "读本自动化框架的私有 memory.md（框架行为，非用户业务失败）")
    # 中文文案同样表示策略拦截。必须判在 SIGTERM 之前：拦截回执里常同时带
    # "Exit Code: 1 / Signal: SIGTERM"（sandbox 先杀后报），只看 Signal 会把它
    # 误记成「超时被杀」，导致 LESSONS 环境约束段把拦截数算成超时数。
    if "Command blocked for security" in err or "命令被安全策略拦截" in err:
        return ("blocked_policy", "被安全策略拦截（非命令执行失败）")
    if "cancelled by user" in err or "Command was cancelled" in err:
        return ("cancelled_by_user", "用户主动取消（非命令执行失败）")
    sig = re.search(r"Signal:\s*(\w+)", err)
    if sig and sig.group(1) not in ("(none)", "none"):
        return ("killed_timeout", f"进程被 {sig.group(1)} 终止（超时/中断，非脚本报错）")
    # 探针式 grep -c：0 匹配即退出 1，且 stdout 里已明确 PASS 时属假失败
    if re.search(r"grep\s+-[a-zA-Z]*c\b", cmd) and "PASS" in text:
        return ("probe_false_failure", "grep -c 0 匹配导致非零退出，实际断言已 PASS")
    # 曾在此把 `ls -d 多候选路径 → exit2` 判为假失败（探测结果本身），已撤回：
    # 该写法缺 `|| true` 时确实会把整条 && 链打断，属可修的写法问题；且撤回前它在
    # 本自动化自身会话里同样出现，豁免会变成给自己开后门。改为在 LESSONS 里加护栏
    # 「多候选路径探测必须容错」，而不是从错误基线里抹掉。
    return ("failure", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", default=REC_DIR, help="exec jsonl 目录或单文件")
    ap.add_argument("--limit", type=int, default=0, help="每文件最多读多少行(0=全部)")
    args = ap.parse_args()

    files = []
    if os.path.isdir(args.records):
        for fn in sorted(os.listdir(args.records)):
            if fn.startswith("exec-") and fn.endswith(".jsonl"):
                files.append(os.path.join(args.records, fn))
    else:
        files = [args.records]

    collected = []
    per_tool = Counter()
    per_type = Counter()
    per_session = Counter()
    per_pair = Counter()  # (tool, primary)
    per_kind_fail = Counter()
    per_kind_artifact = Counter()

    for fp in files:
        sid = session_of(fp)
        try:
            with open(fp, encoding="utf-8") as f:
                for i, line in enumerate(f):
                    if args.limit and i >= args.limit:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except Exception:
                        continue
                    primary, types, ec, snip = classify(rec)
                    if not primary:
                        continue
                    tool = rec.get("tool", "?")
                    inp = rec.get("input") if isinstance(rec.get("input"), dict) else {}
                    # 4000 字符：1000 时常把长命令的尾部（真正失败的 `node /tmp/x`
                    # 一行）截掉，回测就看不到命中，覆盖率被系统性低估。
                    cmd = str(inp.get("command") or "")[:4000]
                    pth = str(inp.get("path") or "")[:1000]
                    kind, reason = artifact_kind(rec, text_of(rec))
                    # Read 类失败没有 command，仅有 path；不补 path 会让 KB 里整段无实例、无法定位。
                    # 同时：Read 带路径却非零退出、且响应无任何报错文本时，主因几乎都是「目标不存在/不可读」，
                    # 补记 secondary not_found，让 [not_found] 护栏能统计到这类失败。
                    # 只加次要类型、不改 primary，保证跨轮 primary 统计可比。
                    if tool == "Read" and pth and "not_found" not in types:
                        types = types + ["not_found"]
                    # ts 原样带出原始日志的毫秒时间戳：此前产物无任何时间字段，
                    # 消费方想按时间排序/定位「本轮新增」只能猜字段名（实测 6323cfca
                    # 因此 KeyError: 'ts'），各轮也只能靠日志文件 mtime 近似。
                    collected.append({
                        "session": sid,
                        "ts": rec.get("ts"),
                        "ts_iso": _iso(rec.get("ts")),
                        "tool": tool,
                        "exit_code": ec,
                        "types": types,
                        "primary": primary,
                        "command": cmd or pth,
                        "path": pth,
                        "kind": kind,
                        "kind_reason": reason,
                        "counted": kind == "failure",
                        "snippet": snip,
                    })
                    per_tool[tool] += 1
                    per_type[primary] += 1
                    per_session[sid] += 1
                    per_pair[(tool, primary)] += 1
                    if kind == "failure":
                        per_kind_fail[kind] += 1
                    else:
                        per_kind_artifact[kind] += 1
        except Exception as e:
            print(f"[warn] 读 {fp} 失败: {e}", file=sys.stderr)

    # 输出结构化
    out_jsonl = os.path.join(OUT_DIR, "collected_errors.jsonl")
    with open(out_jsonl, "w", encoding="utf-8") as f:
        for c in collected:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    # 输出报告
    out_md = os.path.join(OUT_DIR, "ERROR_REPORT.md")
    with open(out_md, "w", encoding="utf-8") as f:
        f.write("# 跨会话错误收集报告\n\n")
        n_fail = sum(n for k, n in per_kind_fail.items())
        n_art = sum(n for k, n in per_kind_artifact.items())
        f.write(f"- 扫描文件数: {len(files)}\n")
        f.write(f"- 非零退出记录总数: {len(collected)}\n")
        f.write(f"- **其中真失败: {n_fail}**；非失败（策略拦截/取消/超时被杀/探针假失败/自指噪音）: {n_art}\n")
        if per_kind_artifact:
            f.write("- 非失败构成: " + "、".join(f"{k}×{v}" for k, v in per_kind_artifact.most_common()) + "\n")
        f.write("\n> 真失败 = 命令确实执行并报错。策略拦截/用户取消/超时被杀属「没跑成」而非「跑错了」，"
                "探针式 grep -c 属「测法导致假失败」，自指噪音（读本自动化框架尚未生成的私有 memory.md）属「框架自身行为」，"
                "这几类都不计入错误基线，否则会放大错误数并误导护栏。\n\n")
        f.write("## 按工具分布（非零退出口径，含非失败）\n\n")
        for tool, n in per_tool.most_common():
            f.write(f"- {tool}: {n}\n")
        f.write("\n## 按错误类型分布（非零退出口径，含非失败）\n\n")
        for t, n in per_type.most_common():
            f.write(f"- {t}: {n}\n")
        f.write("\n## 按 (工具, 类型) 热点（非零退出口径，含非失败）\n\n")
        for (tool, t), n in per_pair.most_common(20):
            f.write(f"- {tool} / {t}: {n}\n")
        f.write("\n## 按会话分布（非零退出口径，含非失败；Top 10）\n\n")
        for sid, n in per_session.most_common(10):
            f.write(f"- {sid}: {n}\n")
        f.write("\n## 样本（前 30 条）\n\n")
        for c in collected[:30]:
            f.write(f"### [{c['tool']}] {c['primary']} (exit={c['exit_code']}) {'' if c['counted'] else '［非失败:'+c['kind']+'］'}\n")
            f.write(f"- session: {c['session']}\n")
            if c["command"]:
                f.write(f"- command: `{c['command'][:200]}`\n")
            if c["snippet"]:
                f.write(f"- snippet: {c['snippet']}\n")
            f.write("\n")

    n_fail = sum(per_kind_fail.values())
    n_art = sum(per_kind_artifact.values())
    print(f"扫描文件: {len(files)} | 非零退出: {len(collected)} | 真失败: {n_fail} | 非失败: {n_art}")
    print(f"非失败构成: {dict(per_kind_artifact.most_common())}")
    print(f"按工具: {dict(per_tool.most_common())}")
    print(f"按类型: {dict(per_type.most_common())}")
    print(f"产出: {out_jsonl}")
    print(f"报告: {out_md}")

if __name__ == "__main__":
    main()
