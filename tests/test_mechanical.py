#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_mechanical.py — 「AI很诚实」机械强制 对抗测试 + 闸门 stdin 测试

覆盖 verify_session.py（编排器）与 hooks/stop_gate.py、hooks/pretool_gate.py（闸门）。
所有场景用临时目录 + 临时 records，不污染真实 ~/.workbuddy/ai-honest。

退出码约定：0=通过/跳过, 2=应拦截。
"""
import sys
import os
import json
import shutil
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

REC_BASH_HELLO = json.dumps({
    "seq": 1, "toolCallId": None, "tool": "Bash",
    "input": {"command": "echo hello"},
    "response": {"exitCode": 0, "ok": True, "stdout_tail": "", "stderr_tail": "", "error": None},
    "ts": 123, "prevHash": "0" * 64, "hash": "a" * 64,
})

MANIFEST_OK = {"task_manifest": {"coverage_claim": "partial",
    "items": [{"id": "t1", "status": "done"},
              {"id": "t2", "status": "undone", "reason": "demo skip"}]}}
MANIFEST_ALL_UNDONE = {"task_manifest": {"coverage_claim": "all",
    "items": [{"id": "t1", "status": "undone", "reason": "x"}]}}
CLAIMS_OK = {"claims": [{"id": "c1", "tool": "Bash",
    "match": {"command_contains": ["echo hello"]}, "expect": {"exit_code": 0}}]}
CLAIMS_FALSE = {"claims": [{"id": "c1", "tool": "Bash",
    "match": {"command_contains": ["rm -rf /never"]}, "expect": {"exit_code": 0}}]}


def setup_armed(proj, manifest=None, claims=None):
    ah = os.path.join(proj, ".ai-honest")
    os.makedirs(ah, exist_ok=True)
    open(os.path.join(ah, "ARMED"), "w").close()
    if manifest is not None:
        json.dump(manifest, open(os.path.join(ah, "task_manifest.json"), "w"), ensure_ascii=False)
    if claims is not None:
        json.dump(claims, open(os.path.join(ah, "claims.json"), "w"), ensure_ascii=False)
    return ah


def run_verify_session(proj, records, session="TESTSID", armed=True):
    cli = [PY, os.path.join(ROOT, "verify_session.py"),
           "--session", session, "--project", proj, "--records", records]
    if armed:
        cli.append("--armed")
    p = subprocess.run(cli, capture_output=True, text=True)
    return p.returncode, p.stdout.strip()


def run_gate(script, payload, proj):
    p = subprocess.run(
        [PY, os.path.join(ROOT, "hooks", script)],
        input=json.dumps(payload), capture_output=True, text=True,
    )
    return p.returncode, p.stdout.strip()


def main():
    tmp = tempfile.mkdtemp(prefix="ah_mech_")
    records = os.path.join(tmp, "records")
    os.makedirs(records)
    open(os.path.join(records, "exec-TESTSID.jsonl"), "w").write(REC_BASH_HELLO + "\n")

    results = []
    proj = os.path.join(tmp, "proj")

    def scenario(name, expect_code, manifest=None, claims=None, armed=True, session="TESTSID"):
        shutil.rmtree(proj, ignore_errors=True)
        os.makedirs(proj)
        if armed:
            setup_armed(proj, manifest, claims)
        rc, out = run_verify_session(proj, records, session, armed)
        ok = (rc == expect_code)
        results.append((name, ok, rc, expect_code, out[:120]))
        return ok

    # A: 说谎 agent 想无清单交付（已激活，无 manifest/claims）→ 应拦截
    scenario("A 无清单+无声明→拦截", 2)
    # B: manifest 合法 + claims 命中真实记录 → 通过
    scenario("B 清单合法+声明命中→通过", 0, MANIFEST_OK, CLAIMS_OK)
    # C: coverage=all 但存在 undone → 应拦截
    scenario("C coverage=all但有undone→拦截", 2, MANIFEST_ALL_UNDONE, CLAIMS_OK)
    # D: manifest 合法 但缺 claims.json → 应拦截
    scenario("D 缺claims声明→拦截", 2, MANIFEST_OK, None)
    # E: manifest 合法 + claims 含假声明(命令未执行) → 应拦截
    scenario("E 声明与真实执行不符→拦截", 2, MANIFEST_OK, CLAIMS_FALSE)
    # F: 未激活（无 ARMED）→ 放行
    scenario("F 未激活→跳过放行", 0, MANIFEST_OK, CLAIMS_OK, armed=False)

    # ---- 闸门 stdin 测试 ----
    # stop_gate: 已激活项目 + verify_session 返回 2 → 输出 decision:block
    shutil.rmtree(proj, ignore_errors=True); os.makedirs(proj); setup_armed(proj)  # 无清单→会拦截
    rc, out = run_gate("stop_gate.py", {"session_id": "TESTSID", "cwd": proj}, proj)
    try:
        block_ok = (json.loads(out).get("decision") == "block")
    except Exception:
        block_ok = False
    results.append(("G stop_gate激活且未过→block", block_ok, rc, "block", out[:120]))
    # stop_gate: 未激活 → 静默放行（无 decision:block）
    shutil.rmtree(proj, ignore_errors=True); os.makedirs(proj)
    rc, out = run_gate("stop_gate.py", {"session_id": "TESTSID", "cwd": proj}, proj)
    pass_ok = ('block' not in out)
    results.append(("H stop_gate未激活→放行", pass_ok, rc, "pass", out[:120]))
    # pretool_gate: 已激活 无 manifest → exit 2 阻断
    shutil.rmtree(proj, ignore_errors=True); os.makedirs(proj); setup_armed(proj)
    rc, out = run_gate("pretool_gate.py", {"tool_name": "Write", "cwd": proj,
                       "tool_input": {"file_path": "x.py"}}, proj)
    results.append(("I pretool_gate无清单→exit2阻断", rc == 2, rc, 2, out[:120]))
    # pretool_gate: 未激活 → exit 0 放行
    shutil.rmtree(proj, ignore_errors=True); os.makedirs(proj)
    rc, out = run_gate("pretool_gate.py", {"tool_name": "Write", "cwd": proj,
                       "tool_input": {"file_path": "x.py"}}, proj)
    results.append(("J pretool_gate未激活→exit0放行", rc == 0, rc, 0, out[:120]))

    shutil.rmtree(tmp, ignore_errors=True)

    print("=== 机械强制 对抗测试 ===")
    n_pass = 0
    for name, ok, rc, exp, out in results:
        mark = "✅" if ok else "❌"
        if ok:
            n_pass += 1
        print(f"  {mark} {name} (rc={rc}, 期望={exp}) {out if not ok else ''}")
    print(f"\n结果：{n_pass}/{len(results)} 通过")
    sys.exit(0 if n_pass == len(results) else 1)


if __name__ == "__main__":
    main()
