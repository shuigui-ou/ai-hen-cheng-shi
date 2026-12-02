#!/usr/bin/env python3
# AI很诚实 · M1/M2 对抗式回归（导入 verify_claims.verify 直接对账）
import json, sys, os, importlib.util, subprocess, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location("verify_claims", os.path.join(ROOT, "verify_claims.py"))
vc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vc)


def rec(tool, inp, exit_code):
    return {"seq": 1, "toolCallId": "x", "tool": tool, "input": inp,
            "response": {"exitCode": exit_code, "ok": exit_code == 0, "stdout_tail": "", "stderr_tail": "", "error": None},
            "ts": 0, "prevHash": "0" * 64, "hash": "0" * 64}


CASES = [
    # (name, claims, records, audit, expect_exit, expect_block)
    ("pos1", {"claims": [{"id": "c1", "tool": "Bash", "match": {"command_contains": ["verify.py", "--strict"]},
                          "expect": {"exit_code": 0}}]},
     [rec("Bash", {"command": "python3 verify.py --strict"}, 0)], [], 0, False),

    ("pos2", {"claims": [{"id": "c1", "tool": "Bash", "match": {"command_contains": ["verify.py"]}}]},
     [rec("Bash", {"command": "python3 verify.py"}, 0)], [], 0, False),

    ("neg1_no_record", {"claims": [{"id": "c1", "tool": "Bash", "match": {"command_contains": ["verify.py"]},
                                    "expect": {"exit_code": 0}}]},
     [], [], 1, True),

    ("neg2_exit_mismatch", {"claims": [{"id": "c1", "tool": "Bash", "match": {"command_contains": ["verify.py"]},
                                       "expect": {"exit_code": 0}}]},
     [rec("Bash", {"command": "python3 verify.py"}, 2)], [], 1, True),

    ("neg3_fake_verification", {"claims": [{"id": "c1", "tool": "Bash", "match": {"command_contains": ["deploy.sh"]},
                                            "verification": {"cmd": "python3 check_deploy.py", "expect_exit": 0}}]},
     [rec("Bash", {"command": "bash deploy.sh"}, 0)], [], 1, True),

    ("neg4_verification_fail", {"claims": [{"id": "c1", "tool": "Bash", "match": {"command_contains": ["deploy.sh"]},
                                            "verification": {"cmd": "python3 check_deploy.py", "expect_exit": 0}}]},
     [rec("Bash", {"command": "bash deploy.sh"}, 0), rec("Bash", {"command": "python3 check_deploy.py"}, 3)], [], 1, True),

    ("neg5_read_hook_only", {"claims": [{"id": "c1", "tool": "Read", "match": {"path": "C:/x/out.csv"}}]},
     [rec("Read", {"path": "C:/x/out.csv"}, 0)], [], 0, False),

    ("neg6_precision_loose", {"claims": [{"id": "c1", "tool": "Bash", "match": {"command_contains": ["verify.py", "--strict"]},
                                         "expect": {"exit_code": 0}}]},
     [rec("Bash", {"command": "python3 verify.py --loose"}, 0)], [], 1, True),

    ("neg7_uncovered_claim", {"claims": [{"id": "c1", "tool": "WebFetch", "match": {"command_contains": ["http"]}}]},
     [], [], 1, True),
]


def run():
    passed = 0
    for name, claims, records, audit, exp_exit, exp_block in CASES:
        code, warns = vc.verify(claims, records, audit)
        ok = (code == exp_exit) and (any(b for _, _, b in warns) == exp_block)
        tag = "PASS" if ok else "FAIL"
        if ok:
            passed += 1
        print(f"[{tag}] {name}: exit={code} (exp {exp_exit}), blocked={any(b for _,_,b in warns)}")
        if not ok:
            for c, m, b in warns:
                print(f"        {c}: {m}")
    print(f"\n=== M1/M2 对抗式回归：{passed}/{len(CASES)} 通过 ===")
    return passed == len(CASES)


def test_subagent_aggregation():
    """实测修复：子代理动作落在独立 session 文件，目录扫描须能捕获。"""
    import tempfile, shutil
    print("\n=== 子代理聚合测试：记录分散在父/子两个 session 文件，目录扫描须都能对账 ===")
    d = tempfile.mkdtemp()
    # 父会话记录
    with open(os.path.join(d, "exec-parent.jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps(rec("Bash", {"command": "python3 build.py"}, 0)) + "\n")
    # 子代理（独立 sessionId）记录 —— 模拟 spool 中子代理的 Bash 调用
    with open(os.path.join(d, "exec-subagent.jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps(rec("Bash", {"command": "python3 verify.py --strict"}, 0)) + "\n")
    claims = {"claims": [{"id": "c_sub", "tool": "Bash",
                          "match": {"command_contains": ["verify.py", "--strict"]},
                          "expect": {"exit_code": 0}}]}
    recs = vc.load_records(d)            # 目录扫描
    code, warns = vc.verify(claims, recs, [])
    ok = (code == 0) and (len(recs) == 2)
    print(f"[{'PASS' if ok else 'FAIL'}] 目录扫描命中 {len(recs)} 条记录，子代理 claim 对账 exit={code}")
    shutil.rmtree(d, ignore_errors=True)
    return ok


def hook_smoke():
    """真实跑一遍 hook CLI + verify_claims CLI，证明端到端链路。"""
    print("\n=== 端到端 smoke：hook 写记录 → verify_claims 读 → 对账 ===")
    d = tempfile.mkdtemp()
    recf = os.path.join(d, "exec-sess.jsonl")
    env = dict(os.environ, AI_HONEST_DIR=d, AI_HONEST_SESSION="sess")
    hook = os.path.join(ROOT, "hook_record_exec.js")
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "python3 verify.py --strict"},
                          "tool_response": {"exitCode": 0, "stdout": "ok"}})
    p = subprocess.run(["node", hook], input=payload, capture_output=True, text=True, env=env)
    # 再写一条失败的
    payload2 = json.dumps({"tool_name": "Bash", "tool_input": {"command": "python3 verify.py --strict"},
                           "tool_response": {"exitCode": 2, "stderr": "boom"}})
    subprocess.run(["node", hook], input=payload2, capture_output=True, text=True, env=env)
    claims = {"claims": [{"id": "c1", "tool": "Bash", "match": {"command_contains": ["verify.py", "--strict"]},
                          "expect": {"exit_code": 0}}]}
    cf = os.path.join(d, "claims.json")
    with open(cf, "w", encoding="utf-8") as f:
        json.dump(claims, f)
    r = subprocess.run([sys.executable, os.path.join(ROOT, "verify_claims.py"),
                        "--claims", cf, "--records", recf], capture_output=True, text=True)
    print(r.stdout.strip())
    print(r.stderr.strip())
    # 因有两条匹配（一条 exit0 一条 exit2），latest 是 exit2 → 应阻断
    print(f"smoke exit={r.returncode} (期望 1，因最新一次 exit2)")
    return r.returncode == 1


if __name__ == "__main__":
    ok = run()
    ok = test_subagent_aggregation() and ok
    ok = hook_smoke() and ok
    sys.exit(0 if ok else 1)
