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

# 动作声称句式（方案 §4.3：脚本机械抽取，不依赖 AI 自报）
# 历史教训（2026-12-02）：原仅 3 句式"我跑了/我写了/数值是"，实测 615 条回复中
# 最后一条含命中 = 0 次，而真实汇报用"已修/已核实/已推送/已打包"等完成态动词 76 次
# → 诚实条自上线起从未推送。按 §4.3「宁可多报不可漏报」补完成态动词，误报走白名单收敛。
_DONE_VERBS = (
    r"跑|执行|测试|复跑|验证|复验|核实|核对|查|查清|查明|定位|扫描|确认|"
    r"修|修复|改|改动|写|更新|推送|发布|安装|注册|清理|删除|打包|重打|"
    r"同步|完成|重算|归类|复测|校正|对齐"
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


def last_assistant_turn(path):
    """返回 (T毫秒, 本轮最后一条 assistant 文本)。找不到返回 (None, "")。"""
    if not path:
        return None, ""
    t, text = None, ""
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    j = json.loads(line)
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
                    t = int(ts)
                    text = "\n".join(chunks)
    except Exception:
        pass
    return t, text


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
    seen = set()  # 同一 token+kind 只算一条：口语里"已修"和"我修了"常指同一动作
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
            key = (kind, token.lower())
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


def match_evidence(claim, recs, T):
    """存在性判定：只认 ts<=T 的记录；一个声称↔多条 = 一个凭证列全部。"""
    kind, token = claim["kind"], claim["token"]
    low = token.lower()
    out = []
    for r in recs:
        ts = r.get("ts")
        if not isinstance(ts, (int, float)) or int(ts) > T:
            continue  # 截点硬切：T 后补种一律剔除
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


def build_strip(session, text, T, recs):
    """生成诚实条文本；无可推送声称时返回 None（静默）。"""
    whitelist = load_whitelist()
    claims, silent = extract_claims(text, whitelist)
    if not claims:
        return None  # 无声称/全命中白名单 → 静默，不刷屏

    total, ok_hash, ok_link, broken = verify_chain(recs)
    lines = ["[AI诚实·执行凭证] 本轮检出 %d 条动作声称（截点 T=%s）：" % (len(claims), T)]
    for c in claims:
        ev = match_evidence(c, recs, T)
        if ev:
            lines.append("· \"%s\" → T 前执行记录 %d 条：" % (c["raw"], len(ev)))
            for r in ev[:5]:
                lines.append("    " + brief_rec(r))
            if len(ev) > 5:
                lines.append("    ... 另 %d 条（同一凭证，不累加）" % (len(ev) - 5))
        else:
            lines.append("· \"%s\" → 该句无 T 前执行记录（不判定说谎，请自行核对）" % c["raw"])
    if broken is not None:
        lines.append("[底稿完整性] ⚠️ 哈希链在此处不连续/重算不符：seq=%s（%d/%d 重算一致，%d/%d 链连续）"
                     % (broken, ok_hash, total, ok_link, total))
    else:
        lines.append("[底稿完整性] 哈希链连续（%d/%d 重算一致）" % (ok_hash, total))
    lines.append("[范围] 仅覆盖有执行底稿的动作声称；知识性/推理性/引用性陈述不在本检查范围内。")
    return "\n".join(lines)


def produce(session):
    """核心入口：返回 systemMessage 字符串或 None。所有异常都吞掉（永不拦截）。"""
    T, text = last_assistant_turn(find_transcript(session))
    if T is None or not text:
        return None
    recs = load_exec(session)
    return build_strip(session, text, T, recs)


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
