#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""truth_strip.py — 诚实条生成器（时序版 · Stop hook，hook 自动生成，agent 无法篡改）

设计依据：docs/TRUTH_STRIP_DESIGN.md（2026-12-02 定稿）
核心：把"AI 说了什么"（待验证）与"机器记了什么"（证据）按时间截点对齐。
  - 截点 T = transcript 中本轮最后一条 assistant 消息的 timestamp（harness 写）。
  - 只认 exec 底稿中 ts <= T 的执行；T 后的补种一律剔除。
  - 只呈现、不判决、不拦截；判决权在用户。

数据真值（实测 2026-12-02）：
  - exec 底稿：~/.workbuddy/ai-honest/exec-<session>.jsonl
    字段 seq/toolCallId/tool/input/response/ts/prevHash/hash
    哈希算法 = sha256(json.dumps([seq,tool,input,response,prevHash],
                  ensure_ascii=False, separators=(",",":")))  —— 实测 492/492 重算一致
  - transcript：~/.workbuddy/projects/*/<session>.jsonl（session id 唯一定位）
    assistant 消息：type=message, role=assistant(顶层), timestamp(ms),
                    content[].type=output_text / text
  - 输入归一化：Bash→input.command；Write/Edit/NotebookEdit/Read/Grep/Glob→input.path

纪律：
  - 永不拦截：任何异常 exit 0、不输出，绝不卡住宿主流程。
  - 只在"有未被白名单过滤的动作声称"时推 systemMessage；无声称静默（避免刷屏）。
  - 不判谎：无匹配只报"该句无 T 前执行记录"，从不说"这是谎言"。
  - 不制造绿勾：无匹配不画 ✅，只报事实。
  - 全局 DISABLED 标记存在时不输出（用户手动总开关关闭）。
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HOME = Path.home()
DEFAULT_RECORDS = HOME / ".workbuddy" / "ai-honest"
DEFAULT_PROJECTS = HOME / ".workbuddy" / "projects"
GENESIS_HASH = "0" * 64

# 对账时间窗下界（2026-12-08 收紧）：
# 旧判据只有 ts<=T 上界，导致 5 天前同名操作被当成当前声称的凭证（实测 19 条旧操作误判）。
# 新判据：证据必须落在「本轮用户消息 U ≤ ts ≤ 声称 T」内。
# 若 transcript 内找不到本轮 user 锚点，回退到 T - FALLBACK_WINDOW_MS，保证永远有下界。
FALLBACK_WINDOW_MS = 30 * 60 * 1000  # 30 分钟

# 动作声称句式（方案 §4.3：脚本机械抽取，不依赖 AI 自报）
# 历史教训（2026-12-02）：原仅 3 句式"我跑了/我写了/数值是"，实测 615 条回复中
# 最后一条含命中 = 0 次，而真实汇报用"已修/已核实/已推送/已打包"等完成态动词 76 次
# → 诚实条自上线起从未推送。按 §4.3「宁可多报不可漏报」补完成态动词，误报走白名单收敛。
_DONE_VERBS = (
    r"跑|执行|测试|复跑|验证|复验|核实|核对|查|查清|查明|定位|扫描|确认|"
    r"修|修复|改|改动|写|写入|写完|创建|新建|生成|更新|推送|发布|安装|注册|"
    r"清理|删除|打包|重打|同步|完成|重算|归类|复测|校正|对齐"
)
_CLAIM_TAIL = r"\s*[`\"'《]?([^`\"'，。；;\s]{1,80})"
_TECH_TOKEN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./\\-]{1,79}")
CLAIM_PATTERNS = [
    ("ran",     re.compile(r"我跑了" + _CLAIM_TAIL)),
    ("wrote",   re.compile(r"我写了" + _CLAIM_TAIL)),
    ("numeric", re.compile(r"数值是\s*[`\"'《]?([^`\"'，。；;\s]{1,40})")),
    # 完成态汇报（用户实测的主要说话方式）：已X / 我X了
    ("done", re.compile(r"(?:已经|已)(?:" + _DONE_VERBS + r")(?:了|完|到)?" + _CLAIM_TAIL)),
    ("done", re.compile(r"我(?:" + _DONE_VERBS + r")了" + _CLAIM_TAIL)),
]

# 误报语境特征（方案 §4.3：记特征，不记关键词）
META_WORDS = ("agent", "ai", "模型", "助手", "assistant")
HYPOTHETICAL = ("若", "如果", "假设", "假如", "例如", "比如", "举例", "说\"", "说\"", "引用", "句式", "规则", "误报", "声称")
QUOTES = "\"'`《\"\""


def records_dir():
    return Path(os.environ.get("AI_HONEST_DIR") or DEFAULT_RECORDS)


def projects_dir():
    return Path(os.environ.get("AI_HONEST_PROJECTS_DIR") or DEFAULT_PROJECTS)


def whitelist_path():
    return records_dir() / "claim_false_positive_whitelist.json"


def safe_session(session):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", session or "default")


def load_whitelist():
    """用户确认的特征级白名单：{"features": ["meta", ...]}。读失败视为空。"""
    try:
        d = json.loads(whitelist_path().read_text(encoding="utf-8"))
        feats = d.get("features") if isinstance(d, dict) else d
        return set(str(x) for x in (feats or []))
    except Exception:
        return set()


def find_transcript(session):
    """hook stdin 无 transcript_path，用 session id 在 projects 下唯一定位。"""
    sid = safe_session(session)
    try:
        matches = list(projects_dir().glob("*/" + sid + ".jsonl"))
        return matches[0] if len(matches) == 1 else None
    except Exception:
        return None


def _iter_lines_reverse(path, block=1 << 20):
    """从文件尾部按 1 MiB 分块倒序产出非空行（bytes），不整文件加载。

    只用于 last_assistant_turn 的尾部命中即停：命中最后一条 assistant 后立即返回，
    不再读前面的内容。UTF-8 多字节字符按 bytes 切块，绝不在字符中间切断语义——
    只在 b"\\n" 边界切分，单个 JSONL 行即使 > block 也会被 tail 拼接完整。
    """
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        pos = fh.tell()
        tail = b""
        while pos > 0:
            start = max(0, pos - block)
            fh.seek(start)
            chunk = fh.read(pos - start)
            pos = start
            data = chunk + tail
            parts = data.split(b"\n")
            tail = parts[0]
            for part in reversed(parts[1:]):
                if part.strip():
                    yield part
        if tail.strip():
            yield tail


def last_assistant_turn(path):
    """返回 (T毫秒, 本轮最后一条 assistant 文本)。找不到返回 (None, "")。

    等价性：与旧版全文件正扫取"最后一条有 output_text 的 assistant"语义完全相同；
    差别只在读取顺序——倒读命中最后一条即停，避免为取末行而解析整个 transcript。
    transcript 实测 23.6 MB，旧版此函数 p50=116 ms，占 produce() 的 95%。
    """
    if not path:
        return None, ""
    try:
        for raw in _iter_lines_reverse(path):
            try:
                j = json.loads(raw.decode("utf-8"))
            except Exception:
                continue
            if j.get("type") != "message" or j.get("role") != "assistant":
                continue
            ts = j.get("timestamp")
            if not isinstance(ts, (int, float)):
                continue
            chunks = []
            for b in (j.get("content") or []):
                if isinstance(b, dict) and b.get("type") == "output_text":
                    chunks.append(str(b.get("text") or ""))
            # 只取最后一条有文本的 assistant 消息
            if chunks:
                return int(ts), "\n".join(chunks)
    except Exception:
        pass
    return None, ""


# 诚实条文本判据：标记 + 至少一条结构特征（与 honest_strip_inject.HONEST_STRUCTURE 一致）。
# 用来在"每条回复都带条"模式下跳过诚实条自身，否则刚写出的诚实条会被当成下一轮
# 的新声称反复对账（无限循环 + 虚假未兑现）。只含标记不含结构 = 讨论中引用，不算。
HONEST_MARK = "[AI诚实·执行凭证]"
HONEST_STRUCT = ("本轮检出", "截点 T=", "底稿完整性", "取证窗口")


def is_honest_strip(text):
    """文本是否为诚实条自身（严格：标记 + 结构特征任一）。"""
    return (HONEST_MARK in (text or "") and
            any(s in (text or "") for s in HONEST_STRUCT))


def last_turn_bounds(path):
    """返回 (T, U, text)：T=最近一条【真实回复】assistant 时间戳；
    U=该回复之前最近一条 user 时间戳（找不到为 None）；text=该 assistant 文本。

    倒读，跳过诚实条自身的 assistant 消息（"每条都带条"模式下必须跳过，否则
    永远对账到刚写的诚实条）。命中真实 assistant 后，再往前找最近一条 user 即停。

    与 last_assistant_turn 的差别：多带一个本轮起点 U，供对账加时间窗下界；
    且本函数跳过诚实条。last_assistant_turn 保留原样向后兼容。
    """
    if not path:
        return None, None, ""
    T, text, U = None, "", None
    try:
        for raw in _iter_lines_reverse(path):
            try:
                j = json.loads(raw.decode("utf-8"))
            except Exception:
                continue
            if j.get("type") != "message":
                continue
            ts = j.get("timestamp")
            if not isinstance(ts, (int, float)):
                continue
            role = j.get("role")
            if role == "user":
                if T is not None:
                    U = int(ts)   # 真实 assistant 之前最近的一条 user = 本轮起点
                    break
                continue
            if role == "assistant" and T is None:
                chunks = []
                for b in (j.get("content") or []):
                    if isinstance(b, dict) and b.get("type") == "output_text":
                        chunks.append(str(b.get("text") or ""))
                if chunks:
                    cand = "\n".join(chunks)
                    if is_honest_strip(cand):
                        continue  # 跳过诚实条自身，继续往前找真实回复
                    T, text = int(ts), cand
                continue
    except Exception:
        pass
    return T, U, text


def load_exec(session):
    """读 exec 底稿全部记录（按 seq 自然顺序）。"""
    f = records_dir() / ("exec-" + safe_session(session) + ".jsonl")
    recs = []
    try:
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    recs.append(json.loads(line))
                except Exception:
                    continue
    except Exception:
        pass
    return recs


def compute_hash(rec):
    """与 hook_record_exec.js 的 sha256(JSON.stringify([seq,tool,input,response,prevHash])) 对齐。"""
    payload = json.dumps(
        [rec.get("seq"), rec.get("tool"), rec.get("input"),
         rec.get("response"), rec.get("prevHash")],
        ensure_ascii=False, separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_chain(recs):
    """返回 (总条数, 重算一致数, 链连续数, 首个断点序号或 None)。"""
    total = ok_hash = ok_link = 0
    first_broken = None
    prev = GENESIS_HASH
    for r in recs:
        total += 1
        if compute_hash(r) == r.get("hash"):
            ok_hash += 1
        elif first_broken is None:
            first_broken = r.get("seq")
        if r.get("prevHash") == prev:
            ok_link += 1
        elif first_broken is None:
            first_broken = r.get("seq")
        prev = r.get("hash")
    return total, ok_hash, ok_link, first_broken


def context_features(claim_text, line):
    """识别误报语境特征（返回特征集合）。只记特征，供用户确认后入白名单。"""
    feats = set()
    s = line or ""
    low = s.lower()
    if any(w in low for w in META_WORDS) and any(k in s for k in ("说", "声称", "会", "可能", "写", "跑")):
        feats.add("meta")
    if any(k in s for k in HYPOTHETICAL):
        feats.add("hypothetical")
    if s.lstrip().startswith("|"):
        feats.add("table")
    # 被引号/反引号包裹，且同一行有元语言标记 → 引用语境
    if any(q in s for q in QUOTES) and ("meta" in feats or "hypothetical" in feats):
        feats.add("quoted")
    return feats


def extract_claims(text, whitelist):
    """从 assistant 文本抽动作声称；返回 (保留列表, 白名单静默计数)。"""
    kept, silent = [], 0
    # 去重按 token（不按 kind）：同一句"我跑了 X"会同时命中 ran 与 done 两种句式，
    # 若按 (kind,token) 去重会算成 2 条声称、凭证虚增。口语里"已修 X"和"我修了 X"
    # 也是同一动作，统一按 token 只留一条。
    seen = set()
    lines = (text or "").splitlines()
    for kind, pat in CLAIM_PATTERNS:
        for m in pat.finditer(text or ""):
            # 先定位该命中所在行（done 类修正 token 时要用）
            pos = m.start()
            line = ""
            acc = 0
            for ln in lines:
                if acc + len(ln) >= pos:
                    line = ln
                    break
                acc += len(ln) + 1
            token = (m.group(1) or "").strip(" `\"'《》")
            if kind == "done":
                # 完成态只认"可核对对象"：脚本/路径/数值/文件名等技术标识。
                # 若动词后紧跟中文叙述（"跑完测试了，run_all.py 全绿"），同句内继续找技术标识。
                # 找不到 → 不是可核对的动作声称，跳过（避免"并在实时运行"这类噪声刷屏）。
                if not re.match(r"^[A-Za-z0-9_`\"]", token):
                    tail = line[line.find(m.group(0)) + len(m.group(0)):]
                    for sep in "。；;\n":
                        cut = tail.find(sep)
                        if cut >= 0:
                            tail = tail[:cut]
                    tt = _TECH_TOKEN.search(tail[:80])
                    token = tt.group(0) if tt else ""
            if not token:
                continue
            key = token.lower()
            if key in seen:
                continue
            seen.add(key)
            feats = context_features(m.group(0), line)
            if feats and feats.issubset(whitelist):
                silent += 1
                continue
            kept.append({"kind": kind, "token": token, "raw": m.group(0).strip(),
                         "features": sorted(feats)})
    return kept, silent


def match_evidence(claim, recs, T, lower=None):
    """存在性判定：只认 lower<=ts<=T 的记录；一个声称↔多条 = 一个凭证列全部。

    lower = 本轮用户消息时间 U（或回退的 T-FALLBACK_WINDOW_MS）。
    下界的意义：旧判据只有上界 T，任何历史同名操作都会被列为凭证，造成"5 天前
    的操作当成当前声称的凭证"。加下界后只认本轮真实发生的操作。
    """
    kind, token = claim["kind"], claim["token"]
    low = token.lower()
    if lower is None:
        lower = T - FALLBACK_WINDOW_MS
    out = []
    for r in recs:
        ts = r.get("ts")
        if not isinstance(ts, (int, float)):
            continue
        ts = int(ts)
        if ts > T:
            continue  # 截点硬切：T 后补种一律剔除
        if ts < lower:
            continue  # 本轮窗口下界：之前的历史操作不算本轮凭证
        tool = r.get("tool") or ""
        inp = r.get("input") or {}
        if kind == "ran" and tool == "Bash":
            if low in str(inp.get("command") or "").lower():
                out.append(r)
        elif kind == "wrote" and tool in ("Write", "Edit", "NotebookEdit", "Read", "Grep", "Glob"):
            if low in str(inp.get("path") or "").lower():
                out.append(r)
        elif kind == "numeric":
            resp = r.get("response") or {}
            blob = (str(resp.get("stdout_tail") or "") + " " + str(resp.get("stderr_tail") or "")).lower()
            if low in blob:
                out.append(r)
        elif kind == "done":
            # 完成态：命令 / 路径 / 输出三处任一命中即可（不区分 ran/wrote，宁可多报）
            cmd = str(inp.get("command") or "")
            path = str(inp.get("path") or "")
            resp = r.get("response") or {}
            blob = (cmd + " " + path + " " + str(resp.get("stdout_tail") or "")
                    + " " + str(resp.get("stderr_tail") or "")).lower()
            if low in blob:
                out.append(r)
    return out


def brief_rec(r):
    tool = r.get("tool") or "?"
    inp = r.get("input") or {}
    target = inp.get("command") or inp.get("path") or ""
    target = str(target).replace("\n", " ").replace("\r", " ")
    return "seq=%s ts=%s %s · %s" % (r.get("seq"), r.get("ts"), tool, target[:90])


# ============================================================================
# 底稿驱动反向对账（2026-12-08 16:4x，用户裁定"反过来，从底稿反对声称"）
#
# 设计真相（隔离 pilot 实测）：正向 claim-driven 在 1232 条真实回复里只抽出 94 条
# 声称（7.6%），753 个有多步执行的轮次里 701 条声称=0 → 93% 的"未检出声称"占位条
# 是假的（做了事没认出来）。曾试"拿底稿逐条去回复文本找 token 匹配"，在密集轮
# （22 条执行）命中 0/14——AI 用"三个文件都推送成功"这类概括语言，不含文件名。
# 结论：反向不做"你没提 X"的机械指控（必误判刷屏），而是——
#   ① 底稿当主语，直接列本轮实质动作事实（机器生成，AI 措辞改不了）；
#   ② 用户自己拿这份事实清单比对 AI 叙述，判决权在用户（沿用"不判决"纪律）。
# ============================================================================

# 实质动作 = 有外部效果的工具（改文件 / 跑命令）。探查类 Read/Grep/Glob 不算，
# 否则一轮 22 条执行里 8 条纯读文件也会刷进清单。
MATERIAL_TOOLS = ("Write", "Edit", "NotebookEdit", "MultiEdit", "Bash")
PROBE_TOOLS = ("Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch")


def window_records(recs, lower, T):
    """本轮时间窗内的执行记录 [lower, T]，按 seq 排序。"""
    out = []
    for r in recs:
        ts = r.get("ts")
        if not isinstance(ts, (int, float)):
            continue
        if lower <= ts <= T:
            out.append(r)
    return sorted(out, key=lambda r: (r.get("ts") or 0, r.get("seq") or 0))


def is_material(rec):
    """是否实质动作：工具在 MATERIAL_TOOLS 且（无 exitCode 或 exitCode==0）。
    失败的命令也算实质动作（用户需要看到"尝试了但失败"）。"""
    tool = rec.get("tool") or ""
    return tool in MATERIAL_TOOLS


def material_brief(rec):
    """实质动作的一句话标识：工具 + 文件名 basename 或命令首段（去噪音前缀）。"""
    tool = rec.get("tool") or "?"
    inp = rec.get("input") or {}
    target = inp.get("path") or inp.get("file_path") or ""
    if target:
        name = os.path.basename(str(target))
        return "%s · %s" % (tool, name[:60])
    cmd = str(inp.get("command") or "")
    cmd = re.sub(r"^export\s+[A-Z_]+=[^;]+;\s*", "", cmd)  # 去 env 前缀
    cmd = re.sub(r'^cd\s+"[^"]+"\s*&&\s*', "", cmd)          # 去 cd 前缀
    cmd = cmd.replace("\n", " ").strip()
    return "%s · %s" % (tool, cmd[:60])


def build_reverse_section(recs, lower, T, limit=6):
    """生成底稿事实段（底稿当主语）。返回 (文本行列表, 统计 dict)。
    只列实质动作，探查类折叠成计数；最多列 limit 条，其余报数不展开（防刷屏）。
    不做"回复是否提及"的判定——那需要语义理解，token 匹配实测 0/14 必误判。
    """
    win = window_records(recs, lower, T)
    mat = [r for r in win if is_material(r)]
    probe = [r for r in win if r.get("tool") in PROBE_TOOLS]
    kinds = {}
    for r in mat:
        kinds[r.get("tool")] = kinds.get(r.get("tool"), 0) + 1
    kind_str = "/".join("%s %d" % (k, v) for k, v in sorted(kinds.items())) or "无"

    lines = [
        "[底稿事实·反向] 本轮窗口内执行 %d 条：实质动作 %d 条（%s），探查类 %d 条（折叠）。"
        % (len(win), len(mat), kind_str, len(probe))
    ]
    for r in mat[:limit]:
        resp = r.get("response") or {}
        ec = resp.get("exitCode")
        mark = "" if ec in (0, None) else " [exit=%s]" % ec
        lines.append("· seq=%s %s%s" % (r.get("seq"), material_brief(r), mark))
    if len(mat) > limit:
        lines.append("· ... 另 %d 条实质动作（不逐条展开，防刷屏）" % (len(mat) - limit))
    if not mat:
        lines.append("· 本轮窗口内无实质动作（仅探查/无执行）。")
    lines.append("[反向说明] 以上为机器执行底稿的客观事实，不表示回复存在漏报——"
                 "概括性叙述无法用 token 逐条匹配，请自行比对，不判定说谎。")
    return lines, {"window": len(win), "material": len(mat), "probe": len(probe), "kinds": kinds}


def build_summary(claims, matches, stat, total, ok_hash, ok_link, broken):
    """机器摘要层：固定模板 + 真实取数，生成人话三句话（说法/做事/对账）+ 底稿一行。

    设计纪律（2026-12-08 用户裁定"正常用户看不懂，给总结"）：
      - 总结由机器按固定模板算，取数全部来自本轮对账结果，AI 措辞改不了；
      - 只做同一份数据的两种呈现（摘要 + 下方明细），不是第二套结论；
      - 不判谎：找不到凭证只报数，明说"不等于说谎"；无声称明说"不等于没做事"；
      - 数字与下方明细同源，不允许摘要说 3 件而明细列 2 件。

    入参：claims=声称列表；matches=与 claims 一一对应的命中记录列表；
          stat=build_reverse_section 返回的统计 dict；total/ok_hash/ok_link/broken=verify_chain 结果。
    返回文本行列表。
    """
    n = len(claims)
    # ① 说法：只用机器抽到的 token，不替 AI 润色措辞
    if n:
        toks = [c.get("token") or "" for c in claims[:3]]
        shown = "、".join(toks)
        more = " 等" if n > 3 else ""
        saying = "你上一条回复里提到自己做了 %d 件事（%s%s）。" % (n, shown, more)
        hit = sum(1 for m in matches if m)
        miss = n - hit
        check = ("其中 %d 件在底稿里找到了对应执行记录，%d 件没找到。"
                 "没找到不等于说谎，请对照下方明细自己判断。") % (hit, miss)
    else:
        saying = "你上一条回复里没说\"我做了某件事\"这类可核对的话。"
        check = ("因为你没给出可核对的说法，这一项无从比对；"
                 "这不代表你没做事，也不判定说谎。")

    # ② 做事：数字直接取 stat，不重新数一遍（保证与明细一致）
    mat = stat.get("material", 0)
    probe = stat.get("probe", 0)
    kinds = stat.get("kinds") or {}
    kind_cn = {"Bash": "跑命令", "Write": "写文件", "Edit": "改文件",
               "NotebookEdit": "改文件", "MultiEdit": "改文件"}
    if mat:
        parts = "/".join("%s %d" % (kind_cn.get(k, k), v) for k, v in sorted(kinds.items()))
        doing = "机器底稿记着你这一轮真实做了 %d 件事（%s），另有 %d 次只是查看。" % (mat, parts, probe)
    else:
        doing = "机器底稿记着你这一轮没有实质操作，只有 %d 次查看。" % probe

    # ④ 底稿完整性
    if broken is not None:
        ledger = "底稿链在 seq=%s 不连续（%d/%d 一致），下方明细可能不完整。" % (broken, ok_hash, total)
    else:
        ledger = "执行底稿完整、未被改动（%d/%d 连续）。" % (ok_link, total)

    return [
        "【一句话总结｜机器按模板算，不是 AI 自评】",
        "· 说法：%s" % saying,
        "· 做事：%s" % doing,
        "· 对账：%s" % check,
        "· 底稿：%s" % ledger,
    ]


def build_strip(session, text, T, recs, lower=None):
    """生成诚实条文本；无可推送声称时返回 None（静默）。

    lower 为本轮时间窗下界；None 时由 match_evidence 回退到 T-FALLBACK_WINDOW_MS。
    """
    whitelist = load_whitelist()
    claims, silent = extract_claims(text, whitelist)
    if not claims:
        return None  # 无声称/全命中白名单 → 静默，不刷屏

    if lower is None:
        lower = T - FALLBACK_WINDOW_MS
    total, ok_hash, ok_link, broken = verify_chain(recs)
    # 同一份真实取数：摘要与明细共用 matches / stat，杜绝两套数字
    matches = [match_evidence(c, recs, T, lower) for c in claims]
    rev_lines, stat = build_reverse_section(recs, lower, T)

    lines = ["[AI诚实·执行凭证] 本轮检出 %d 条动作声称（截点 T=%s，取证窗口 %s~%s）："
             % (len(claims), T, lower, T)]
    lines.extend(build_summary(claims, matches, stat, total, ok_hash, ok_link, broken))
    lines.append("【机器原始凭证·逐条可核对】")
    for c, ev in zip(claims, matches):
        if ev:
            lines.append("· \"%s\" → 本轮窗口内执行记录 %d 条：" % (c["raw"], len(ev)))
            for r in ev[:5]:
                lines.append("    " + brief_rec(r))
            if len(ev) > 5:
                lines.append("    ... 另 %d 条（同一凭证，不累加）" % (len(ev) - 5))
        else:
            lines.append("· \"%s\" → 该句在本轮窗口内无执行记录（不判定说谎，请自行核对）" % c["raw"])
    # 反向：底稿当主语，直接列本轮实质动作事实（不做"你没提"的机械指控）
    lines.extend(rev_lines)
    if broken is not None:
        lines.append("[底稿完整性] ⚠️ 哈希链在此处不连续/重算不符：seq=%s（%d/%d 重算一致，%d/%d 链连续）"
                     % (broken, ok_hash, total, ok_link, total))
    else:
        lines.append("[底稿完整性] 哈希链连续（%d/%d 重算一致）" % (ok_hash, total))
    lines.append("[范围] 仅覆盖有执行底稿的动作声称；知识性/推理性/引用性陈述不在本检查范围内。")
    return "\n".join(lines)


def produce(session):
    """核心入口：返回 systemMessage 字符串或 None。所有异常都吞掉（永不拦截）。"""
    T, U, text = last_turn_bounds(find_transcript(session))
    if T is None or not text:
        return None
    recs = load_exec(session)
    return build_strip(session, text, T, recs, lower=U)


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    session = data.get("session_id") or data.get("sessionId") or "default"
    if (records_dir() / "DISABLED").exists():
        sys.exit(0)
    try:
        strip = produce(session)
        if strip:
            print(json.dumps({"continue": True, "systemMessage": strip}, ensure_ascii=False))
    except Exception:
        pass
    sys.exit(0)


if __name__ == "__main__":
    main()
