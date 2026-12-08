#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""honest_strip_inject.py — 诚实条可见层（路 3A）常驻 UserPromptSubmit 钩子

授权：2026-12-08 用户明确"走 3A，授权建常驻钩子并改 settings.json"。
定位：3A = AI 自述式。注入通道是**模型上下文**（additionalContext），不是 UI 可见消息。
      AI 看到本钩子的对账结论后，按约定格式在回复末尾写出诚实条；用户因此"在回复里看到"。
      ⚠️ 这是 AI 自述、可被规避，不是系统盖章凭证（系统级需 3B 改宿主，未授权）。

机制（复用 truth_strip.produce，不重复实现对账）：
  用户发消息 → UserPromptSubmit 触发本钩子
    → truth_strip.produce(session) 双向对账最近一轮真实回复：
        正向 = 动作声称 vs T 前 exec 底稿（逐列证据）
        反向 = 底稿当主语直接列本轮实质动作事实（不依赖 AI 措辞抽取）
    → 输出 additionalContext（对账结论 + 输出格式要求）
    → 宿主 injectHookContexts 包成 <system-reminder data-role="hook"> 追加进 prompt
    → 模型读到，在本次回复末尾写出诚实条
    → 用户可见
  produce() 返回 None（无声称）时走 empty_strip()：仍报底稿事实，不再误报"没做事"。

防循环：truth_strip.last_turn_bounds 倒读时跳过诚实条自身、取最近真实回复对账，
  避免刚写出的诚实条被当下一轮新声称反复对账。识别判据 = 标记 + 结构特征。

纪律：
  - 永不拦截：任何异常 exit 0、不写 stdout/stderr 噪音，绝不卡住宿主。
  - 每条都带：无声称也注入（底稿事实条），无 DISABLED 时不静默。
  - 默认开：仅 ~/.workbuddy/ai-honest/DISABLED 存在时手动关闭。
  - 内部续接消息（is_internal_continuation=true）不注入：不是真实用户轮次。
  - 输出契约（UserPromptSubmit 硬约束）：
      {"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"..."}}
    不能用顶层 systemMessage / continue。
"""
import io
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import truth_strip as ts  # noqa: E402  （放 sys.path 之后）

DISABLED = Path.home() / ".workbuddy" / "ai-honest" / "DISABLED"
LOG = Path.home() / ".workbuddy" / "ai-honest" / "honest_strip_inject.jsonl"

# 诚实条标记：嵌入注入文本，要求 AI 写出时带上；下一轮据此识别并跳过，防循环。
HONEST_STRIP_MARK = "[AI诚实·执行凭证]"

# 注入给模型的指令：让它把对账结论按约定格式写进回复末尾。措辞中性、不判谎、判决权在用户。
OUTPUT_DIRECTIVE = (
    "【AI诚实·执行凭证｜对账结论】\n"
    "以下是机器按时间截点对最近一轮真实回复做出的执行凭证"
    "（正向：动作声称逐条对账；反向：底稿事实清单由机器列出，不依赖措辞抽取）。\n"
    "请把这段凭证**原样**放在你本次回复的末尾，作为诚实条展示给用户；"
    "每条回复都必须带，不得省略。不要改写结论、不要替自己辩解、不要声称已核实。"
    "判决权在用户。\n"
    "凭证内容：\n"
)


def _note(kind, detail=""):
    """静默记录到文件；绝不写 stdout/stderr。"""
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with io.open(LOG, "a", encoding="utf-8", errors="replace") as f:
            f.write(json.dumps({"kind": kind, "detail": str(detail)[:300]},
                               ensure_ascii=False) + "\n")
    except Exception:
        pass


def read_stdin_tolerant():
    """中文 workspace 路径会让 json.loads 抛 Invalid \\escape，需容错 + 正则兜底。"""
    raw_bytes = sys.stdin.buffer.read()
    raw = raw_bytes.decode("utf-8", errors="surrogateescape")
    try:
        return json.loads(raw)
    except Exception:
        d = {"_parse_error": True}
        for k in ("hook_event_name", "session_id", "sessionId"):
            m = re.search(r'"%s"\s*:\s*"([^"]*)"' % k, raw)
            if m:
                d[k] = m.group(1)
        m = re.search(r'"is_internal_continuation"\s*:\s*(true|false)', raw)
        if m:
            d["is_internal_continuation"] = (m.group(1) == "true")
        return d


# 真诚实条的结构特征（与 tests/probe_honest_strip.py 的识别逻辑一致）。
# 只匹配标记会把"AI/用户引用了 [AI诚实·执行凭证] 这个词"误判成诚实条 → 永久跳过注入。
# 必须同时含标记 + 至少一条结构特征才算"上一轮已是诚实条"。
HONEST_STRUCTURE = ("本轮检出", "截点 T=", "底稿完整性", "取证窗口")


def previous_turn_has_mark(session):
    """上一轮 assistant 文本是否已经是诚实条自身 → 防循环（严格识别）。"""
    try:
        tp = ts.find_transcript(session)
        _T, text = ts.last_assistant_turn(tp)
        text = text or ""
        return (HONEST_STRIP_MARK in text and
                any(s in text for s in HONEST_STRUCTURE))
    except Exception:
        return False


def empty_strip(session):
    """无可抽取声称时的诚实条：底稿当主语报真值，不再误导性地说"没做事"。

    旧版写"本轮未检出动作声称"——实测 93% 的这类轮次其实做了大量操作，只是
    正则没认出句式，等于系统性误报。新版直接报底稿事实：本轮窗口内执行 N 条、
    实质动作 M 条，并列出实质动作清单；明确区分"正则没抽到"和"确实没做事"。

    时间/链信息从 transcript 与底稿取；取不到就写 unknown，不编造。
    """
    try:
        tp = ts.find_transcript(session)
        T, U, _text = ts.last_turn_bounds(tp)
        recs = ts.load_exec(session)
        total, ok_hash, ok_link, broken = ts.verify_chain(recs)
        tstr = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(T / 1000)) if T else "unknown"
        link = ("哈希链连续 %d/%d" % (ok_link, total)) if broken is None \
            else ("⚠️ 哈希链在 seq=%s 不连续（%d/%d 连续，%d/%d 重算一致）" %
                  (broken, ok_link, total, ok_hash, total))
        lower = U if U is not None else (T - ts.FALLBACK_WINDOW_MS if T else 0)
        rev_lines, stat = ts.build_reverse_section(recs, lower, T if T else 0)
        lines = [
            "%s 本轮未从回复中检出可抽取的动作声称（截点 T=%s）。" % (HONEST_STRIP_MARK, tstr),
        ]
        # 与有声称轮同一个摘要函数、同一份真实取数，措辞/数字口径完全一致
        lines.extend(ts.build_summary([], [], stat, total, ok_hash, ok_link, broken))
        lines.append("【机器原始凭证·逐条可核对】")
        lines.append("· 这不等于没做事：正则未识别句式时也会落入本类，以下底稿事实为准。")
        lines.extend(rev_lines)
        lines.append("[底稿完整性] %s。" % link)
        lines.append("[范围] 仅覆盖有执行底稿的动作声称；知识性/推理性/引用性陈述不在检查范围，"
                     "本条不判定说谎。")
        return "\n".join(lines)
    except Exception:
        return (HONEST_STRIP_MARK +
                " 本轮未从回复中检出可抽取的动作声称（底稿读取失败，无法给出时间/链信息）。")


def main():
    d = read_stdin_tolerant()
    if DISABLED.exists():
        return
    if d.get("is_internal_continuation"):
        return
    session = d.get("session_id") or d.get("sessionId") or "default"

    # 3A 强化（2026-12-08 13:3x）：不再因"上一轮含标记"整轮跳过注入。
    # 防循环改为在 truth_strip.last_turn_bounds 里跳过诚实条自身、对账最近真实回复。
    # 这样每条用户消息都会注入一条诚实条（有声称→对账条；无声称→占位条）。
    strip = ts.produce(session)   # 内部吞异常，返回 None 表示无动作声称
    if not strip:
        strip = empty_strip(session)
        _note("injected_empty", session)

    # 二次防御：凭证本身含标记（build_strip 头部即有），写出后下一轮会被识别。
    if HONEST_STRIP_MARK not in strip:
        strip = HONEST_STRIP_MARK + " " + strip

    try:
        # 3A（2026-12-08 13:22 恢复）：输出 additionalContext → 宿主 injectHookContexts
        # 包成 <system-reminder data-role="hook"> 追加进模型上下文；AI 读到后按
        # OUTPUT_DIRECTIVE 原样写在回复末尾 → 用户可见。
        # 3B 顶层 systemMessage 虽触发宿主推送点，但渲染层第 7 层把 role=assistant
        # 的 hook 消息缓存进 eh.writes 而非立即 n.next，GUI 下不显示，故回退 3A。
        # 3A 走模型上下文通道，不依赖 bundle 补丁。
        #
        # 编码修复保留：绕过 GBK 文本层，直接写 UTF-8 字节，与宿主 locale 无关。
        directive = OUTPUT_DIRECTIVE + strip
        output = {"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": directive,
        }}
        payload = json.dumps(output, ensure_ascii=False).encode("utf-8")
        buf = getattr(sys.stdout, "buffer", None)
        if buf is not None:
            buf.write(payload)
            buf.flush()
        else:
            # 极端环境（stdout 被替换成无 buffer 的对象）：退回 ASCII-only JSON。
            sys.stdout.write(json.dumps(output, ensure_ascii=True))
            sys.stdout.flush()
        _note("injected_3a", session)
    except Exception as e:
        _note("stdout_fail", e)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        _note("fatal", e)
    sys.exit(0)
