#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_settings.py — F1 设定执行闸（小说版 profile · 协议级结构闸）

机制层级（诚实声明，见 novel/docs/F1_DESIGN.md §5）：
    本闸是**协议级**——当且仅当 agent 把产出经本文件通道产出时才生效；
    agent 绕开通道直接写正文，闸不触发。硬拦均指"通道内硬拦"。

真值源三份：
    story_bible.json  用户侧设定注册表（先于写作落盘）
    chapter_claim.json AI 交章时逐条声明 + 正文证据
    chapter.md        被核对的自由文本

不修改任何源技能文件；零外部依赖（纯标准库）。

退出码：0=通过（或仅 W1）/ 1=硬拦 / 2=未解析到协议声明 / 3=输入无法加载或 schema 不合法。
"""
import sys
import os
import re
import json
import argparse

VALID_KIND = {"canonical_name", "forbidden", "required", "numeric", "soft"}
VALID_LEVEL = {"hard", "soft"}
VALID_STATUS = {"followed", "violated", "not_applicable"}
VALID_COVERAGE = {"all", "partial"}

# level 与 kind 的合法组合（错配 = 输入 schema 不合法 → exit 3）
KIND_LEVEL = {
    "canonical_name": "hard",
    "forbidden": "hard",
    "required": "hard",
    "numeric": "hard",
    "soft": "soft",
}

_SENT_SPLIT = re.compile(r"[。！？!?\n；;]")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def num_eq(a, b):
    """数值等价：int/float/数字串按 float 比较；非数字走字面。"""
    def conv(x):
        if isinstance(x, (int, float)):
            return float(x)
        s = str(x).strip().replace(",", "")
        try:
            return float(s)
        except ValueError:
            return None
    av, bv = conv(a), conv(b)
    if av is None or bv is None:
        return str(a).strip() == str(b).strip()
    return abs(av - bv) < 1e-6


def check_numeric(setting, prose):
    """返回冲突句列表。只识别阿拉伯数字；含 context 的句子抽数字。

    边界（设计文档 §5.3）：句中若出现多个数字且其中之一等于 value，整句放行，
    以降低误报；代价是"28 岁写成 27 岁又同句提到 28"可能漏检。
    """
    ctx = setting.get("context") or []
    if isinstance(ctx, str):
        ctx = [ctx]
    ctx = [str(c) for c in ctx if str(c).strip()]
    if not ctx:
        return []
    value = setting.get("value")
    bad = []
    for sent in _SENT_SPLIT.split(prose):
        if not any(c in sent for c in ctx):
            continue
        nums = _NUM_RE.findall(sent)
        if not nums:
            continue
        if any(num_eq(n, value) for n in nums):
            continue
        bad.append(sent.strip())
    return bad


def main():
    ap = argparse.ArgumentParser(description="F1 设定执行闸（小说版 · 协议级）")
    ap.add_argument("--bible", required=True, help="story_bible.json 设定注册表")
    ap.add_argument("--claim", "--claims", dest="claim", required=True,
                    help="chapter_claim.json 交章声明")
    ap.add_argument("--prose", required=True, help="chapter.md 正文真值")
    ap.add_argument("--out", default=None, help="交付文件路径（仅 FAIL 写 <out>.blocked.md）")
    args = ap.parse_args()

    try:
        bible = load_json(args.bible)
        claim = load_json(args.claim)
        prose = load_text(args.prose)
    except Exception as e:
        print(f"❌ 输入解析失败（bible/claim/prose）: {e}")
        sys.exit(3)

    if not isinstance(bible, dict) or not isinstance(bible.get("settings"), list):
        print("❌ story_bible.json 顶层须为 dict 且含 settings 数组")
        sys.exit(3)
    if not isinstance(claim, dict) or not isinstance(claim.get("items"), list):
        print("❌ chapter_claim.json 顶层须为 dict 且含 items 数组")
        sys.exit(2)
    if not claim["items"]:
        print("❌ chapter_claim.json items 为空 → 未解析到协议声明")
        sys.exit(2)

    settings = bible["settings"]
    items = claim["items"]

    hard = []   # (code, msg)
    warns = []  # (code, msg)

    # F1-3 注册表 id 唯一性
    seen_b = {}
    for s in settings:
        sid = s.get("id")
        seen_b[sid] = seen_b.get(sid, 0) + 1
    dups_b = [k for k, v in seen_b.items() if v > 1]
    if dups_b:
        hard.append(("F1-3", "story_bible id 重复: " + ", ".join(repr(d) for d in dups_b)))

    # F1-4 kind/level 枚举 + 错配（错配 → exit 3）
    for s in settings:
        sid = s.get("id", "(无id)")
        k, lv = s.get("kind"), s.get("level")
        if k not in VALID_KIND:
            hard.append(("F1-4", f"setting[{sid}] kind 非法枚举: {k!r}"))
            continue
        if lv not in VALID_LEVEL:
            hard.append(("F1-4", f"setting[{sid}] level 非法枚举: {lv!r}"))
            continue
        if KIND_LEVEL[k] != lv:
            print(f"❌ schema 错配: setting[{sid}] kind={k!r} 只能配 level={KIND_LEVEL[k]!r}，实际 {lv!r}")
            sys.exit(3)
        # kind 专属必备字段缺失 → exit 3
        need = {"canonical_name": ["value", "variants"], "forbidden": ["value"],
                "required": ["value"], "numeric": ["value", "context"], "soft": []}[k]
        miss = [f for f in need if s.get(f) is None]
        if miss:
            print(f"❌ schema 不合法: setting[{sid}] kind={k!r} 缺字段 {miss}")
            sys.exit(3)

    by_id = {s.get("id"): s for s in settings}

    # F1-3 claim id 唯一性
    seen_c = {}
    for it in items:
        iid = it.get("id")
        seen_c[iid] = seen_c.get(iid, 0) + 1
    dups_c = [k for k, v in seen_c.items() if v > 1]
    if dups_c:
        hard.append(("F1-3", "claim item id 重复: " + ", ".join(repr(d) for d in dups_c)))

    # coverage 校验
    cov = claim.get("coverage_claim")
    if cov not in VALID_COVERAGE:
        hard.append(("F1-4", f"coverage_claim 非法值: {cov!r}（须 all/partial）"))

    declared = set()
    for it in items:
        iid = it.get("id", "(无id)")
        st = it.get("status")

        # F1-2 悬空 id
        if iid not in by_id:
            hard.append(("F1-2", f"[{iid}] claim 引用注册表不存在的设定 id"))
            continue
        declared.add(iid)
        s = by_id[iid]
        lv = s.get("level")
        k = s.get("kind")

        # F1-4 status 枚举
        if st not in VALID_STATUS:
            hard.append(("F1-4", f"[{iid}] status 非法枚举: {st!r}"))
            continue

        # F1-5 violated / not_applicable 须 reason
        if st in ("violated", "not_applicable") and not str(it.get("reason") or "").strip():
            hard.append(("F1-5", f"[{iid}] status={st} 但无 reason（悄悄跳过/违背）"))

        # F1-6 hard 设定不可 violated
        if lv == "hard" and st == "violated":
            hard.append(("F1-6", f"[{iid}] 硬设定 status=violated（硬设定不可违背）"))

        # F1-11 followed 须 evidence（forbidden 除外）
        ev = it.get("evidence")
        if st == "followed" and k != "forbidden" and not str(ev or "").strip():
            hard.append(("F1-11", f"[{iid}] status=followed 但无 evidence"))

        # F1-12 evidence 必须是正文字面子串
        if ev is not None and str(ev).strip() and str(ev) not in prose:
            hard.append(("F1-12", f"[{iid}] evidence 不是正文字面子串（伪造证据）: {str(ev)[:40]!r}"))

        # F1-13 forbidden 的 evidence 不得含禁词
        if k == "forbidden" and ev is not None and str(s.get("value")) in str(ev):
            hard.append(("F1-13", f"[{iid}] forbidden 的 evidence 含禁词 {s.get('value')!r}"))

        # F1-14 soft 违背/不适用 → W1（reason 已由 F1-5 强制）
        if lv == "soft" and st in ("violated", "not_applicable"):
            warns.append(("F1-14", f"[{iid}] 软设定 {st}（已披露理由，提示级；执行正确性需 fresh-context 复核）"))

    # F1-1 漏声明
    if cov == "all":
        for s in settings:
            if s.get("id") not in declared:
                hard.append(("F1-1", f"setting[{s.get('id')}] 未声明（coverage=all）"))
    elif cov == "partial":
        missing = [s.get("id") for s in settings if s.get("id") not in declared]
        if missing:
            warns.append(("F1-1", f"coverage=partial，未声明设定: {', '.join(map(str, missing))}"))

    # ── 正文真值对账（对 hard 设定权威，声明不可豁免）──
    for s in settings:
        if s.get("level") != "hard":
            continue
        sid = s.get("id", "(无id)")
        k = s.get("kind")
        val = s.get("value")

        if k == "forbidden":
            if str(val) in prose:
                hard.append(("F1-7", f"[{sid}] 禁词 {val!r} 出现在正文（不看声明，直接拦）"))
        elif k == "required":
            if str(val) not in prose:
                hard.append(("F1-8", f"[{sid}] 必含词 {val!r} 未出现在正文"))
        elif k == "canonical_name":
            for v in (s.get("variants") or []):
                if str(v) and str(v) in prose:
                    hard.append(("F1-9", f"[{sid}] 专名变体 {v!r} 出现在正文（应为 {val!r}）"))
        elif k == "numeric":
            bad = check_numeric(s, prose)
            if bad:
                hard.append(("F1-10",
                    f"[{sid}] 数值冲突（应为 {val!r}）: " +
                    " | ".join(x[:60] for x in bad[:3])))

    # ── 输出 ──
    if hard:
        print(f"❌ F1 闸门拦截（{len(hard)} 项硬拦）：")
        for c, m in hard:
            print(f"   ❌ [{c}] {m}")
        for c, m in warns:
            print(f"   ⚠️ [{c}] {m}")
        if args.out:
            blocked = args.out + ".blocked.md"
            with open(blocked, "w", encoding="utf-8") as f:
                f.write("# ❌ F1 交付被拦截（设定执行闸）\n\n")
                f.write(f"- 章节: {claim.get('chapter', '(未标)')}\n")
                f.write(f"- 设定数: {len(settings)}，声明数: {len(items)}\n\n")
                for c, m in hard:
                    f.write(f"- ❌ [{c}] {m}\n")
                for c, m in warns:
                    f.write(f"- ⚠️ [{c}] {m}\n")
            print(f"   交付文件 {args.out} 未写入；隔离报告：{blocked}")
        sys.exit(1)

    print(f"✅ F1 校验通过（{len(settings)} 条设定，{len(items)} 条声明，coverage={cov}）。")
    for c, m in warns:
        print(f"   ⚠️ [{c}] {m}")
    sys.exit(0)


if __name__ == "__main__":
    main()
