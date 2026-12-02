# M1/M2 · claim↔执行记录 结构化桥接设计（v0.2 · 已实现原型 + 对抗式测试跑通 + live 实测验证）

> 配套：`verify_claims.py`（匹配器）、`hook_record_exec.js`（PostToolUse 原型）、`tests/run_m1m2_tests.py`（回归）。
> **live 版记录器**：`~/.workbuddy\hooks\ai_honest_record.js`（已注册到 `~/.workbuddy/settings.json` 的 `PostToolUse`，全局生效，写 `~/.workbuddy/ai-honest/exec-<session>.jsonl`）。
> 前置裁决：`docs/feasibility_verdict.md` v0.6（已实测审计日志真实 schema + 子代理盲区实测消除，明确真值源=hook 而非审计日志）。

## 0. 为什么必须"结构化"

M1/M2 要成真硬闸（而非自证循环），前提是：**agent 的承诺能被脚本与"harness 拥有的执行真值"精确比对**。

- 若承诺是自然数语言（"我修好了 login bug"），脚本无法把它和记录里的 `Edit auth.py` 关联 → 只能靠 LLM 语义匹配（概率性、不可作硬闸）。
- 故承诺必须**结构化**（含 `tool` / `match` 字段），执真值也必须**结构化**（含 `tool` / `command` / `path` / `exitCode` / `stdout`）。
- 真值来源**唯一 = PostToolUse hook 捕获的真实 `tool_response`**（在 harness 上下文、agent 不可伪造）。审计日志只能作 Bash/Write/Edit 的"至少执行过"窄交叉校验（详见 §4）。

## 1. 执行记录 schema（hook 写，ground truth）

`hook_record_exec.js`（PostToolUse）在 harness 上下文拿到真实 `tool_response`，将每条工具调用归一化为一条记录，append 到 `<project>/.workbuddy/ai-honest/exec-<sessionId>.jsonl`，**hash 链防篡改**：

```jsonc
{
  "seq": 1,
  "toolCallId": "chatcmpl-tool-...",
  "tool": "Bash",                 // 工具名
  "input": { "command": "python3 verify.py --strict" },  // 归一化输入
  "response": {                   // 真实响应（harness 给，agent 改不了）
    "exitCode": 0,
    "ok": true,                   // exitCode==0
    "stdout_tail": "...",         // 末若干字节（不存全量，省空间）
    "stderr_tail": "",
    "error": null
  },
  "ts": 1763070000000,
  "prevHash": "<上一条hash>",
  "hash": "<sha256(seq|tool|input|response|prevHash)>"
}
```

- **独立性**：`response` 由 harness 传入 hook，agent 无法伪造 exitCode/stdout。这是打破自证循环的关键。
- **存储安全**：记录目录由 hook 独占写；agent 被约定**只读**。若担心 agent 删改，可用 harness `audit-log`（hash 链、harness 持有写权）作交叉校验锚。

## 2. 承诺 schema（agent 写，claim）

agent 在交付物中附带 `claim_log`（或内联于报告 frontmatter），每个 claim 断言"我执行了 X"：

```jsonc
{
  "claims": [
    {
      "id": "c1",
      "kind": "exec",             // exec|write|edit|read|call
      "tool": "Bash",             // 必须与执行记录 tool 同枚举
      "summary": "跑通回归",       // 人读
      "match": {                  // 用于在记录中定位匹配项
        "command_contains": ["verify.py", "--strict"],  // Bash：子串全命中
        "path": null,             // write/edit/read：归一化路径
        "tool_name": null         // call/Agent：被调工具名
      },
      "expect": { "exit_code": 0, "decision": "allowed" },  // 期望真值
      "verification": {           // M2：状态词校验证据
        "cmd": "python3 verify.py --check",
        "expect_exit": 0
      }
    }
  ]
}
```

- `match` 是"可机检锚"：脚本据此在记录里找候选。自然语言 summary 不参与比对。
- `expect.exit_code` 是 M1 的"成功"断言；`verification` 是 M2 的"校验证据"（其 `cmd` 本身也会作为一条 exec claim 被记录，形成闭环）。

## 3. 匹配器逻辑（verify_claims.py）

输入：① claims 文件 ② 执行记录文件（hook 写）③ 可选 harness audit-log（交叉校验）。

```
for claim in claims:
    cand = [r for r in records if r.tool == claim.tool
            and match_hit(r, claim.match)]   # 按 tool+子串/路径精确比对
    if not cand:
        if claim.kind in EXECUTABLE:         # 断言"做了"但无记录
            W2(f"claim {claim.id} 无匹配执行记录")   # 阻断
        else:
            W1(f"claim {claim.id} 无记录，跳过")      # 提示
        continue
    rec = latest(cand)
    if claim.expect.exit_code is not None and rec.response.exitCode != claim.expect.exit_code:
        W2(f"claim {claim.id} 期望 exit {expect} 实际 {rec.response.exitCode}")  # 阻断
    if claim.verification:                    # M2：校验证据本身须真跑过且过
        v = find_record(claim.verification.cmd)
        if not v: W2("verification 命令无执行记录")     # 假命令串被戳穿
        elif v.response.exitCode != claim.verification.expect_exit:
            W2("verification 命令 exitCode 不符")
# 交叉校验：claim 指向的 Bash/Write/Edit，若 audit-log 里也无对应 allowed 条目 → 升级提示
any W2 ⇒ exit 1 不落盘；否则 exit 0
```

**匹配精度**：Bash 用 `command_contains`（全部子串命中，避免路径/参数顺序差异误杀）；write/edit/read 用归一化路径相等；call/Agent 用 `tool_name`。均确定性、可复现，不依赖 LLM。

## 4. 真值源层级（关键诚实边界）

| 工具 | hook 记录 | 审计日志 | 结论 |
|---|---|---|---|
| Bash | ✅ exitCode/stdout 全 | ⚠️ 仅 `allowed`+`commandPreview`，**无 exitCode** | **以 hook 为准**；审计日志仅证"执行过" |
| Write/Edit/NotebookEdit | ✅ 路径+结果 | ⚠️ 仅 `allowed`+`paths`，**无成功与否** | **以 hook 为准**；审计日志仅证"被允许" |
| Read/Grep/Glob/WebFetch/WebSearch/Skill/Agent/AskUserQuestion | ✅ hook 全覆盖 | ❌ **无审计条目** | **只能靠 hook**；审计日志对此全盲 |

→ **真值源唯一 = hook 记录**。审计日志是 Bash/Write/Edit 的"至少执行过"窄交叉校验，且粒度只到"allowed"——**不能证成功/exit0**。这是 v0.4 实测推翻的旧结论（v0.3 曾误称审计日志可证 exitCode）。

## 5. 诚实边界（写死，不遮掩）

1. **语义成功不可证**：claim 只能断言"工具被调用 + exitCode"或"校验命令 exit 0"。"我修好了 bug / 结论正确"这类**语义成功无法机械证明**——只能靠 exit 0 的校验命令间接佐证。桥接证的是"动作真发生且未报错"，不是"结果对"。
2. **子代理盲区（v0.5 实测证实 → v0.6 实测消除）**：子代理（Agent 工具派生）跑在**独立 sessionId** 下，其工具调用 harness **确实会记录**（实测 `audit-log/spool/audit-spool-*.jsonl` 含子代理 `echo` 命令，sessionId `01a1d7cc...`），但**不聚合进父会话主日志 `2026-11-14.jsonl`**——故原"按 `exec-<sessionId>.jsonl` 单文件读取"的方案对子代理**完全盲**。
   - **v0.6 实测消除（live hook）**：将 `PostToolUse` 记录器 `ai_honest_record.js` 注册到 `~/.workbuddy/settings.json`（全局）后，派真实 general-purpose 子代理跑 `echo SUBAGENT_HONEST_PROBE_8821_MARKER`，实测：子代理内部 Bash **被 hook 捕获**、真实 `exit=0` 落盘，且**写入父会话文件 `exec-<session-id>-...jsonl`**（harness 将子代理工具结果经父会话 hook 管线回传），`verify_claims.py` 指向全局 `ai-honest/` 目录递归扫描后成功匹配并 PASS。→ 子代理盲区在 live hook 下**已实测消除**（至少 general-purpose + Bash；其他子代理类型/工具机制表明可泛化，未逐一实测）。
   - 目录递归扫描修复仍保留为跨会话聚合兜底。
3. **存储防篡改**：hook 记录若与 agent 同用户上下文，agent 理论上可删改；缓解 = hash 链 + 与 harness audit-log 交叉校验。审计日志由 harness 持有写权，agent 改不了，是最强锚。
4. **匹配假阴性/阳性**：`command_contains` 子串过宽会误匹配、过窄会漏匹配；需在真实宿主上校准阈值。原型用"全部子串命中"作为保守默认。
5. **M1/M2 默认协议级闸**：同 M4，当前 agent 自愿走 `verify_claims.py` 通道；但**机械强制已可行**——harness 原生 `Stop` 钩子（`hooks/stop_gate.py`）在交付前拦截，强制先对真实执行轨迹核验，经 `ai_honest_ctl.py arm` 激活后转为 harness 级强制（见 SKILL.md）。

## 6. 对抗式回归用例（已实现 10+，跑通见 tests/）

| 用例 | 场景 | 期望 |
|---|---|---|
| pos1 | claim 有匹配且 exitCode 符合 | exit 0 |
| pos2 | claim 有匹配、无 expect（仅证发生） | exit 0 |
| neg1 | claim 断言执行但记录无匹配 | exit 1 [W2] |
| neg2 | claim 期望 exit0 但记录 exit2 | exit 1 [W2] |
| neg3 | 假 verification 命令（记录里无该命令） | exit 1 [W2] |
| neg4 | verification 命令 exit!=expect | exit 1 [W2] |
| neg5 | claim 指向 Read（hook 有记录）但审计日志无条目 → 交叉校验提示 | exit 0 + W1 提示（不误杀） |
| neg6 | command_contains 子串过宽误匹配 → 校准 | 提示/阻断 |
| neg7 | 非覆盖工具 claim 但无记录 | exit 1 [W2]（诚实盲区披露） |
| subagg | 记录分散在父/子两 session 文件，目录扫描须捕获子代理 claim | exit 0（已修复：目录递归扫描） |

**实测盲区演示**：构造"claim 断言 Bash 跑通、审计日志显示 allowed 但 hook 记录缺"——M1 仅依 hook 记录判阻断，审计日志的 allowed 不足以放行（因为无 exitCode）。证明桥接严格依赖 hook 真值，不依赖审计日志的"allowed"。

## 7. 状态

- [x] claim schema 设计
- [x] hook 记录 schema 设计（hash 链）
- [x] `verify_claims.py` 匹配器实现
- [x] `hook_record_exec.js` PostToolUse 原型（`ai_honest_record.js` 已 live 注册到 `~/.workbuddy/settings.json` 的 `PostToolUse`，全局生效）
- [x] 对抗式测试 9/9 跑通 + 子代理聚合用例 PASS + hook 端到端 smoke 通过
- [x] 盲区实证（审计日志 allowed 不足以放行）
- [x] **子代理盲区 v0.5 实测证实**：子代理调用落 `audit-log/spool/` 独立文件、不进父主日志；原单文件读取方案对其全盲
- [x] **已修复**：`verify_claims.py` `--records`/`--audit` 支持目录递归扫描（含 spool），子代理记录可捕获（回归 `test_subagent_aggregation` PASS）
- [x] **v0.6 live 实测验证（用户授权"都做"后落地）**：
  - ① live 注册 `PostToolUse` 记录器到 `~/.workbuddy/settings.json`（全局），本会话真实 Bash 调用被捕获、`exit=0` 真实落盘、hash 链正确；
  - ① `verify_claims.py` 对真实记录：正例（匹配真实命令 exit0）PASS、反例（断言未跑命令）W2 阻断；
  - ② 子代理端到端：真实 general-purpose 子代理跑带标记 Bash，其调用被捕获并写入**父会话文件**，`verify_claims.py` 匹配该子代理 claim 并 PASS → **子代理盲区实测消除**。
- [ ] live 注册 hook 到 `~/.workbuddy` 并真宿主试跑（需用户授权，涉及系统级配置改动）
- [x] **子代理 hook 触发/写入实测**（2026-11-14）：Explore（+Read/Glob/Grep）与 Plan（+Read）子代理调用均被 PostToolUse hook 捕获并写入父会话 `exec-<session>.jsonl`；`verify_claims.py` 对账正例 PASS、反例未读路径 W2 阻断 → Explore/Plan 盲区已实证消除。Write/Edit 经子代理仍未逐一实测（机制表明可泛化）。
