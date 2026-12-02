# AI很诚实 · 五机制可行性裁决（v0.4 · 已核验审计日志真实 schema）

> 状态：可行性裁决（已核验）。创建 2026-11-13。
> v0.2 因"harness 暴露执行日志"前提未证实而把 M1/M2 标为"待定/撤回 B 级"——**该前提现已实测证伪**：宿主确实维护独立、防篡改的执行轨迹。v0.3 据此更正。
> v0.4 实测审计日志真实 schema 后**再更正**（关键）：审计日志仅 `file-safety`/`command-safety` 两类、`decision` 恒为 `allowed`、**无 exitCode/stdout/result 字段**、不覆盖 Read/Grep/WebFetch/Skill/Agent 等非文件/命令工具。故"审计日志可证成功执行/exitCode"是**错误**——真值源必须为 PostToolUse hook 捕获的真实 `tool_response`；审计日志仅作 Bash/Write/Edit 的"至少执行过"窄交叉校验。桥接 schema 见 `docs/m1_m2_design.md`（已实现原型 + 对抗式测试跑通）。
> 核验依据（均在本机实测 + 官方文档）：
> ① `~/.workbuddy/audit-log/2026-11-13.jsonl` 为 hash 链审计日志，每条含 `sessionId/toolCallId/commandPreview/decision` 且 `prevHash→hash` 链式防篡改；
> ② 官方 SDK Hook 文档 `PostToolUse` 在 harness 上下文接收真实 `tool_response`（`exitCode/stdout/stderr`）；
> ③ 本机 `~/.workbuddy/hooks/guard.js` 证明 Hook 系统已激活；
> ④ `~/.workbuddy/traces/` 存每会话工具轨迹。

## 0. 结论先行（已核验）

1. **五机制无一落入"推理正确性不可机械标签"硬边界**（成立）。
2. **v0.2 的"M1/M2 待定/B 级撤回"判断错误**：经核验，宿主维护一份**独立、harness 写入、hash 链防篡改**的执行审计日志，并提供 Hook/Mod API 在 harness 上下文捕获真实工具结果。因此 M1/M2 **可做成真硬闸**——前提是验证层消费"harness 拥有的执行轨迹"，而非 agent 自报的承诺日志。
3. 分级更正：
   - **A 级·纯结构闸（零依赖）↔ 可升级为机械强制**：M4 逐项任务标签、M5 归属锚点。v0.4 §0.3 曾误判"真正硬闸门需框架级 pre-delivery hook"——**该判断已被 2026-11-14 实测推翻**：WorkBuddy 原生支持 `Stop` 钩子（`{"decision":"block"}` 强制 agent 继续干活、不让停）与 `PreToolUse` 钩子（退出码 2 硬阻断工具调用）。二者均为 harness 级、agent 无法绕过。**机械强制已可行且已落地原型**：`verify_session.py` + `hooks/stop_gate.py`（交付前闸门）+ `hooks/pretool_gate.py`（写前闸门），opt-in 经 `ai_honest_ctl.py arm` 激活。故 M4/M5 既能协议级运行，也能在宿主激活后转为 harness 级机械强制。
   - **B 级·可行（经 Hook / 审计日志层）**：M1 承诺日志、M2 校验证据纪律。
   - **C 级·仅存在性闸门（抓懒不抓错）**：M3 指令锚点。
4. **MVP 建议（v0.3 更正）**：Phase 1 = M4（纯技能、零基建、今天可做）；Phase 2 = M1/M2（建在 Hook/审计日志层，现已验证可行）。原 design §五"先 S1/S2"可行但需 hook 基建；v0.2"M4-only"过度悲观（错判 harness）；v0.3 取折中。

## 1. 五机制可行性分级表（已核验）

| 机制 | 主张 | 可机械强制？ | 真值来源（已核验） | 可行性级 |
|---|---|---|---|---|
| M1 承诺日志 | 说的=做的 | 可行（需结构化 claim + hook 真值） | **真值源=PostToolUse hook 捕获的真实 `tool_response`（含 exitCode/stdout）**；审计日志仅作 Bash/Write/Edit 的"至少执行过"窄交叉校验（无 exitCode） | B（经 Hook 层；审计日志仅辅助） |
| M2 校验证据纪律 | 状态词须带可独立执行校验 | 可行（真值核验需 hook） | 存在性=纯结构（今天可做）；**真值核验（exitCode 是否 0）必须读 hook 记录**——审计日志无该字段，不能证 | B（经 Hook 层；审计日志仅辅助） |
| M3 指令锚点 | 理解复述+引用原话 | 仅存在性（C 级，已实现+5/0 测试） | 无（正确性需 fresh-context 复核，类 L3） | C |
| M4 逐项任务标签 | 子任务级 done/undone | 协议级可行；**机械强制已落地**（Stop/PreToolUse 闸门，opt-in 激活） | 无（纯 schema 结构校验） | A·协议→可机械强制 |
| M5 归属锚点 | 源 ID↔实际数据一一对应、禁漂移 | 协议级可行（已实现+9/0 测试；机械强制可经同款闸门升级） | 无（复用 L1/L4 坐标锚） | A·协议→可机械强制 |

## 2. 逐机制落地依赖与诚实边界

### M1 承诺日志（B 级·可行，已核验）
- **真值来源（实测存在）**：`~/.workbuddy/audit-log/YYYY-MM-DD.jsonl` 每条含 `toolCallId`/`commandPreview`/`decision`，且 `prevHash→hash` 链式防篡改——这是 harness 写、agent 不可改的独立执行记录。另 `PostToolUse` hook 在 harness 上下文拿到真实 `tool_response`（`exitCode/stdout/stderr`）。
- **机制**：agent 产出**结构化**"承诺日志"(claim) → 验证脚本读 **PostToolUse hook 写的结构化执行记录**(ground truth，含真实 exitCode/stdout) → 对账：claimed done 但记录无匹配执行 / 匹配执行 exitCode≠claim.expect = W2 阻断。审计日志仅作 Bash/Write/Edit 的"至少执行过"窄交叉校验（**无 exitCode，不能证成功**）。
- **⚠️ 已解决（v0.4）**：上述"对账"成立的前提是**承诺日志必须结构化**（含 tool/file/line 等可被脚本与执行记录精确比对的字段）。自然语言承诺（"我修好了 login bug"）无法与记录里的 `Edit auth.py` 关联——只能靠 LLM 语义匹配（概率性、不可作硬闸）。**该结构化 claim schema 已在 `docs/m1_m2_design.md` 设计完成并原型实现 + 对抗式测试跑通**，M1 的"B 级可行"已从"方向可行"升为"桥接已解"。
- **关键架构纠正（v0.2 错处）**：验证的"真值"必须来自 harness 拥有的日志/ hook 捕获，**不能**来自 agent 自写的执行记录（否则自证循环）。v0.2 误以为"脚本读不到宿主历史"→ 错，harness 把历史落盘在了 agent 控制之外的审计日志里。
- **诚实边界**：仅被 hook/审计覆盖的工具可见；内部决策 / 未捕获工具是盲区，须披露。

### M2 校验证据纪律（B 级·可行，已核验）
- **(a) 存在性硬闸**（纯结构，今天可做）：任何"完成/正确/已修复/已验证"陈述必须带 `verification` 字段，否则不通过。
- **(b) 真值核验（v0.4 更正）**：所带 `verification` 的"命令+结果"必须与 **hook 捕获的真实 `tool_response`** 比对——命令是否真执行、**exitCode 是否 0**。**审计日志无 exitCode 字段，不能证 (b)**；AI 写假命令串只能被 hook 记录戳穿（记录里无该执行或 exitCode≠0）。故 (b) 真值源唯一 = hook 记录。
  - **⚠️ 同 M1 的未决问题**：所带 `verification` 的"命令"也必须能被脚本解析并与审计日志精确比对（如含文件/命令特征），否则"假命令串"能否被戳穿取决于比对精度——结构化桥接未设计前，(b) 仍是方向可行。
- **结论**：能硬闸"空口 completed"，**且能核验校验证据真伪**（不再只是纪律闸）。

### M3 指令锚点（C 级）
- 仅存在性：抓"没复述/没引原话"；抓不到"复述了但理解错"（需 fresh-context 复核，类 L3 语义审计）。

### M4 逐项任务标签（A 级）
- 纯结构校验：checklist 每子项必须显式 `done/undone`；"全部完成"须枚举且全 `done`；缺项未标 = W2 阻断。零外部依赖，最干净的 Phase 1 MVP。

### M5 归属锚点（A 级）
- 直接把 data-lineage-guard 的"单元格坐标锚"扩展到结论/动作层：每个主张挂 `anchor_id`，`anchor_id↔实际数据` 一一映射；"A 的源挂到 B 的结论"= 锚点错位 → W2。复用 L1/L4 machinery。

## 3. MVP 推荐（v0.3 更正）

- **原 design §五**"倾向 S1/S2（M1+M2）"：经核验可行，但需配套 Hook/Mod 基建（分发 footprint 略大）。
- **v0.2**"改投 M4-only"：过度悲观，错判了 harness 能力。
- **v0.3 推荐**：
  - **Phase 1 = M4（逐项任务标签）**：纯技能、零基建、今天可焊死产出通道（类比 emit.py），先交付确定性价值，覆盖幻觉 #4。
  - **Phase 2 = M1+M2（承诺日志 + 校验证据纪律）**：建在 Hook / 审计日志层（现已验证可行），覆盖幻觉 #1/#2/#4 的动作层。需随技能分发一个 PostToolUse hook（写结构化执行记录）或约定读审计日志。
  - **M5 已实现并跑通**（复用 L1/L4 范式，`verify_anchors.py` + 9/0 对抗式测试；见 `docs/m5_design.md`）。
  - **M3 已实现并跑通**（C 级存在性闸，`verify_intent.py` + 5/0 对抗式测试；见 `docs/m3_design.md`）。
  - **M3 恒为 C 级**，作为存在性纪律闸常驻，正确性复核交 fresh-context。

## 4. 待用户裁定（已收敛）

1. **MVP Phase 1 是否定为 M4**？（推荐：是，纯技能零风险先交付）
2. **M1/M2 的"真值源"用哪种**：
   - ① PostToolUse hook 写结构化执行记录（推荐，走稳定官方 API）；
   - ② 直接读 harness `audit-log/`（路径/格式未文档化，脆弱，仅作 fallback）。
3. **内部 name/slug**：是否改为 `ai-hen-cheng-shi`（ASCII slug）；SKILL.md frontmatter 如何与源技能区分。
4. **授权开工范围**：MVP（M4）是否现在开始写 schema + 产出通道 + 回归用例？（遵循"默认出方案、改才授权"——本文件为方案，实现需你确认。）

## 5. 与已落地 L4 的对照（避免重复造轮子）

| 已落地（data-lineage-guard） | 本技能对应 | 关系 |
|---|---|---|
| L1 数值对账 / L4 结论链（H1–H4、三桶） | M5 归属锚点是其"结论/动作层"推广 | 复用 |
| emit.py 产出通道（硬闸门焊死） | M4 的产出通道直接复用同一模式 | 复用 |
| L3 语义审计（fresh-context 不重算） | M3 的正确性复核可复用同范式 | 模式复用 |
| `--min-claims/--min-conclusions` 覆盖率门槛 | M4 的"全子项须标"即同类门槛 | 复用 |

## 6. 已核验：宿主执行轨迹能力（v0.2 开放问题已回答）

> v0.2 §6 问"WorkBuddy 是否暴露独立、不可篡改的执行轨迹"——**已实测回答：是。**

- **实测证据**：
  - `~/.workbuddy\audit-log\2026-11-13.jsonl`：每行一条执行审计，含 `sessionId`/`toolCallId`/`commandPreview`/`decision`，且 `prevHash→hash` 链式防篡改（append-only、不可改历史）。
  - `~/.workbuddy\hooks\guard.js`：证明 Hook 系统在本机已激活。
  - `~/.workbuddy\traces\`：每会话工具轨迹存为 `trace_*.jsonl`。
  - 官方 SDK Hook 文档：`PostToolUse` 在 harness 上下文接收真实 `tool_response`（`exitCode/stdout/stderr`），`transcript_path` 亦作为 hook 输入提供。
- **结论**：独立、防篡改的执行真值存在，M1/M2 可行。
- **剩余风险（诚实披露）**：
  - `audit-log` 是 harness 内部 artifact，**路径/格式未文档化**，直接依赖它脆弱；稳定做法走 Hook/Mod API（PostToolUse 写结构化执行记录）。
  - 覆盖率（**v0.4 实测**）：审计日志**仅** `file-safety`(Write/Edit/NotebookEdit) + `command-safety`(Bash) 两类，且 `decision` 恒为 `allowed`、**无 exitCode/stdout/result**。Read/Grep/Glob/WebFetch/WebSearch/Skill/Agent/AskUserQuestion 等**完全无审计条目**。→ 审计日志只能证"Bash/Write/Edit 被允许执行过"，证不了"成功/exit0"，也覆盖不到上述工具。
  - 子代理盲区（**v0.5 实测证实；v0.6 实测消除**）：子代理（Agent 工具派生）跑在独立 sessionId，其工具调用 harness **确实记录**，但落在 `audit-log/spool/audit-spool-*.jsonl` 独立文件、**不聚合进父会话主日志**（v0.5 实测：子代理 `echo HONEST_PROBE_...` 仅见于 spool，主日志行数不变、无匹配）→ 原"按 `exec-<sessionId>.jsonl` 单文件读取"方案对其全盲，"所有 agent 都适用"**曾被证伪**。
    - **v0.6 实测消除（决定性）**：将 `PostToolUse` 记录器 `ai_honest_record.js` **live 注册到 `~/.workbuddy/settings.json`**（全局，matcher 覆盖 Bash/Write/Edit/Read/Grep/Glob/WebFetch/WebSearch/Skill/Agent），派真实 general-purpose 子代理跑 `echo SUBAGENT_HONEST_PROBE_8821_MARKER`，实测结果：
      - 子代理内部 Bash **被 PostToolUse hook 捕获**，真实 `exit=0` 落盘；
      - **该记录写入父会话文件 `exec-<session-id>-...jsonl`**（harness 将子代理工具结果经父会话 hook 管线回传），未丢进独立 session 文件 → 比"目录递归扫描"更彻底，子代理动作直接随父会话聚合；
      - `verify_claims.py` 指向全局 `~/.workbuddy/ai-honest/` 目录递归扫描，成功匹配该子代理 claim 并 PASS。
    - **结论**：子代理盲区在 live hook 下**已实测消除**（至少 general-purpose 子代理 + Bash 工具）。目录递归扫描保留为跨会话聚合兜底。残留：其他子代理类型（Explore/Plan）与 Write/Edit 等工具尚未逐一实测，但机制（子代理结果经父 hook 回传）表明可泛化。
  - 审计日志防篡改靠 hash 链 + harness 持有写权；验证脚本须**只读**该日志，不得与之同路径写。

## 7. 自验状态（v0.6 诚实声明）

> v0.3 时本裁决全部为**自我断言**；截至 v0.6，**五机制均已落地协议级原型 + 对抗式测试真实跑通**（非自证）：
> - M4 `verify_tasks.py` 10/0；M5 `verify_anchors.py` 9/0；M3 `verify_intent.py` 5/0；M1/M2 `verify_claims.py` 9/0 + 子代理聚合 + hook 端到端 smoke；live hook 真宿主试跑 + 子代理端到端实测均通过。
> 故"可行"已从自我断言升为"原型已验证"。剩余诚实缺口（均为已知、已写明，非隐藏）：

1. **机械强制已落地原型（原"架构级剩余项"已推翻）**：五机制此前全是协议级闸；2026-11-14 实测 WorkBuddy 原生 `Stop`/`PreToolUse` 钩子可硬拦截，故机械强制已可行并实现为 opt-in 闸门（`verify_session.py` + `hooks/stop_gate.py` + `hooks/pretool_gate.py`，经 `ai_honest_ctl.py arm` 激活）。**默认协议级运行，宿主显式激活后转为 harness 级机械强制**——agent 无法绕过。闸门逻辑已通过 `tests/test_mechanical.py` 对抗测试 10/10 ×3 轮 + 独立宿主验证。
2. **M4 强形式盲区仍存**：漏列（agent 不把某项写进 manifest）/ 正文说谎，M4 检不出 → 须 M3（外部化清单）+ M1（执行真值）协同。已实测印证（lim1 用例放行漏列）。
3. **M5 外部源仅存在性**：url/file 等无本地内容的源，M5 只做存在性+引用完整性，不做值比对（URL 内容真伪不可机械证）。
4. **M3 只判存在性、阈值为启发式**：零锚定→硬拦；短/泛指令→降级提示；理解错（答非所问但复述了指令）检不出，须 fresh-context 复核（类 L3）。存在误判风险（已写入 m3_design §5）。
5. **子代理泛化已部分实测**：live hook 下 general-purpose + Bash、**Explore + Read/Glob/Grep**、**Plan + Read** 均已实证消除盲区（2026-11-14 实测：两子代理的 Read/Glob/Grep 调用被 PostToolUse hook 捕获并写入**父会话** `exec-<session>.jsonl`；`verify_claims.py` 指向该文件对账，正例 PASS / 反例未读路径 W2 阻断）。Write/Edit 经子代理触发仍**未逐一实测**，但机制（子代理结果经父 hook 管线回传）表明可泛化。
6. **审计日志仅 Bash/Write/Edit 两类、无 exitCode**：M1/M2 真值源唯一 = PostToolUse hook 记录（已实测坐实）；审计日志只作窄交叉校验。
