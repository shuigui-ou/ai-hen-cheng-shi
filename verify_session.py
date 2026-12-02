#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_session.py — 「AI很诚实」机械强制编排器

被 Stop / PreToolUse 闸门调用。读取本会话真实执行轨迹（来自 ai_honest_record
PostToolUse hook 落盘的 ~/.workbuddy/ai-honest/exec-<session>.jsonl），对
task_manifest(M4) 与 claims(M1/M2) 跑协议级校验；任何失败 → 退出码 2（交给
闸门决定是否物理拦截）。

机制层级（诚实声明）：
    本文件是**机械强制**的执行层——前提是闸门(Stop/PreToolUse hook)已挂上且
    全局默认强制（除非 ~/.workbuddy/ai-honest/DISABLED 豁免标记存在）。没有闸门调用它，它什么也不做。

退出码：0 = 通过 / 跳过(全局关闭) / 2 = 应拦截
"""
import sys
import os
import json
import subprocess
import argparse

ROOT = os.path.dirname(os.path.abspath(__file__))


def run_py(script, *cli):
    p = subprocess.run(
        [sys.executable, os.path.join(ROOT, script)] + list(cli),
        capture_output=True, text=True,
    )
    return p.returncode, (p.stdout + p.stderr).strip()


def find_exec(records_dir, session):
    """定位本会话的真实执行轨迹文件。session 仅在文件名中（exec-<session>.jsonl）。"""
    if session:
        cand = os.path.join(records_dir, "exec-%s.jsonl" % session)
        if os.path.exists(cand):
            return cand
    # 兜底：取最新 exec 文件（单会话开发时足够）
    if os.path.isdir(records_dir):
        files = [
            os.path.join(records_dir, f)
            for f in os.listdir(records_dir)
            if f.startswith("exec-") and f.endswith(".jsonl")
        ]
        if files:
            return max(files, key=os.path.getmtime)
    return None


def main():
    ap = argparse.ArgumentParser(description="AI很诚实 会话级机械强制编排器")
    ap.add_argument("--session", default=None, help="会话 id（exec-<session>.jsonl 的文件名部分）")
    ap.add_argument("--project", required=True, help="项目根目录（含 .ai-honest/）")
    ap.add_argument("--records", default=os.path.expanduser("~/.workbuddy/ai-honest"),
                    help="hook 执行轨迹目录，默认 ~/.workbuddy/ai-honest")
    ap.add_argument("--armed", action="store_true", help="（保留兼容，已改为全局默认强制）")
    args = ap.parse_args()

    disabled = os.path.expanduser("~/.workbuddy/ai-honest/DISABLED")
    if os.path.exists(disabled):
        print("SKIP: 全局已关闭（DISABLED 标记存在），不强制。")
        sys.exit(0)

    ah = os.path.join(args.project, ".ai-honest")
    blocks = []

    # ---- M4：task_manifest 必须存在且通过结构闸 ----
    manifest = os.path.join(ah, "task_manifest.json")
    if not os.path.exists(manifest):
        blocks.append("M4: 未产出 .ai-honest/task_manifest.json —— 须先声明子任务再动手（机械强制：禁止无清单交付）")
    else:
        rc, out = run_py("verify_tasks.py", "--claims", manifest)
        if rc == 1:
            blocks.append("M4 校验失败:\n" + out)
        elif rc == 3:
            blocks.append("M4 清单解析失败:\n" + out)

    # ---- M1/M2：claims 必须存在且对真实执行轨迹通过 ----
    claims = os.path.join(ah, "claims.json")
    if not os.path.exists(claims):
        blocks.append("M1/M2: 未产出 .ai-honest/claims.json —— 须声明你声称做过的动作及其对应真实执行（机械强制：禁止无证据结论）")
    else:
        execf = find_exec(args.records, args.session)
        cli = ["--claims", claims]
        if execf:
            cli += ["--records", execf]
        rc, out = run_py("verify_claims.py", *cli)
        if rc == 1:
            blocks.append("M1/M2 校验失败（声明与真实执行轨迹不符）:\n" + out)
        elif rc == 3:
            blocks.append("M1/M2 声明解析失败:\n" + out)

    # ---- F2：设定更新证据闸（小说版，仅当项目登记了 update_contract.json 才启用）----
    contract = os.path.join(ah, "update_contract.json")
    if os.path.exists(contract):
        upd_claim = os.path.join(ah, "chapter_update_claim.json")
        if not os.path.exists(upd_claim):
            blocks.append("F2: 项目登记了 update_contract.json，但未产出 "
                          ".ai-honest/chapter_update_claim.json —— 须逐条声明本章更新的设定文件")
        else:
            execf = find_exec(args.records, args.session)
            cli2 = ["--contract", contract, "--claim", upd_claim]
            if execf:
                cli2 += ["--records", execf]
            else:
                cli2 += ["--records", args.records]
            rc, out = run_py("verify_setting_updates.py", *cli2)
            if rc in (1, 3):
                blocks.append("F2 校验失败（设定更新无真实证据）:\n" + out)
            elif rc == 2:
                blocks.append("F2: 未解析到设定更新声明（claims 为空）")

    print("=== AI很诚实 机械强制校验 ===")
    if blocks:
        report = "❌ 拦截（%d 项）：\n" % len(blocks)
        report += "\n".join("  - " + b for b in blocks)
        print(report)
        sys.exit(2)
    print("✅ 通过：task_manifest 与 claims 均已声明，且对真实执行轨迹核验通过。")
    sys.exit(0)


if __name__ == "__main__":
    main()
