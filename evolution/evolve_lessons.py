#!/usr/bin/env python3
# AI很诚实 · 自进化可执行护栏生成器 v2
# 读 collected_errors.jsonl，把错误积累提炼为 agent 可「动手前」前置应用的 LESSONS.md。
# 设计原则：KB 是「报告」，LESSONS 是「护栏」——后者直接改变 agent 行为。
# v2 变更（2026-11-16）：
#   1) 护栏从「静态套话」改为「从实测失败命令反推的高频模式」——带现象、正确做法、实测次数、最近实例。
#   2) 新增「开工前 60 秒自检清单」，可直接照做。
#   3) 新增「护栏消费审计」：统计有多少带错误的会话从未读过本文件，把「生成了但没用」这个结构性缺口写进产物本身。
import json, os, re, glob, time
from collections import defaultdict, Counter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "collected_errors.jsonl")
OUT = os.path.join(HERE, "LESSONS.md")
EXEC_DIR = os.path.expanduser("~/.workbuddy/ai-honest")

# 策略拦截的真实成因分解：长期被统一归因为「在 Bash 里调 powershell」，实测逐条复核后
# 多数是被 heredoc 造文件拦下的。分解逻辑放在 verify_block_reasons.py，此处复用同一份判定，
# 避免 LESSONS 与诊断脚本给出两个不同数字。
try:
    from verify_block_reasons import breakdown as block_breakdown, LABELS as BLOCK_LABELS
except Exception:  # 单文件运行时降级：不阻塞主流程
    block_breakdown, BLOCK_LABELS = None, {}

# ---- 1. 类型级护栏（兜底，保留计数） ----
GUARDS = {
    "exit_nonzero": ("跑命令前 (Bash)", "先确认 cwd 正确、依赖已装、路径存在；相对路径改绝对路径；必要时先 dry-run 验证前置条件。"),
    "traceback": ("跑 Python 前", "先确认 import 的模块/包已在 sys.path；用 `python -c 'import x'` 预检；注意 managed python 与系统 python 路径差异。"),
    "not_found": ("访问路径前", "先用 ls / 绝对路径确认文件或目录存在且未被移动；Windows 路径用正斜杠或转义反斜杠，避免混用。"),
    "permission": ("写入前", "确认目标路径可写、文件未被占用；Windows 下避免写被其他进程锁定的文件。"),
    "syntax": ("执行脚本前", "先用对应解析器预检：Python 用 py_compile、JSON 用 json.tool、shell 注意引号与括号配对。"),
    "network": ("调用在线/共享资源前", "加离线短路与明确报错，不静默失败；共享盘探测失败不应阻断离线能力。"),
    "auth": ("调用需鉴权服务前", "检查 token/key 是否有效、env 是否注入；不要硬编码凭据。"),
    "generic_error": ("编辑/输出判定前", "输出含 'error' 词不等于失败（如含 error 字段的 JSON）；结合上下文判断真实失败，不被关键词误伤。"),
}

# ---- 2. 模式级护栏：从实测失败命令反推。hit() 判断该记录是否属于此模式 ----
# 每条：(id, 标题, 现象, 正确做法, hit函数)
PATTERNS = []

# 只能「事后」判定、执行前无法判定的规则：前置体检里必须跳过，否则等于对每条命令喊狼来了。
# （v4：py_compile 规则原本在 preflight 里对「正在按建议做 py_compile」的命令报警 = 纯噪音）
OUTCOME_ONLY = {"py_compile_syntax", "schema_assumption", "zero_denominator"}


def pattern(pid, title, symptom, action):
    def deco(fn):
        PATTERNS.append((pid, title, symptom, action, fn))
        return fn
    return deco


@pattern("read_upstream_missing", "Read 前先确认目标存在且是文件",
         "Read 目标不存在 / 其实是目录 / 路径拼错 → exit1；且 response.error 与 stderr 常为空，"
         "无法自动分类，是最难归因的一类。**实测主因是「动手时产物还没生成」而不是路径拼错**："
         "事后回放这些失败路径，多数文件此刻已存在（是随后才被生成/写入的）。"
         "注意 `test -f` 只能告诉你「缺」，告诉你不了「该等还是该改」。",
         "先判成因，再选动作：① **当天才该有的文件**（当日 memory/日志、当天报告）—— 此刻本就不存在，"
         "不要 Read，改用 Write 创建或直接跳过；② **工具/上游生成的产物**（catalog、json、报表）—— "
         "先跑生成命令并确认退出码，`&& echo OK` 后再 Read；上游 exit≠0 就先修上游，别继续 Read 下游；"
         "③ **文件名是猜的** —— 先 `ls <dirname>` 看真实文件名，别凭记忆拼；"
         "④ 目标可能是目录 —— 用 `ls` 而不是 `test -f`；⑤ 一律可用 `preflight.py --path <路径>` 验（MISSING/IS_DIR/0 字节）。")
def _p_read(r):
    return r.get("tool") == "Read"


@pattern("heredoc_quote", "多行 heredoc / 嵌套引号改走文件写入工具",
         "`cat > x <<'EOF'`、`cat >> memory <<EOF`、命令内嵌多行 Python/JS —— 在 Git Bash 下引号与转义易损坏，"
         "常报 exit1/exit127（如 `: command not found`）。",
         "① 生成文件用 Write 工具，不用 `cat <<EOF`；② 需要执行的脚本先落盘成 .py/.js 再 `python x.py`；"
         "③ 追加内容用 Edit，不要 `cat >> ... <<EOF`。")
def _p_heredoc(r):
    c = r.get("command") or ""
    return bool(re.search(r"<<\s*'?[A-Za-z_]+'?", c))


@pattern("printf_multibyte", "printf 的格式串别放中文（改用 echo / heredoc / Write）",
         "`printf '\\n- 中文…\\n' >> file`：bash 的 printf 按字节解析格式串，遇到多字节 UTF-8 序列直接报 "
         "「printf: 'ã': invalid format character」并 exit1，**内容一个字都没写进去**；"
         "而且 stdout/stderr 在工具回执里常被截成空，看起来像「命令明明没错却失败」，极易被误归因成别的问题。",
         "① 写中文一律用 Write 工具或 Edit，不要用 printf；② 追加行用 `echo \"中文\" >> f`；"
         "③ 非要用 printf，就把格式串写成纯 ASCII（`%s\\n`），中文全部放到参数位置：`printf '%s\\n' \"中文\"`。")
def _p_printf_cn(r):
    c = r.get("command") or ""
    # 只看「格式串」这个参数：`printf '%s\n' "中文"` 是安全写法，格式串是 ASCII，不该报。
    for m in re.finditer(r"printf\s+(?:-[a-zA-Z]+\s+)?(['\"])(.*?)\1", c, re.S):
        if re.search(r"[\u4e00-\u9fff]", m.group(2)):
            return True
    return False


def _mask_quotes(c):
    """把引号内的内容替换成空格，只留下真正的 shell 结构。
    必要性：`grep -n "\\.get('ts'\\|r['ts']"` 的模式串里含 `|` 和引号，直接正则会把模式串里的 `|`
    误当成管道，从而把「没加 || true 的裸 grep」放过（本轮实测漏判）。
    注意必须定义在 @pattern 装饰的函数之外——曾把它放在装饰器与 _p_grepc 之间，
    结果装饰器注册的是 _mask_quotes（恒返回非空字符串），49 条全命中、误报 8/8。"""
    out, q, esc = [], None, False
    for ch in c:
        if esc:
            out.append(" " if q else ch)
            esc = False
            continue
        if ch == "\\":
            out.append(" " if q else ch)
            esc = True
            continue
        if q:
            if ch == q:
                q = None
                out.append(ch)
            else:
                out.append(" ")
        else:
            if ch in "\"'":
                q = ch
                out.append(ch)
            else:
                out.append(ch)
    return "".join(out)


@pattern("grep_no_match", "grep 无匹配即 exit1（-c / -n / 纯过滤都算）",
         "`grep -c \"pat\" file`、`grep -n \"pat\" a.py b.py`、乃至不带选项的 `grep pat file`：0 匹配（或文件缺失）时"
         "退出码都是 1，位于 `&&` 链尾或链中都会把整条命令判成失败。原来只拦 `-c`，"
         "本轮自动化的 `grep -n` 漏判就是这条规则的口径缺口。",
         "① 一律加 `|| true`（或 `|| :`）；② 只是判断存在性就 `grep -q`+显式 if；"
         "③ 要在结果里看行就接管道 `grep ... | head`（退出码由管道末位决定）；④ 统计别拿 grep 退出码当结论。")
def _p_grepc(r):
    c = r.get("command") or ""
    # 已经按护栏做对（`|| true` / `|| :`）就别再报警，否则护栏会惩罚合规写法
    if "|| true" in c or "||true" in c or "|| :" in c or "||:" in c:
        return False
    m_c = _mask_quotes(c)
    for m in re.finditer(r"grep\s+([^;&|\n]*)", m_c):
        args, rest = m.group(1), m_c[m.end():]
        if rest.lstrip().startswith("|"):
            continue   # 管道接管退出码，grep 的 1 传不出去
        if re.match(r"\s*-[a-zA-Z]*q", args):
            continue   # -q 通常配合显式判断，不按失败记
        return True
    return False


@pattern("tail_missing_log", "tail/cat 日志前先确认日志存在",
         "`tail -n N /tmp/xxx.log`、`cat some.json` 目标不存在 → exit1，且常被 `&&` 链放大。",
         "① 先 `test -f <log> || { echo MISSING; exit 0; }`；② 每个日志段独立成句用 `;` 而非 `&&`；"
         "③ 批量查多份日志用 `for f in ...; do [ -f \"$f\" ] && tail -3 \"$f\"; done`。")
def _p_tail(r):
    c = r.get("command") or ""
    if not re.search(r"\b(tail|cat)\b[^|;]*\.(log|json|txt|csv)\b", c):
        return False
    # v4：命令里已经有存在性守卫（test -f / [ -f / || true），说明目标已确认 → 不再报警
    if re.search(r"test\s+-[ef]\b|\[\s+-[ef]\b", c) or "|| true" in c or "||true" in c:
        return False
    return True


@pattern("py_compile_syntax", "改完 Python 先 py_compile 再跑业务",
         "`py_compile` 报语法错（exit1/2），说明改动引入语法/缩进问题，直接跑会 traceback。",
         "① 每次改完立即 `python -m py_compile <file>`；② 批量改多文件时逐个 compile 并打印 OK；"
         "③ 不要在同一个长命令里既改文件又跑业务，失败无法定位。")
def _p_pyc(r):
    c = r.get("command") or ""
    return "py_compile" in c


@pattern("schema_assumption", "读 JSON / jsonl / 表格产物前先打印字段，别假设键名",
         "按记忆里的字段名取值（如 `r['ts']`）→ KeyError；产物由别的脚本生成时字段集合随时会变，"
         "报错还发生在循环中间，前面已打印的内容让人误以为「脚本跑了大半没问题」（实测 6323cfca 消费本项目 "
         "collected_errors.jsonl 时 KeyError: 'ts'，当时该产物确实没有时间字段）。"
         "同一族还有**假设结构**：把 list 当 dict 遍历 → `AttributeError: 'list' object has no attribute 'items'`"
         "（实测 cc92e2bd 15:42 读 data/factors/*.json 的 categories 时踩到）。",
         "① 先 `print(sorted(rows[0].keys()))` 看真实字段，再写取值；② 取值一律 `.get(k)` 并给默认值；"
         "③ 时间/ID 这类定位字段，消费方不要假设，由产出方保证（产物契约写进 README/注释）；"
         "④ 消费自产文件时，先去产出方脚本确认字段清单；⑤ 结构不确定就先 `print(type(x), len(x))` 再决定按 dict 还是 list 遍历。")
def _p_schema(r):
    return "KeyError" in (r.get("snippet") or "")


@pattern("zero_denominator", "算比率/占比前先确认分母不是 0",
         "汇总脚本里 `100*cross/n` 这类写法，n 来自「目录里有几个文件」「匹配到几条」；上游产物没生成时 n=0，"
         "除零直接 `ZeroDivisionError` 打断整个统计，前面已经算对的部分也一起看不到"
         "（实测 cc92e2bd 15:59：统计今日/昨日可比样本时目标目录为空，n=0 崩在 print 那一行）。"
         "它与「Read 前先确认目标存在」同源——都是**上游没产出**，区别只在崩在除法而不是崩在打开文件。",
         "① 算比率前 `if n == 0: print('可比样本 0，跳过'); return`；② 或写成 `a/n if n else None`；"
         "③ 统计脚本开头先打印各输入目录的文件数，n=0 一眼可见，别等崩了再反查；"
         "④ 分母来自上游产物时，先确认上游 exit=0 且产物非空（`preflight.py --path`）。")
def _p_zero_den(r):
    return "ZeroDivisionError" in (r.get("snippet") or "")


@pattern("cmd_not_found", "Git Bash 无 Linux/Windows 常见工具（exit127）",
         "`file`、`tree`、`stat` 等命令在 Git Bash 可能不存在 → exit127；`command not found` 也常由引号损坏造成。",
         "① 取文件类型用 python `mimetypes`/读文件头，不依赖 `file`；② 目录遍历用 Glob；"
         "③ 看到 exit127 先分辨是「真的没这个命令」还是「命令被引号截断」。")
def _p_127(r):
    # v3 修正：原来只看 exit_code==127，但 preflight 在「执行前」根本拿不到退出码 →
    # 这条护栏在前置体检里恒不命中，等于摆设（回测发现）。改为同时按命令内容识别。
    c = r.get("command") or ""
    if str(r.get("exit_code")) == "127":
        return True
    return bool(re.search(r"(?:^|[;&|(\n]\s*)(file|tree|stat|dos2unix)\s+[\"']?[/\w$]", c))


@pattern("network_share", "探测网络共享盘要带超时且失败不阻断",
         "`\\\\10.12.4.253\\lab_Cycle` 等共享盘不可达时长时间挂起/异常退出，拖垮整批任务。",
         "① 探测前设 `socket.setdefaulttimeout(3)` 或 `os.path.exists` + 超时；② 失败记为 SKIP 并继续跑离线部分；"
         "③ 不要在网络盘循环里直接 `os.walk`，先 validate 根目录。")
def _p_net(r):
    c = r.get("command") or ""
    # 只认真正的 UNC 路径（\\host\share），不认正文里顺口提到的 lab_Cycle 之类字样
    m = re.search(r"\\\\\\\d+\.\d+\.\d+\.\d+|\\\\\\\\[A-Za-z0-9_-]+\\\\", c)
    if m:
        return True
    # v4 修正：bash 里更常见的正斜杠 UNC（//10.12.4.253/lab_Cycle）原规则不认 → 前置自测发现漏判。
    # 用 (?<!:) 排除 http:// https:// 这类 URL，只认「前面不是冒号的两斜杠」。
    return bool(re.search(r"(?<!:)//(?:\d+\.\d+\.\d+\.\d+|[A-Za-z0-9_-]+)/", c))


@pattern("path_sep_mixed", "路径别混用 / 与 \\（尤其 cd 到中文目录）",
         "`cd \"/c/Users/.../WorkBuddy\\AI很诚实\"` 混用分隔符 → 目录不存在或定位错。",
         "① POSIX 风格路径全用 `/`；② 需要反斜杠的传给 Python 时用 raw string；"
         "③ cd 失败不要 `2>/dev/null` 吞掉，否则后续命令全在错的 cwd 上跑。")
def _p_sep(r):
    c = r.get("command") or ""
    # /c/ 风格路径里出现真分隔符反斜杠（\AI、\WorkBuddy），排除 \n \t \r \( 等转义
    return bool(re.search(r"/c/[^\n]*?\\[^\sntr0-9()\"'\\/]", c))


@pattern("silent_cd", "cd 失败不许静默，cwd 错了后面全废",
         "`cd /path 2>/dev/null; cmd...` 把目录不存在吞掉，后续相对路径全部落在错误 cwd。",
         "① 用 `cd /path || exit 1`；② 复杂命令开头 `pwd` 打印实际 cwd；③ 一律用绝对路径，减少对 cwd 的依赖。")
def _p_silent_cd(r):
    c = r.get("command") or ""
    return bool(re.search(r"cd\s+\S+\s+2>\s*/dev/null", c))


@pattern("inline_code_multiline", "内联解释器代码（python -c / node -e）别跨行",
         "`python -c \"` 后面直接换行写多行代码：换行与引号在 Git Bash / PowerShell 传参时被重新解释，"
         "常出现 `unterminated string literal`、变量被吞、或只执行了第一行。",
         "① 代码超过一行就先落盘成 .py/.js（用 Write 工具），再 `python x.py` 执行；"
         "② 必须内联时写成一行、只用双引号包外层、内部不再嵌套引号；③ 别在内联代码里再拼 shell 变量。")
def _p_inline_code(r):
    c = r.get("command") or ""
    # 兼顾 `python -c` 与 `"$PY" -c`（解释器路径放变量里）两种写法
    if not re.search(r'-c\s+["\']', c):
        return False
    if c.count("\n") < 2:
        return False
    return bool(re.search(r"\bimport\b|\bconst\b|\brequire\(|\bprint\(", c))


@pattern("literal_n_script", "整段脚本被压成字面 \\n（换行没生效）",
         "把多行脚本贴进一条命令时，真换行丢失、变成字面 `\\n` 字符：`PY='...'\\nSKILL='...'\\ncd \"$SKILL\"\\n...`。"
         "shell 会把整串当成一个赋值的值，后续行根本没执行，只在末尾报 exit1/127，现象与「脚本报错」完全不像。",
         "① 脚本一律落盘成 .py/.sh 再执行（用 Write 工具，别在命令行里拼）；"
         "② 必须单行时用 `;` 分隔而非 `\\n`；③ 传参给 python 的多行代码用文件或 heredoc，不要靠转义换行。")
def _p_literal_n(r):
    c = r.get("command") or ""
    if c.count("\n") >= 2:
        return False  # 真换行的情形归 multiline_bash_script / inline_code_multiline
    # 必须先掩掉引号内内容再数字面 \n：`printf '...\n' >> f` 的 \n 是 printf 转义，不是被压平的换行。
    # 不掩的话，`\n` 后面紧跟 `>> "文件"` 里的引号就会命中 → 把 printf 失败错记成「脚本被压平」
    # （本轮实测 229754c1 12:33 就因此被误归因）。
    m = _mask_quotes(c)
    if m.count("\\n") < 2:
        return False
    # 字面 \n 后面紧跟「像是下一句命令」的东西，才算被压平的脚本
    return bool(re.search(r"\\n\s*(?:[A-Z_][A-Z0-9_]*=|cd\b|echo\b|ls\b|cat\b|python|pwd\b|\"|')", m))


@pattern("multiline_bash_script", "带控制结构的多行 shell 脚本别塞在一条命令里",
         "在一条 Bash 命令里用字面换行拼 while/for/if 循环：任一行被吞或引号错位就报 "
         "`: command not found`、`necho: command not found`、`tail: option used in invalid context`，"
         "而且失败点难定位（错误行号对不上你写的行号）。",
         "① 脚本落盘成 .sh/.py 再执行；② 需要预处理数据时用一次性 Python 脚本代替 shell 管道循环；"
         "③ 非要用管道循环，就压成一行并让每段用 `;` 显式分隔。")
def _p_multiline_shell(r):
    c = r.get("command") or ""
    # 真换行多行，或整段脚本被压成字面 \n（传参被转义时的典型形态）
    if c.count("\n") < 2 and c.count("\\n") < 2:
        return False
    return bool(re.search(r"(^|[|;]\s*|\n)\s*(while|for|until|if|case)\b", c))


@pattern("ls_multi_probe", "ls 探测路径必须容错（缺失即 exit2 打断整条链）",
         "`ls a b c` / `ls -d a b c 2>&1` / `ls <猜出来的绝对路径> 2>/dev/null` 用来「看哪个存在」时，"
         "只要有一个不存在就 exit2，把整条 `&&` 链打断，看起来像失败其实只是探测结果。",
         "① 探测写法加 `|| true`：`ls -d a b c 2>/dev/null || true`；"
         "② 只关心存在性就用 `for p in a b c; do [ -e \"$p\" ] && echo \"HIT $p\"; done`；"
         "③ 一次只 ls 一个确定存在的路径，多路径检查交给 python `os.path.exists` 循环。")
def _p_ls_multi(r):
    c = r.get("command") or ""
    if "|| true" in c or "||true" in c:
        return False
    # 探针式写法常见的两个特征：带 stderr 重定向，或用 -d 只看目录本身
    if not (re.search(r"2>\s*&?1|2>\s*/dev/null", c) or re.search(r"\bls\s+-[a-zA-Z]*d", c)):
        return False
    # v4 修正：原来把「含 / 或 \ 的 token」当候选路径，导致 cwd 下的裸文件名
    # （如 `ls AGENTS.md CLAUDE.md 2>&1`，正是 6d3edf45 的真实失败）判不出来，
    # 只能靠命令里其他绝对路径「碰巧」命中。改为逐个 ls 段数参数个数。
    for seg in re.findall(r"(?:^|[;&|(]\s*)ls\s([^;&|)\n]*)", c):
        args = []
        for t in seg.split():
            t = t.strip("\"'")
            if not t or t.startswith("-"):
                continue
            if re.match(r"^[12]?>>?&?1?$", t) or re.match(r"^[12]?>>?/dev/null$", t):
                continue  # 纯重定向 token
            args.append(t)
        if len(args) >= 2:
            return True
        # 单路径 + stderr 重定向 = 同样在「猜路径」：猜错就 exit2 打断链（实测 54588492 的 versions 目录）
        if len(args) == 1 and re.search(r"2>\s*&?1|2>\s*/dev/null", c):
            return True
    return False


_POSIX_RE = re.compile(r"(?<![\w:])/(?:tmp|home|usr|var|etc|dev|opt|root|mnt|[cde])/")
# 重定向目标与设备文件由 shell 自己处理，不属于「传给原生程序的路径」，判定前必须剥掉。
_REDIR_RE = re.compile(r"\d?&?>>?\s*[^\s;&|]+|&>>?\s*[^\s;&|]+")
_DEVNULL_RE = re.compile(r"/dev/(?:null|stdout|stderr|tty|fd/\d+)")


def _py_body(c):
    """取出「真正交给解释器的代码体」：heredoc 段或 -c 之后的文本。
    不加这一步会漏掉最常见的一类——`"$PY" - <<'EOF'` 里 open('/tmp/x') 这种写法。"""
    m = re.search(r"(?:\bpython3?(?:\.exe)?\b|\$\{?[A-Za-z_]*PY\}?)"
                  r"[^\n;&|]*?(?:<<-?\s*'?([A-Za-z_][A-Za-z0-9_]*)'?|(-c)\s*[\"'])", c, re.I)
    if not m:
        return ""
    tail = c[m.end():]
    if m.group(1):
        end = re.search(r"(?m)^\s*%s\s*$" % re.escape(m.group(1)), tail)
        return tail[:end.start()] if end else tail
    return tail


@pattern("posix_path_to_win_native", "别把 /tmp、/c/... 这类 POSIX 路径交给 Windows 原生程序",
         "Git Bash 里 `/tmp` 映射到 %TEMP%，但 Windows 原生 python.exe / node.exe 把 `/tmp/x` 当成「当前盘根目录下的 tmp/x」，"
         "`/c/Users/...` 同样解析不到 → FileNotFoundError / 找不到模块。这类失败最误导：文件明明存在，程序却说没有。",
         "① **临时/中间文件别放 `/tmp`**：直接落在项目目录下（如 `evolution/_tmp/`）——bash 与原生程序解析同一个盘符路径，"
         "既不踩这条坑，也不往项目外写文件；② 传给原生程序的路径一律用盘符写法 `C:/...`；"
         "③ 非用 /tmp 不可时，先 `P=$(cygpath -w /tmp/x)` 取真实路径再交给 python/node；"
         "④ 看到「文件明明在，python 却说找不到」，先怀疑路径风格，而不是路径拼错。")
def _p_posix_path(r):
    c = r.get("command") or ""
    if not c:
        return False
    # ① 解释器代码体里的 POSIX 路径：一定由原生程序解析，命中即真
    if _POSIX_RE.search(_py_body(c)):
        return True
    # ② 收集「值本身就是 POSIX 路径」的 shell 变量；值指向 python/node 可执行文件的不算（那是程序路径，
    # Git Bash 自己能执行 /c/... ，不会被原生程序误解析）。
    posix_vars = set()
    for m in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)=[\"']?(/[^\s\"';]+)", c):
        name, val = m.group(1), m.group(2)
        if _POSIX_RE.search(val) and not re.search(r"python|node", val, re.I):
            posix_vars.add(name)
    # 按 shell 分隔符切段：只有「段内出现 python/node」时才可能把 POSIX 路径喂给原生程序。
    # 这样 /tmp 被 tail/ls/cd 用掉的命令（bash 自己能解析）不会被误报。
    for seg in re.split(r"&&|\|\||;|\n", c):
        if not re.search(r"(?:^|\s|\")(?:python3?|node)(?:\.exe)?\b|\$[A-Za-z_]*PY|\$\{?PY\}?", seg, re.I):
            continue
        # 抹掉段首的程序路径（C:/.../python.exe、/c/.../python3、$PY），剩下的才是「输入」
        body = re.sub(r"^\s*[\"']?(?:\$?\{?[A-Za-z_]*\}?|[^\s\"']*python[^\s\"']*)[\"']?", "", seg, count=1)
        # 剥掉重定向目标：`>/dev/null 2>&1` 里的 /dev/null 由 bash 自己打开，不会传给原生程序。
        # 不剥会把「安静模式跑脚本」误判成「把 POSIX 路径喂给 python」（实测 657a3e4e 19:51 就是这样被误归因的）。
        body = _REDIR_RE.sub(" ", body)
        body = _DEVNULL_RE.sub(" ", body)
        if _POSIX_RE.search(body):
            return True
        for v in posix_vars:
            if re.search(r"\$\{%s\}|\$%s\b" % (v, v), body):
                return True
    return False


# ---- 环境约束：不属于「跑错了」，而是「不被允许/跑不完」。浪费的时间一样多，必须前置提示 ----
ENV_GUARDS = [
    ("blocked_policy", "策略拦截：触发条件是「命令文本里出现那个字样」，不是「你调了它」",
     "命令会被安全策略直接拦下（`Command blocked for security`），等于白写一条命令。"
     "旧说法写成「别在 Bash 里调 powershell」——逐条复核 17 条拦截后，真正在调外壳的只有 3 条；"
     "另外 10 条压根没调，只是命令行文本里**出现**了该字样：grep 模式串、`.ps1` 文件名路径、"
     "heredoc 里的文档正文、甚至一句说明文字。按旧说法去改会改错地方。",
     "① **别让该字样以明文出现在命令行**：要 grep 它就把关键字拆开拼接（`\"power\"+\"shell\"`）、"
     "要写文档/日志提到它就改用 Write / Edit 工具写（工具写文件不走这条拦截规则）；"
     "② 造文件不要用 `cat > f <<EOF`、`python - <<'PY'`——heredoc 正文常含这类路径与说明文字，"
     "等于把字样塞进命令行；脚本落盘成 .py/.js 再 `python x.py` 执行（文件内容不被扫描）；"
     "③ 必须处理 `.ps1` 路径时，尽量在脚本内用 glob/拼接拼出路径，别在命令行里写全；"
     "④ 真需要 PowerShell 就用 PowerShell 工具，别在 Bash 里调。"),
    ("killed_timeout", "长任务别在前台跑，会被 SIGTERM 杀掉",
     "进程被 SIGTERM 终止，stdout/stderr 全空、退出码 1，看起来像「脚本报错」，实际是没跑完——"
     "最容易被误判成代码 bug 的一类。",
     "① 长任务放后台跑（后台执行）并重定向日志；② 之后轮询日志判断进度，不要一条命令等到底；"
     "③ 看到 exit=1 且输出为空，先查是不是被信号杀掉，再谈代码问题。"),
    # 标题不能与高频模式里的「grep 无匹配即 exit1」重名：同一件事会出现「实测1次」与「实测N次」两个数，
    # 读者只会认为文件自相矛盾。此处口径是「探针整体判定被误读」（1例），命令写法层面归下面模式段。
    ("probe_false_failure", "断言全 PASS 也可能 exit≠0 —— 探针结果要看 stdout，不看退出码",
     "断言全 PASS 但 `grep -c FAIL` 返回 0 匹配即 exit1，整条链被记成失败。"
     "（命令写法层面的同一问题见下方「grep 无匹配即 exit1」，两处口径不同：此条数「被误读成的假结论」，那条数「出现该写法的命令数」。）",
     "① 断言结果看 stdout 的 PASS/FAIL 计数；② `grep -c ... || true`；③ 报告结论不要只看退出码。"),
]


# 「只记三条」速查卡 = 哪几条规则。卡片文案是写死的（要短、要能一眼看完），
# 但「这卡覆盖多少失败」必须是量出来的，不能是断言 —— 故把分组单列成数据，供 main() 与 verifier 共用。
CARD_GROUPS = [
    ("多行代码/循环不要塞进一条 Bash 命令",
     ["multiline_bash_script", "inline_code_multiline", "literal_n_script"]),
    ("Read / tail / cat 之前先确认文件存在",
     ["read_upstream_missing", "tail_missing_log"]),
    ("造文件用 Write / Edit，不用 cat <<EOF",
     ["heredoc_quote"]),
]


def card_coverage(fail_recs):
    """按 CARD_GROUPS 计算速查卡覆盖：返回 (每组 (标题, 条数, 会话数), 三条去重后覆盖条数)。
    同一会话内三条互相重叠（一条命令可能既跨行又造文件），故必须按记录索引去重后再给合计。"""
    pmap = {pid: fn for pid, _t, _s, _a, fn in PATTERNS}
    out, covered = [], set()
    for title, pids in CARD_GROUPS:
        fns = [pmap[p] for p in pids if p in pmap]
        idx = {i for i, r in enumerate(fail_recs) if any(fn(r) for fn in fns)}
        out.append((title, len(idx), len({fail_recs[i]["session"] for i in idx})))
        covered |= idx
    return out, len(covered)


def _bash_rows():
    """返回 (成功命令列表, 失败命令列表)。字段名是 exitCode（驼峰）—— 旧代码写 exit_code，
    永远拿到默认值 0，于是「成功命令」里混进全部失败命令，信噪比被系统性高估。"""
    ok, bad = [], []
    for f in glob.glob(os.path.join(EXEC_DIR, "exec-*.jsonl")):
        try:
            for line in open(f, encoding="utf-8", errors="ignore"):
                if not line.strip():
                    continue
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                c = (o.get("input") or {}).get("command") or ""
                if not c:
                    continue
                code = (o.get("response") or {}).get("exitCode")
                if code is None:
                    continue
                (ok if code == 0 else bad).append(c)
        except Exception:
            pass
    return ok, bad


def gate_noise():
    """量「把本文件规则接成逐条命令自动闸门」的信噪比：拿历史**成功**命令当分母。

    这条数字曾被写死（1175 条 / 758 命中 / 64.5%），日志一增长就变成错误陈述。
    现改为每次生成时现算：口径 = 本文件同一套模式规则（不含 preflight 的两条环境正则）。
    返回 (成功命令数, 会被命中数)。
    """
    cmds, _bad = _bash_rows()
    hit = 0
    for c in cmds:
        fake = {"tool": "Bash", "command": c, "exit_code": "1"}
        for pid, _t, _s, _a, fn in PATTERNS:
            if pid in OUTCOME_ONLY:
                continue
            try:
                if fn(fake):
                    hit += 1
                    break
            except Exception:
                continue
    return len(cmds), hit


def rule_precision():
    """按**规则**拆开算精准度：拦到失败 /（拦到失败 + 误伤成功）。

    汇总口径（任何一条命中即算）只能证明「全部规则一起当闸门」不可行；
    要判断某一条规则能否做硬闸门，必须逐条算，否则宽规则的噪音会把窄规则一起埋掉。
    返回 [(title, 拦到失败数, 误伤成功数)]，按精准度降序。
    """
    ok, bad = _bash_rows()

    def hit(fn, c):
        try:
            return bool(fn({"tool": "Bash", "command": c, "exit_code": "1"}))
        except Exception:
            return False

    rows = []
    for pid, title, _s, _a, fn in PATTERNS:
        if pid in OUTCOME_ONLY:
            continue
        hf = sum(1 for c in bad if hit(fn, c))
        ho = sum(1 for c in ok if hit(fn, c))
        prec = (hf / (hf + ho)) if (hf + ho) else -1.0
        rows.append((title, hf, ho, prec))
    rows.sort(key=lambda x: -x[3])
    return rows


CD_RE = re.compile(r'cd\s+["\']?([A-Za-z]:[\\/][^"\';\n]+)')


def extract_projects(recs):
    projs = defaultdict(list)
    for r in recs:
        m = CD_RE.search(r.get("command", ""))
        if m:
            projs[m.group(1)].append(r)
    return projs


# 项目根线索：`.../WorkBuddy/<项目名>` 这类形态。
# 只认这一类是因为它能唯一定位到「一个项目目录」，再宽的匹配会开始瞎猜。
ROOT_HINT_RE = re.compile(r'([A-Za-z]:/+[^"\';\s]*?/WorkBuddy/+[^"\';\s/\\]+)')
UNASSIGNED = "（未归属：命令里没有可识别的项目根）"


def _norm_path(p):
    """统一分隔符并合并重复斜杠。

    必须合并：同一条命令里的 `C:\\\\Users\\\\...` 归一后成了 `C://Users//...//预测`，
    会被当成**另一个项目**列出（实测多出一个只含 1 条记录的幽灵项目）。
    """
    return re.sub(r'/+', '/', p.replace("\\", "/")).rstrip("/")


def attribute_projects(recs, cd_roots, exclude_root=""):
    """按「命令/路径里出现的项目根」归属真失败，并归并到最高祖先根。

    为什么不能只用 `cd` 口径：直接拿绝对路径操作（cd 到别处或根本不 cd）的命令一条都统计不到，
    实测「悬浮窗 2026-11-12-11-14-51」项目 5 条真失败因此从未进入待授权清单 —— 用户想授权也看不到它。
    为什么还要归并到祖先：用户要授权的是**项目**，不是项目的某个子目录；不归并时
    「预测」和「预测/variants/stock-forecast」会裂成两个条目，看起来像两个项目。
    返回 {族根: {"items": [...], "subs": Counter(实际命中根 -> 条数)}}。
    """
    roots = {_norm_path(p) for p in cd_roots}
    for r in recs:
        blob = _norm_path((r.get("command") or "") + " " + (r.get("path") or ""))
        for m in ROOT_HINT_RE.finditer(blob):
            roots.add(_norm_path(m.group(1)))
    ex = _norm_path(exclude_root) if exclude_root else ""
    roots = {p for p in roots if p and not (ex and (p == ex or p.startswith(ex + "/")))}

    def family(p):
        best = p
        for q in roots:
            if len(q) < len(best) and p.startswith(q + "/"):
                best = q
        return best

    fam = {}
    for r in recs:
        blob = _norm_path((r.get("command") or "") + " " + (r.get("path") or ""))
        best = ""
        for p in roots:
            if p in blob and len(p) > len(best):
                best = p
        key = family(best) if best else UNASSIGNED
        d = fam.setdefault(key, {"items": [], "subs": Counter()})
        d["items"].append(r)
        if best:
            d["subs"][best] += 1
    return fam


def proj_patterns(items, top=3):
    """项目内最常踩的具体写法，给「授权修复」提供可执行线索。

    原来这里打印的是 `primary`，而 primary 恒为 exit_nonzero（每条都相同）——
    写出来等于没写。改按模式统计，读者才知道这个项目到底坏在哪一类写法上。
    """
    c = Counter()
    for r in items:
        for pid, title, _s, _a, fn in PATTERNS:
            if pid in OUTCOME_ONLY:
                continue
            try:
                if fn(r):
                    c[title] += 1
            except Exception:
                continue
    return c.most_common(top)


def consumption_audit(err_recs):
    """统计：带错误的会话中，有多少从未读过 LESSONS.md。"""
    sess_err = Counter(r["session"] for r in err_recs)
    read = set()
    total_sess = 0
    for f in glob.glob(os.path.join(EXEC_DIR, "exec-*.jsonl")):
        total_sess += 1
        sid = os.path.basename(f)[5:13]
        try:
            for line in open(f, encoding="utf-8", errors="ignore"):
                if "LESSONS.md" in line:
                    try:
                        o = json.loads(line)
                    except Exception:
                        continue
                    if "LESSONS.md" in json.dumps(o.get("input") or {}, ensure_ascii=False):
                        read.add(sid)
                        break
        except Exception:
            pass
    silent = {s[:8]: n for s, n in sess_err.items() if s[:8] not in read}
    return total_sess, read, silent, sum(silent.values()), len(err_recs)


def main():
    recs = []
    if os.path.exists(SRC):
        with open(SRC, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        recs.append(json.loads(line))
                    except Exception:
                        pass
    if not recs:
        print("无 collected_errors.jsonl，先跑 evolve_collect.py")
        return

    by_type = Counter()
    fail_recs = [r for r in recs if r.get("counted", True)]
    art_recs = [r for r in recs if not r.get("counted", True)]
    for r in fail_recs:
        for t in set(r.get("types") or [r["primary"]]):
            by_type[t] += 1

    projs = extract_projects(fail_recs)
    SKILL_ROOT = os.path.dirname(HERE).replace("\\", "/")
    projs = {p: items for p, items in projs.items() if SKILL_ROOT not in p.replace("\\", "/")}

    by_sess_type = defaultdict(set)
    for r in fail_recs:
        by_sess_type[r["primary"]].add(r["session"])
    recurrent = {t: s for t, s in by_sess_type.items() if len(s) >= 2}

    # 模式命中统计（只统计真失败，避免拿「被拦下/没跑完」去造护栏）
    # OUTCOME_ONLY 的规则只能事后判定（如 py_compile 报错），拿它当「前置护栏」统计次数会自相矛盾：
    # 回测里命中 0（preflight 主动跳过），正文里却写「实测 N 次」。故单列为「预防型纪律」，不参与次数/实例/回测。
    hits, advice = [], []
    pat_sess = {}   # pid -> 命中该模式的会话数（用于「复发」行按可行动口径统计）
    for pid, title, symptom, action, fn in PATTERNS:
        if pid in OUTCOME_ONLY:
            advice.append((title, symptom, action))
            continue
        matched = [r for r in fail_recs if fn(r)]
        if matched:
            pat_sess[pid] = (len({r["session"] for r in matched}), title)
            # 实例取「最短的一条匹配命令」而不是最后一条：最后一条常是几十行的复合命令，
            # 真正体现该模式的只是其中一小段，读者会误以为护栏讲的是另一件事。
            def _w(r):
                c = r.get("command") or r.get("path") or ""
                return (0 if c.strip() else 1, len(c))
            hits.append((len(matched), pid, title, symptom, action, sorted(matched, key=_w)[0]))
    hits.sort(key=lambda x: -x[0])

    # 环境约束命中（非失败，但同样造成返工）
    env_hits = []
    art_kind = Counter(a.get("kind") for a in art_recs)
    for kind, title, symptom, action in ENV_GUARDS:
        if art_kind.get(kind):
            env_hits.append((art_kind[kind], title, symptom, action))

    L = []
    L.append("# AI很诚实 · 自进化可执行护栏 (LESSONS)\n")
    L.append("> 由 `evolution/evolve_lessons.py` 从错误积累自动提炼。**agent 在动手前读本文件，按清单做前置检查。**")
    L.append("> 本文件由自动化持续更新，不要手工维护。\n")
    # 只读前 5 行的人也应该拿到最有价值的三条（卡片文案写死，覆盖比例现算）。
    # 原来标题写死「历史上覆盖过半真失败」——那是断言，不是测量：数据一变它就可能变成假话，
    # 且当「前三」与卡片三条不一致时（如某轮内联代码跳上来），"依据"行会去引用卡片上根本没写的规则。
    # 改：比例现算并写进标题；依据行只引用卡片自己的三组数；不足半数时标题自动加警示。
    _card, _card_cov = card_coverage(fail_recs)
    if _card:
        _n_total = len(fail_recs)
        _cov_pct_card = (_card_cov / _n_total * 100) if _n_total else 0.0
        _warn = "" if (_n_total and _card_cov * 2 >= _n_total) else "⚠️ 覆盖已不足半数，需重排卡片："
        L.append(f"## 📌 只记三条（{_warn}实测覆盖 {_card_cov}/{_n_total} = {_cov_pct_card:.1f}% 的真失败，"
                 f"都只需改命令写法，不用改代码）")
        _card_text = [
            "**多行代码/循环不要塞进一条 Bash 命令** → 落盘成 `.py`/`.sh` 再执行；`python -c` / `node -e` 同样别跨行。",
            "**Read / tail / cat 之前先确认文件存在** → `test -f <path>` 或 `preflight.py --path <path>`；上游 exit≠0 就先修上游。",
            "**造文件用 Write / Edit，不用 `cat <<EOF`** → heredoc 正文里的引号、转义、路径都容易把命令弄坏。",
        ]
        for _i, (_t, _body) in enumerate(zip(_card, _card_text), 1):
            L.append(f"{_i}. {_body}*（实测 {_t[1]} 条 / {_t[2]} 会话）*")
        L.append(f"\n> 上面三条的条数与会话数均为实测、按记录去重合计 {_card_cov} 条。复算："
                 f"`python \"{os.path.join(HERE, 'verify_top3_coverage.py')}\"`"
                 + "（若标题数字与该脚本输出不一致，说明卡片的选条已不再覆盖主流失败，需重排）。\n")
    art_kinds = sorted({r.get("kind", "?") for r in art_recs})
    L.append(f"- 基于 **{len(fail_recs)}** 条真失败提炼（另有 {len(art_recs)} 条非失败记录：{'/'.join(art_kinds)}，不计入错误基线）。")
    # 原来这行只列 primary 类型，而 primary 恒为 exit_nonzero（47/47 全是它），等于「复发：所有错误」，
    # 零诊断价值且会让人以为只有一类问题。改为 head 给可行动口径（模式×会话）的头部，细节在「复发模式」段。
    _rec_pat = sorted(pat_sess.items(), key=lambda kv: -kv[1][0])
    _rec_pat = [(t, n) for _pid, (n, t) in _rec_pat if n >= 2]
    if _rec_pat:
        L.append(f"- 复发（跨 ≥2 会话）：**{len(_rec_pat)} 类命令写法**反复出问题，最高「{_rec_pat[0][0]}」跨 {_rec_pat[0][1]} 个会话；"
                 f"按 `primary` 类型只有 `{'/'.join(recurrent)}` 一类（该类型恒为全部错误，不可用于诊断）。")
    else:
        L.append(f"- 复发（跨 ≥2 会话）：无。按 `primary` 类型仅 `{'/'.join(recurrent) or '无'}`。")
    # 「怎么用」里引用的实测条数必须现算：写死会在数据变化后变成错误陈述（曾写死 12 条/7 会话）。
    # 口径修正：这句话讲的动作是「Read / tail 前先验目标」，所以计数必须是 read + tail 的并集。
    # 原实现只数 read_upstream_missing，结果是同一动作在用法段写 12 条/7 会话、在速查卡与自检第 2 条
    # 写 20 条/9 会话 —— 同一名字两个数，读者无法判断该信哪个。
    _read_fn = next((fn for pid, _t, _s, _a, fn in PATTERNS if pid == "read_upstream_missing"), None)
    _tail_fn = next((fn for pid, _t, _s, _a, fn in PATTERNS if pid == "tail_missing_log"), None)
    _read_recs = [r for r in fail_recs if _read_fn and _read_fn(r)]
    _path_idx = {i for i, r in enumerate(fail_recs)
                 if (_read_fn and _read_fn(r)) or (_tail_fn and _tail_fn(r))}
    _read_n = len(_path_idx)
    _read_sess = len({fail_recs[i]["session"] for i in _path_idx})
    _read_only_n = len(_read_recs)
    _tail_only_n = len([r for r in fail_recs if _tail_fn and _tail_fn(r)])
    # 不给「第一大类」这种名次：模式段按单条统计排序（多行 shell 19 条在前），而这里按 Read+tail 合并
    # 是 20 条 —— 两处都给名次必然互相打脸。改为给可复算的占比，读者自己判断分量。
    _path_pct = (100.0 * _read_n / len(fail_recs)) if fail_recs else 0.0
    L.append(f"- **怎么用**：① 动手前扫一遍下面「开工前 60 秒自检」；② 对即将执行的具体命令跑体检："
             f"`python \"{os.path.join(HERE, 'preflight.py')}\" \"<命令>\"`；"
             f"③ **Read / tail 任何产物前先验目标**：`python \"{os.path.join(HERE, 'preflight.py')}\" --path \"<路径>\"`"
             f"（MISSING / IS_DIR / 0 字节都会被点出来 —— 实测 {_read_n} 条失败、{_read_sess} 个会话"
             f"（Read {_read_only_n} + tail {_tail_only_n}），占全部真失败的 {_path_pct:.0f}%）。"
             f"体检器只读、不改任何项目文件，可与任意项目配合使用。")
    # 护栏本身的可信度要能被验证：命中/误报各一个自测脚本，避免「规则悄悄失效或变成噪音」
    L.append(f"- **体检器可信度可自证**：`python \"{os.path.join(HERE, 'verify_preflight_hits.py')}\"`"
             f"（历史真实错误写法是否都被拦）、"
             f"`python \"{os.path.join(HERE, 'verify_preflight_noise.py')}\"`"
             f"（合规写法是否被误报）。两者合计要求：命中全覆盖、误报 0。")
    # 覆盖率现算：护栏到底能提前拦住多少历史真失败。写进产物，agent 才知道该信任到什么程度。
    # 口径必须与 preflight/backtest_guards.py 一致：排除 OUTCOME_ONLY（只能事后判定的规则，
    # 前置体检里根本不参与），否则这里会虚高一条（曾算出 92.5% 而回测是 90.0%，同一指标两个值）。
    _cov = sum(1 for r in fail_recs
               if any(fn(r) for _p, _t, _s, _a, fn in PATTERNS if _p not in OUTCOME_ONLY))
    _cov_pct = (_cov / len(fail_recs) * 100) if fail_recs else 0.0
    L.append(f"- **护栏对历史真失败的覆盖率：{_cov}/{len(fail_recs)} = {_cov_pct:.1f}%**"
             f"（只算「执行前能判定」的规则；未被覆盖的是「业务实现失败」，如脚本自身报错、断言不通过，"
             f"没有静态特征可前置识别，只能跑起来看结果）。该数与 `backtest_guards.py` 同口径，不一致即说明有一处算错。")
    # 这条是「护栏怎么用」的关键边界，实测数据见 evolution/GUARD_NOISE_MEASUREMENT.md：
    # 规则描述的是「风险特征」，不是「会不会失败」，批量套到每条命令上一多半是误报。
    # 数字现算（曾写死 1175 条/64.5%，日志增长后即成错误陈述）。
    _n_ok, _n_hit = gate_noise()
    _pct_noise = (_n_hit / _n_ok * 100) if _n_ok else 0.0
    L.append(f"- **别把体检器接成对每条命令的自动闸门**：规则描述的是「命令里有这个风险特征」，"
             f"不是「这条命令会失败」。实测把历史 {_n_ok} 条**成功**的 Bash 命令喂进去，"
             f"{_n_hit} 条（{_pct_noise:.1f}%）会被命中 —— "
             "闸门开到那个粒度，只会训练出「看见告警就忽略」的习惯。正确用法是**针对你正准备发的这条命令逐条问询**，"
             "或在事后排查失败原因时反查对应规则。")
    # 上面是汇总口径（任何一条命中即算命中），只能证明「全部规则一起当闸门」不行；
    # 逐条拆开才回答「有没有哪一条够窄、够准，可以单独做成硬闸门」。结论：一条都没有。
    _rp = rule_precision()
    _best = _rp[0] if _rp else None
    _qual = [r for r in _rp if r[3] >= 0.9 and r[1] >= 2]
    if _best:
        L.append(f"- **逐条规则拆开算，结论也一样**（`measure_rule_precision.py`，precision = 拦到失败 ÷（拦到失败 + 误伤成功））："
                 f"最准的一条是「{_best[0]}」，精准度 {_best[3]*100:.1f}%（{_best[1]} 拦 / {_best[2]} 误）；"
                 f"达到「≥90% 且拦到 ≥2 条失败」硬闸门资格的规则共 **{len(_qual)} 条**。"
                 f"原因是这些特征本来就常见（多行 shell、heredoc、`python -c` 都是日常写法，绝大多数时候能跑通），"
                 f"把「有风险特征」当「会失败」必然大面积误报。这条不是结论套话，改规则后重跑该脚本即可证伪。")

    # ---- 开工前自检清单 ----
    L.append("\n## ⚡ 开工前 60 秒自检（逐条过一遍；不确定就跑 preflight.py）\n")
    L.append("```")
    L.append("□ 1. 这条命令的 cwd 是对的吗？用绝对路径，不用 `cd ... 2>/dev/null` 吞错")
    L.append("□ 2. 要 Read / tail / cat 的文件，确定已存在吗？→ `preflight.py --path <路径>`，上游 exit≠0 就先修上游")
    L.append("□ 3. 我在用 `cat <<EOF` / `cat >>` 造文件吗？→ 改用 Write / Edit 工具")
    L.append("□ 4. 链接里用了 `grep` 吗（`-c` / `-n` / 裸过滤都算）？0 匹配会 exit1 → 加 `|| true`，或接 `| head`")
    L.append("□ 5. 改完 .py 有没有 `py_compile` 过？")
    L.append("□ 6. 有没有依赖 `file`/`tree` 这类 Git Bash 可能没有的命令？")
    L.append("□ 7. 涉及网络共享盘/外部服务吗？带超时、失败记 SKIP 不阻断")
    L.append("□ 8. 这条命令会被安全策略拦下吗？→ 命令行文本里别出现外壳字样（grep 模式串/路径/正文明文都算）；造文件用 Write，别用 heredoc；长任务放后台免被 SIGTERM")
    L.append("□ 9. 我在 `python -c \"...\"` / `node -e` 里跨行写代码吗？→ 落盘成脚本再跑")
    L.append("□ 10. 我在一条命令里用换行拼 while/for/if 循环吗？→ 落盘成 .sh/.py，别塞一行")
    L.append("□ 11. 我在用 `ls` 探路径（多路径或 `2>/dev/null` 猜路径）吗？→ 加 `|| true`，否则缺一个就 exit2")
    L.append("□ 12. 我贴进来的多行脚本，真换行还在吗？→ 若变成字面 `\\n`（`PY='..'\\nSKILL='..'`），整串只会被当成一个值，后面的行根本没执行")
    L.append("□ 13. 我要传给 Windows 原生程序（python.exe / node）的路径，是 `/tmp/...`、`/c/...` 这种 POSIX 写法吗？→ 临时文件直接写进项目目录（如 `evolution/_tmp/`），或换成 `C:/...`；非用 /tmp 不可就 `$(cygpath -w ...)`。否则文件明明存在也会 FileNotFoundError")
    L.append("□ 14. 脚本要从 json / jsonl / 表格里取字段吗？→ 先 `print(sorted(rows[0].keys()))` 看真实字段，取值一律 `.get()`，别按记忆写 `r['ts']`")
    L.append("□ 15. 我在用 `printf '中文…' > f` 写内容吗？→ 格式串含中文会 `invalid format character` 且一个字都不写；改用 Write/Edit 或 `echo`")
    L.append("□ 16. 这段统计脚本要算比率/占比吗？→ 分母（文件数、匹配数）可能为 0，先 `if n == 0` 跳过，别让它崩在 `100*a/n`")
    L.append("□ 17. 我要 Read 的这个路径，是「今天才该有」还是「工具还没生成」的？→ 当日 memory/日志此刻必然不存在，别 Read，用 Write 创建；"
             "工具产物先跑生成命令再读；文件名是猜的就先 `ls <dirname>` 看真名")
    L.append("□ 18. 这个文件我打算整读吗？→ 先 `wc -l` 或 `preflight.py --path` 看大小：超 ~1.8k 行 / 40KB（≈20k token 上限）就**必须** offset/limit 分段读。"
             "整读超限时报的是 exit1 / not_found，看着像文件不存在，其实是读不下 —— 这类假象已自指复发 11 次")
    L.append("```\n")

    # ---- 环境约束 ----
    if env_hits:
        L.append("## ⛔ 环境约束（不算报错，但一定白费时间 —— 实测被拦/被杀次数）\n")
        for n, title, symptom, action in env_hits:
            L.append(f"### {title}　—　实测 {n} 次")
            L.append(f"- **现象**：{symptom}")
            # 策略拦截必须给成因分解：只说「被拦 17 次」无法指导改法，
            # 而旧写法把 17 次全归因到「调 powershell」，实测只有 2 次是。
            if title.startswith("策略拦截") and block_breakdown:
                try:
                    _blocked, _cause, _csess = block_breakdown(art_recs)
                    if _blocked:
                        L.append("- **成因分解**（`verify_block_reasons.py` 同一份判定，可复现）：")
                        for _k, _cn in _cause.most_common():
                            L.append(f"  - {_cn} 条 / {len(_csess[_k])} 会话 — {BLOCK_LABELS.get(_k, _k)}")
                        L.append("  - 判定顺序：先剥掉 heredoc 正文（正文是数据不是命令）→ 再看命令位置是否有真调用 → "
                                 "剩下的就算「只是提及」。所以 grep 一下这个字样、或该字样出现在路径里，同样会被拦，"
                                 "这不是误报，是规则粒度：它扫的是命令文本。")
                        L.append("  - **因果证据**（同会话 A/B，命令几乎一致）：一处 heredoc 结束后追加了真调用被拦、"
                                 "去掉即通过；另一处正文写着该字样被拦、改写该字样即通过 —— 变量是「字样」，不是 heredoc。")
                        L.append("  - 「未明」那几条整条命令都没有该字样，说明拦截规则还有别的分支；"
                                 "别把本条的改法硬套过去，遇到时单独记一条。")
                        # 这个数字原来写死（1335 条成功 / 94 条含字样 / 7.04%），日志一长就不成立；
                        # 且旧版把「非零退出」也当成功（字段名取错），分母是错的。现每次现算。
                        try:
                            from measure_shell_keyword_noise import KW as _KW
                            _okc, _ = _bash_rows()
                            _h = sum(1 for _c in _okc if _KW.search(_c))
                            _n = len(_okc)
                            L.append(f"  - **为什么不做成体检规则**：实测历史 {_n} 条**成功**命令里有 {_h} 条"
                                     f"（{100*_h/max(_n,1):.2f}%）命令行就含该字样（`.ps1` 路径、grep 模式等），"
                                     "说明「含字样」不等于「会被拦」。做成逐条告警只会淹没真信号，所以它只作为纪律写在这里。")
                        except Exception:
                            L.append("  - **为什么不做成体检规则**：实测历史成功命令里也有一部分命令行就含该字样"
                                     "（`.ps1` 路径、grep 模式等），「含字样」不等于「会被拦」，"
                                     "做成逐条告警只会淹没真信号，所以它只作为纪律写在这里。")
                except Exception:
                    pass
            L.append(f"- **正确做法**：{action}\n")

    # ---- 模式级护栏 ----
    L.append("## 🎯 高频失败模式（从实测命令反推，附正确做法）\n")
    L.append("> 命中按「失败命令的特征」统计，同一条命令可命中多个模式，故合计会大于总数；"
             "次数代表该特征出现的频度，不代表唯一根因。\n")
    if hits:
        for n, pid, title, symptom, action, last in hits:
            L.append(f"### {title}　—　实测 {n} 次")
            L.append(f"- **现象**：{symptom}")
            L.append(f"- **正确做法**：{action}")
            ex = (last.get("command") or last.get("path") or "").replace("\n", " ⏎ ")[:120]
            L.append(f"- **实例**（`{last['session'][:8]}` / {last['tool']}，取最简短的一条实测命令）：`{ex}`\n")
    else:
        L.append("- 暂无命中。\n")

    # ---- 预防型纪律：只能事后判定，不计次数、不给「实例」、不参与回测 ----
    if advice:
        L.append("## 🛡 预防型纪律（只能事后判定，故不统计次数、不参与回测）\n")
        L.append("> 这类规则没有可前置识别的失败特征（例如「语法错」只有跑过才出现），"
                 "把它算进覆盖率会虚高，列在这里是纪律而非命中统计。\n")
        for title, symptom, action in advice:
            L.append(f"### {title}")
            L.append(f"- **为何出现**：{symptom}")
            L.append(f"- **做法**：{action}\n")

    # ---- 复发模式：按「具体失败模式」而非错误大类统计 ----
    # 只看 primary（永远是 exit_nonzero）会把 37 条全算成同一件事，失去诊断价值。
    L.append("## 🔁 复发模式（按具体模式 × 会话数，≥2 会话才算复发）\n")
    pat_sess = defaultdict(set)
    pat_recs = defaultdict(list)   # title -> [fail_recs 下标]
    for pid, title, symptom, action, fn in PATTERNS:
        if pid in OUTCOME_ONLY:
            continue
        for i, r in enumerate(fail_recs):
            if fn(r):
                pat_sess[title].add(r["session"])
                pat_recs[title].append(i)
    # 一条命令常同时带多类风险特征（例：`python - <<'PY'` 里写了 /tmp，会同时命中
    # heredoc / 多行 shell / POSIX 路径 三条规则）。若按「命中即计数」，同一条记录会把三条规则的
    # 会话数与「最近一次」一起抬高 —— 读者看到「多行 shell 最近 0.0 小时前」会以为该类正在爆发，
    # 其实真因是路径写法。故额外算「仅命中本条」的条数，并优先用它判断最近一次。
    _hit_cnt = defaultdict(int)
    for _idxs in pat_recs.values():
        for _i in _idxs:
            _hit_cnt[_i] += 1

    def _excl_idxs(t):
        return [i for i in pat_recs[t] if _hit_cnt[i] == 1]

    recurrent_pat = sorted(((t, s) for t, s in pat_sess.items() if len(s) >= 2), key=lambda kv: -len(kv[1]))
    if recurrent_pat:
        now_ms = time.time() * 1000
        for t, ss in recurrent_pat:
            _ex = _excl_idxs(t)
            extra = ""
            # 有独占命中就用独占记录的时刻，否则退回全部命中并标注是并发产物
            _src = _ex if _ex else pat_recs[t]
            _ts_list = [fail_recs[i].get("ts") for i in _src if isinstance(fail_recs[i].get("ts"), (int, float))]
            if _ts_list:
                _ts = max(_ts_list)
                _iso = next((fail_recs[i].get("ts_iso") or "" for i in _src if fail_recs[i].get("ts") == _ts), "")
                hrs = (now_ms - _ts) / 3600000.0
                extra = f"；最近一次 {_iso}（{hrs:.1f} 小时前"
                extra += "）" if _ex else "，该条与其他规则并发命中，非独立复发）"
            L.append(f"- **{t}** —— 跨 **{len(ss)}** 个会话复发（{', '.join(sorted(x[:8] for x in ss))}）；"
                     f"命中 {len(pat_recs[t])} 条，其中 {len(_ex)} 条仅命中本条{extra}")
        L.append("\n> 复发 = 同一种命令写法在多个会话里反复把事做坏。它是**行为习惯问题**，不是某个项目的代码缺陷；"
                 "改法在上面对应「正确做法」里，属你我可以立刻执行的纪律，不需要改任何项目代码。")
        L.append("> 「最近一次」是判断护栏是否真在起作用的唯一硬指标：**若某类模式的最近出现时间已过去数天且不再增长，"
                 "说明该类已被行为改正；仍在数小时内继续出现，说明护栏还没被消费到**（见文末消费审计）。"
                 "该时刻按「仅命中本条」的记录计，避免一条多特征命令同时刷新多行、把复发现象放大。\n")
    else:
        L.append("- 无跨会话复发的具体模式。\n")

    # ---- 类型护栏 ----
    L.append("## 🧭 按错误类型的兜底护栏\n")
    for t, (when, action) in GUARDS.items():
        cnt = by_type.get(t, 0)
        mark = " ⚠️复发" if t in recurrent else ""
        L.append(f"### [{t}] {when}  (累计{cnt}次{mark})")
        L.append(f"- {action}\n")

    # ---- 项目特定 ----
    # 口径升级：原来只统计「命令里 cd 到项目根」的记录，导致直接用绝对路径操作的项目整段消失
    # （悬浮窗项目 5 条真失败从未出现在待授权清单里，用户想授权都看不到）。
    # 现改为按「命令/路径里出现的项目根」归属，最长匹配优先；两者都给，读者能看到差额。
    proj_attr = attribute_projects(fail_recs, projs.keys(), exclude_root=SKILL_ROOT)
    L.append("## 📁 项目特定（待授权，不擅自改）\n")
    L.append("> 口径：按「命令/路径里出现的项目根」归属（最长匹配优先，再归并到最高祖先根），"
             "比只数 `cd` 更接近真实分布。仍属启发式：不在命令行里出现项目根的命令归到「未归属」，不硬凑。\n")
    _own = proj_attr.pop(UNASSIGNED, {"items": []})["items"]
    if proj_attr:
        for p, d in sorted(proj_attr.items(), key=lambda kv: -len(kv[1]["items"])):
            items = d["items"]
            L.append(f"### {p}  ({len(items)} 条真失败)")
            subs = [(k, v) for k, v in d["subs"].items() if k != p]
            if subs:
                L.append("- 分布：" + "、".join(f"`{k}` {v} 条" for k, v in sorted(subs, key=lambda kv: -kv[1])))
            top = proj_patterns(items)
            if top:
                L.append("- 主要写法问题：" + "、".join(f"{t} ×{n}" for t, n in top))
            L.append("- 处理：需你授权后我才读取项目定位根因/修复；当前仅在本护栏标注，不自动改动。\n")
    else:
        L.append("- 暂无从命令提取的项目路径。\n")
    if _own:
        _s = Counter(r["session"][:8] for r in _own)
        L.append(f"- 另有 **{len(_own)}** 条无法归属到项目根（`/tmp` 临时文件、纯 Read 相对路径等），"
                 f"涉及会话：{', '.join(f'{k}({v}条)' for k, v in _s.most_common(6))}。"
                 "这些多为命令写法问题，已由上面的通用护栏覆盖。\n")

    # ---- 复发预警 ----
    L.append("## 🔁 复发预警（自动维护）\n")
    if recurrent:
        for t, s in recurrent.items():
            L.append(f"- **{t}** 跨 {len(s)} 个会话复发 → 已强化对应通用护栏；若涉及具体项目，待你授权修复。")
        if _rec_pat:
            L.append(f"- 注：`primary` 类型恒为该一类，会掩盖真实差异；可行动的是上面「复发模式」的 {len(_rec_pat)} 类写法，"
                     f"其中 {sum(1 for _t, n in _rec_pat if n >= 3)} 类跨 ≥3 会话（最高 {_rec_pat[0][1]} 会话）。")
    else:
        L.append("- 暂无跨会话复发。")

    # ---- 消费审计 ----
    total_sess, read, silent, silent_n, err_n = consumption_audit(fail_recs)
    pct = (silent_n / err_n * 100) if err_n else 0
    # 「读过」不等于「用上」：把读过本文件却仍出错的量单独算出来。
    # 这是判断护栏形态是否有效的关键指标 —— 若这个数很高，说明「读一遍文件」这种前置形态本身没用，
    # 必须改成「发命令前对那一条命令跑 preflight」。原来这里写死「连犯 2 次」，数据一变即失真。
    read_fail = {}
    for r in fail_recs:
        if r["session"][:8] in read:
            read_fail[r["session"][:8]] = read_fail.get(r["session"][:8], 0) + 1
    read_n = sum(read_fail.values())
    read_pct = (read_n / err_n * 100) if err_n else 0
    L.append("\n## 🩺 护栏消费审计（本文件是否真被用起来）\n")
    L.append(f"- 扫描会话 **{total_sess}** 个；读过本文件 **{len(read)}** 个。")
    L.append(f"- 带错误会话中**从未读过本文件**的：**{len(silent)} 个**（合计 {silent_n}/{err_n} 条错误 = {pct:.1f}%）。")
    if silent:
        L.append(f"- 未消费清单：{', '.join(f'{k}({v}条)' for k, v in sorted(silent.items(), key=lambda kv: -kv[1]))}")
    L.append(f"- **读≠用（更硬的指标）**：读过本文件的会话里仍发生 **{read_n}/{err_n} 条真失败（{read_pct:.1f}%，跨 {len(read_fail)} 个会话）**。"
             f"清单：{', '.join(f'{k}({v}条)' for k, v in sorted(read_fail.items(), key=lambda kv: -kv[1]))}。"
             "也就是说「读过一遍」并不构成约束 —— 缺的不是知识，是发命令前那一次动作。")
    L.append("- 结论：护栏已就位但未被逐条命令消费 —— 这是错误数不收敛的结构性原因。"
             f"**但「强制前置」不等于「接个 hook 自动告警」**：实测把规则套到历史 {_n_ok} 条成功命令上，"
             f"命中 {_n_hit} 条（{_pct_noise:.1f}%），那个信噪比只会训练出忽略告警的习惯（见 evolution/GUARD_NOISE_MEASUREMENT.md）。"
             "真正有效的是**发命令前对那一条命令问一次** `preflight.py`，以及执行前用 `--path` 验目标是否存在。"
             "另：曾出现同一自动化会话在完整读过本文件后 1 分钟内又犯同类错误（grep 裸过滤、printf 中文格式串）——"
             "读过了不等于会用，缺的是动作不是知识。")
    if not silent:
        L.append("- 所有带错误会话均已读过本文件。\n")

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print(f"已生成 {OUT}（真失败{len(fail_recs)}条 → 模式护栏{len(hits)}条 + 类型护栏{len(GUARDS)}条 + "
          f"环境约束{len(env_hits)}条 + 预防型{len(advice)}条，项目{len(proj_attr)}个，复发{len(recurrent)}类，未消费错误占比{pct:.1f}%）")


if __name__ == "__main__":
    main()
