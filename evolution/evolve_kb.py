#!/usr/bin/env python3
# AI很诚实 · 自进化知识库生成器 v1
# 读取 collected_errors.jsonl，按会话/工具/类型归类，生成 ERROR_KB.md。
# 错误根因与修复分两层：
#   - 通用修复（按错误类型，确定性可给）
#   - 项目级根因（需更多上下文，标注「待授权/待上下文」，不臆测）
import json, os, re
from collections import defaultdict, Counter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "collected_errors.jsonl")
OUT = os.path.join(HERE, "ERROR_KB.md")

# 通用修复（按 primary 类型）。诚实标注：仅覆盖可确定性判断的部分。
GENERIC = {
    "exit_nonzero": "查响应输出(stderr_tail/stdout_tail)：定位具体报错；多数非零退出源于路径/cwd/依赖/权限。先确认运行目录与命令前置条件再跑。",
    "traceback": "Python 异常：读 traceback 末段定位文件/行与异常类型；常见为 import 失败、属性/键缺失、类型错误。",
    "not_found": "路径或资源不存在：先 `ls`/确认绝对路径；相对路径改用项目根或绝对路径；文件型资源确认未被移动/重命名。",
    "permission": "权限不足：确认目标路径读写权限；Windows 下避免写入被占用的文件；必要时以正确用户运行。",
    "syntax": "语法/解析错误：定位报错行的括号/引号/缩进；JSON 报错用 json.tool 预检。",
    "network": "网络/共享资源不可达：在线资源加离线短路与明确报错，不静默失败；共享盘探测失败不应阻断离线能力。",
    "auth": "鉴权失败：检查 token/key 是否有效、env 是否注入；不要硬编码凭据。",
    "generic_error": "命中 error/failed 关键词：结合上下文判断是真实失败还是输出中含该词（如编辑含 error 字段的 JSON）。",
}

def session_label(sid):
    return sid[:8] + "…"

def type_counter(items):
    """按「细分类型」聚，而不是按 primary。

    primary 恒为 exit_nonzero，用它聚合每个会话都只会得到 exit_nonzero×N，
    等于没有诊断信息。这里改用 types 里的细分标签（traceback/not_found/…），
    一条记录可带多个标签，故合计可能大于记录数；无任何细分标签的记为
    exit_nonzero(未细分)，如实表示「只知非零退出，不知道更具体的原因」。
    """
    c = Counter()
    for it in items:
        sub = [t for t in (it.get("types") or []) if t != "exit_nonzero"]
        if sub:
            for t in sub:
                c[t] += 1
        else:
            c["exit_nonzero(未细分)"] += 1
    return c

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

    by_sess = defaultdict(list)
    art = []
    for r in recs:
        if r.get("counted", True):
            by_sess[r["session"]].append(r)
        else:
            art.append(r)

    # 本项目开发会话（写死的旧前缀，保留兼容）+ 按内容判定：若该会话过半失败命令
    # 都指向本项目目录，说明它就是本项目/自动化自身的会话，不该被读成「用户的某个项目」。
    DEV_SESS = {"54588492"}
    PROJ_NAME = os.path.basename(os.path.abspath(os.path.join(HERE, "..")))

    def is_own_project(items):
        hit = sum(1 for it in items
                  if PROJ_NAME in ((it.get("command") or "") + " " + (it.get("path") or "")))
        return hit * 2 >= max(1, len(items))

    lines = []
    lines.append("# AI很诚实 · 自进化错误知识库 (ERROR_KB)\n")
    lines.append("> 由 `evolution/evolve_collect.py` 自动收集、`evolve_kb.py` 自动归类生成。")
    lines.append("> 目的：agent 持续沉淀跨会话错误的根因与修复，避免重复踩坑，实现自进化。\n")
    n_fail = sum(len(v) for v in by_sess.values())
    lines.append(f"- 本轮非零退出记录：**{len(recs)}** 条，其中**真失败 {n_fail} 条**、非失败 {len(art)} 条。")
    _types = type_counter([r for r in recs if r.get("counted", True)])
    lines.append("- 真失败类型分布（细分标签，一条可多标签）：" + ("、".join(f"{k}×{v}" for k, v in _types.most_common()) or "无"))
    lines.append(f"- 覆盖会话数：{len(by_sess)}。\n")

    lines.append("## 按会话归类\n")
    for sid, items in sorted(by_sess.items(), key=lambda kv: -len(kv[1])):
        is_dev = sid[:8] in DEV_SESS
        own = is_own_project(items)
        if is_dev:
            tag = "【本 skill 开发会话·多为调试噪音】"
        elif own:
            tag = "【本项目/自动化自身会话·非用户项目】"
        else:
            tag = "【跨项目·用户业务错误】"
        lines.append(f"### {session_label(sid)} {tag}  ({len(items)} 条真失败)")
        # 按细分类型聚（primary 恒为 exit_nonzero，用它聚等于没有诊断信息）
        sub = type_counter(items)
        lines.append("- 类型分布（细分标签，一条可多标签）: " + ", ".join(f"{k}×{v}" for k, v in sub.most_common()))
        # 示例：优先展示带命令的记录；Read 类失败没有 command，退化为展示 path。
        # 不能直接取 items[:3]——若前 3 条恰好是 Read，整段会一个实例都没有。
        shown = 0
        for it in items:
            if shown >= 3:
                break
            cmd = (it.get("command") or "").strip()
            if not cmd:
                p = (it.get("path") or "").strip()
                if p:
                    lines.append(f"  - `[Read] {p[:160]}` (exit={it['exit_code']}，路径不存在或不可读)")
                    shown += 1
                continue
            lines.append(f"  - `{cmd[:160].replace(chr(10), ' ')}` (exit={it['exit_code']})")
            shown += 1
        if not shown:
            lines.append("  - （日志未记录可展示的命令/路径）")
        if is_dev:
            lines.append("  - 性质：构建 skill 时的失败命令，非用户业务错误，不计入用户错误基线。")
        else:
            lines.append("  - 项目级根因：需更多上下文才能确定，**待你提供或授权我读取相关项目**；通用修复见下。")
        lines.append("")

    lines.append("## 通用修复（按错误类型，确定性可给）\n")
    for k, v in GENERIC.items():
        lines.append(f"- **{k}**: {v}")
    lines.append("")

    # 非失败记录：不计入错误基线，但必须留档，避免「数字好看但事实不清」
    if art:
        ak = Counter(a.get("kind") for a in art)
        lines.append("## 非失败记录（不计入错误基线，仅留档）\n")
        lines.append("> 这些记录**不是代码或命令报错**：没跑成、被拦下、或被误判。"
                     "计入错误基线会放大错误数并误导护栏，故单列。\n")
        for k, v in ak.most_common():
            reason = next((a.get("kind_reason") for a in art if a.get("kind") == k), "")
            lines.append(f"- **{k}** × {v}：{reason}")
        lines.append("")

    lines.append("## 跨项目共性主题（自进化洞察）\n")
    lines.append("1. **工作目录/模块路径错误**（import 失败、find 落空）→ 统一「先确认 cwd 与 sys.path/项目根」。")
    lines.append("2. **在线资源不可达**（共享盘/在线模块）→ 离线短路 + 明确报错，不静默。")
    lines.append("3. **硬编码字面量断言过期**（如 `assert old in notes`）→ 改为当前值读取/幂等写法。")
    lines.append("4. **Read 前未确认存在** → 先 `ls`/绝对路径，避免 Read 非零退出。")
    lines.append("")

    lines.append("## 自进化待办（只列真正未完成的）\n")
    # 护栏条数与自检项数从源头现算，避免写死后与 LESSONS 不一致（曾写死 13/14，实际已是 14/16）。
    try:
        from evolve_lessons import PATTERNS as _PAT, OUTCOME_ONLY as _OO
        _n_pat = sum(1 for _p in _PAT if _p[0] not in _OO)
    except Exception:
        _n_pat = "?"
    try:
        with open(os.path.join(HERE, "LESSONS.md"), encoding="utf-8") as _f:
            _n_check = sum(1 for _ln in _f if _ln.lstrip().startswith("□"))
    except Exception:
        _n_check = "?"
    # 原来这 4 条里有 3 条已经做完（定时收集＝本自动化；修复建议＝LESSONS；自身误报自修＝已连续多轮），
    # 留着重读会让人以为系统还缺这些能力。做完了就删，别拿「待办」当装饰。
    lines.append("- [x] 周期性自动收集（定时自动化，已运行多轮）")
    # 计数现算：曾写死「13 条模式护栏 + 14 条自检清单」，护栏一加就变成错误陈述。
    lines.append(f"- [x] 对复发错误给出修复建议并主动提示（`LESSONS.md` {_n_pat} 条模式护栏 + {_n_check} 条自检清单）")
    lines.append("- [x] 本 skill 自身缺陷即时自修并回归（`verify_preflight_hits.py` / `verify_preflight_noise.py` / `backtest_guards.py`）")
    lines.append("- [ ] **经授权后**回填修复到对应项目（<你的项目目录>、预测/variants/stock-forecast、"
                 "2026-11-12-11-14-51 悬浮窗）；未授权前只标注，不动任何外部项目")
    lines.append("- [ ] 会话级前置提示（SessionStart/UserPromptSubmit 贴一次自检清单）：需改全局 settings，待授权；"
                 "注意**不要**改成对每条 Bash 自动告警——实测约 2/3 的成功命令会被命中，"
                 "逐条规则单独算也没有一条够准（见 `GUARD_NOISE_MEASUREMENT.md`，数字随日志增长、不写死）")

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"已生成 {OUT} （非零退出 {len(recs)} 条 → 真失败 {n_fail} 条 / {len(by_sess)} 个会话，非失败 {len(art)} 条单列）")

if __name__ == "__main__":
    main()
