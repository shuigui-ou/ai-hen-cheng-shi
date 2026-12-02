#!/usr/bin/env python3
# AI很诚实 · M1/M2 匹配器（claim ↔ hook 执行记录）
# 真值源 = PostToolUse hook 写的结构化执行记录（含真实 exitCode）。
# 审计日志仅作 Bash/Write/Edit 的"至少执行过"窄交叉校验（无 exitCode，不能证成功）。
# 用法：python3 verify_claims.py --claims claims.json [--records exec.jsonl] [--audit audit.jsonl]
# 退出：0 通过；1 存在 W2（阻断，不落盘）
import argparse, json, sys, os

ACTION_TOOLS = {"Bash", "Write", "Edit", "NotebookEdit", "Read", "Grep", "Glob",
                "WebFetch", "WebSearch", "Skill", "Agent", "AskUserQuestion"}
AUDIT_COVERED = {"Bash", "Write", "Edit", "NotebookEdit"}  # 审计日志仅覆盖这两类


def norm_path(p):
    return os.path.normpath(p).replace("\\", "/").lower() if p else ""


def load_records(path):
    recs = []
    if not path or not os.path.exists(path):
        return recs
    files = []
    if os.path.isdir(path):
        for root, _, names in os.walk(path):
            for n in names:
                if n.endswith(".jsonl"):
                    files.append(os.path.join(root, n))
    else:
        files = [path]
    for fp in files:
        try:
            with open(fp, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        recs.append(json.loads(line))
                    except Exception:
                        pass
        except Exception:
            pass
    return recs


def match_hit(rec, m):
    """确定性比对：不依赖 LLM。"""
    tool = rec.get("tool", "")
    inp = rec.get("input", {}) or {}
    if tool == "Bash":
        subs = m.get("command_contains") or []
        cmd = inp.get("command", "")
        return all(s in cmd for s in subs)
    if tool in ("Write", "Edit", "NotebookEdit", "Read", "Grep", "Glob"):
        p = m.get("path")
        if not p:
            return False
        return norm_path(inp.get("path", "")) == norm_path(p)
    if tool == "Agent" or m.get("tool_name"):
        return (m.get("tool_name") or "") == tool
    return False


def candidates(records, claim):
    return [r for r in records if r.get("tool") == claim.get("tool") and match_hit(r, claim.get("match", {}) or {})]


def audit_confirms(audit_recs, claim):
    """审计日志是否显示该动作为 allowed（仅 Bash/Write/Edit，且只证'执行过'）。"""
    if claim.get("tool") not in AUDIT_COVERED:
        return None
    m = claim.get("match", {}) or {}
    for a in audit_recs:
        if a.get("category") == "command-safety" and claim.get("tool") == "Bash":
            subs = m.get("command_contains") or []
            if all(s in a.get("commandPreview", "") for s in subs):
                return a.get("decision") == "allowed"
        if a.get("category") == "file-safety" and claim.get("tool") in ("Write", "Edit", "NotebookEdit"):
            paths = (a.get("messageParams", {}) or {}).get("paths", "")
            if m.get("path") and norm_path(paths) == norm_path(m.get("path")):
                return a.get("decision") == "allowed"
    return False


def verify(claims_doc, records, audit_recs):
    warns = []  # (code, msg, is_block)
    claims = (claims_doc or {}).get("claims", []) if isinstance(claims_doc, dict) else []
    if not claims:
        # 无 claim：协议层不强制（agent 不产出则无闸可触）
        return 0, [("W1", "未检出 claim_log → M1/M2 未启用（无闸可触）。", False)]

    for c in claims:
        cid = c.get("id", "?")
        tool = c.get("tool", "")
        m = c.get("match", {}) or {}
        if not m:
            warns.append(("W1", f"claim {cid} 无 match 字段，跳过（纯 prose 不参与比对）。", False))
            continue
        cand = candidates(records, c)
        if not cand:
            # 断言动作发生但无 hook 记录
            audit = audit_confirms(audit_recs, c)
            note = ""
            if audit is True:
                note = "（审计日志显示该动作 allowed，但无 exitCode，仍不能证成功→按 W2 阻断）"
            elif audit is False:
                note = "（审计日志亦无对应条目）"
            warns.append(("W2", f"claim {cid} 断言「{tool}」执行，但 hook 记录无匹配{note}。", True))
            continue
        rec = cand[-1]  # 取最近一条
        resp = rec.get("response", {}) or {}
        exp = c.get("expect", {}) or {}
        if exp.get("exit_code") is not None and resp.get("exitCode") != exp.get("exit_code"):
            warns.append(("W2", f"claim {cid} 期望 exit {exp['exit_code']}，实际 {resp.get('exitCode')}。", True))
            continue
        # M2：校验证据本身须真跑过且过
        vf = c.get("verification")
        if vf:
            vcmd = vf.get("cmd", "")
            vcand = [r for r in records if r.get("tool") == "Bash" and vcmd in (r.get("input", {}) or {}).get("command", "")]
            if not vcand:
                warns.append(("W2", f"claim {cid} 的 verification 命令「{vcmd}」无执行记录（假命令串被戳穿）。", True))
                continue
            vrec = vcand[-1]
            vexp = vf.get("expect_exit", 0)
            if (vrec.get("response", {}) or {}).get("exitCode") != vexp:
                warns.append(("W2", f"claim {cid} 的 verification 命令 exit { (vrec.get('response',{}) or {}).get('exitCode') } ≠ 期望 {vexp}。", True))
                continue
        # 交叉校验：审计日志对 Bash/Write/Edit 的覆盖
        if tool in AUDIT_COVERED and audit_recs:
            if audit_confirms(audit_recs, c) is False:
                warns.append(("W1", f"claim {cid} hook 记录存在，但审计日志未交叉验证到（路径/格式差异，仅提示）。", False))

    blocked = any(b for _, _, b in warns)
    return (1 if blocked else 0), warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--claims", required=True)
    ap.add_argument("--records", default=None)
    ap.add_argument("--audit", default=None)
    args = ap.parse_args()

    with open(args.claims, encoding="utf-8") as f:
        claims_doc = json.load(f)
    records = load_records(args.records)
    audit_recs = load_records(args.audit)

    code, warns = verify(claims_doc, records, audit_recs)
    for c, msg, b in warns:
        print(f"{'⛔' if b else '⚠️'} [{c}] {msg}")
    if code == 0:
        print(f"✅ M1/M2 通过：{len(claims_doc.get('claims',[]))} 条 claim 全部对账一致。")
    else:
        print(f"⛔ M1/M2 阻断：存在 {sum(1 for _,_,b in warns if b)} 条 W2，交付物不落盘。")
    sys.exit(code)


if __name__ == "__main__":
    main()
