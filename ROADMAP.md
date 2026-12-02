# AI很诚实 · 项目路线图与任务清单

> 状态：现行。创建 2026-11-13。
> 来源：ai-data-lineage-guard v0.6.1 副本，路径 `<SKILL_DIR>`。

## 隔离声明（重要）

- 本技能是 ai-data-lineage-guard 的**独立副本**，文件级已隔离（副本目录独立，源技能零改动）。
- **上下文隔离建议**：实际开发请在**新开对话/任务**中进行，避免本会话 ai-data-lineage-guard 发布（v0.5.2→v0.6.1）的上下文污染本技能设计决策。
- 本文件与 `docs/` 下设计文档是本技能的持久任务载体，跨会话可读。

## 已完成的地基

- [x] 副本创建（62 文件，robocopy 0 失败）
- [x] 三层血缘框架定义（`docs/design_三层血缘与幻觉映射.md`）
- [x] 五类幻觉 → 抓捕映射（同上）
- [x] 使用场景研究（`docs/usage_scenarios.md`）
- [x] **可行性裁决**（`docs/feasibility_verdict.md` v0.4，**已实测审计日志真实 schema**）：M4/M5=A 级(协议)、M1/M2=B 级(经 **PostToolUse hook** 真值源，审计日志仅作 Bash/Write/Edit 窄交叉校验、无 exitCode)、M3=C 级。v0.4 实测推翻 v0.3"审计日志可证成功/exitCode"旧表述
- [x] **M4 实现规格**（`docs/m4_design.md`）：schema + 产出通道 + 9 个对抗式回归用例 + 诚实边界
- [x] **M4 已落地并跑通**：`verify_tasks.py` + `tests/run_m4_tests.py` 10 用例 10/0；漏列盲区已实测印证
- [x] **裁定锁定**：Phase 1 = M4（纯技能、零基建）；M1/M2 留 Phase 2，真值源 = PostToolUse hook 写结构化记录

## 待办任务（后续阶段）

### 阶段 A：定位与命名
- [ ] 内部 name/slug 是否改为"AI很诚实"相关（slug 需 ASCII，如 `ai-hen-cheng-shi`）
- [ ] 重写 SKILL.md frontmatter + summary，区分于"AI 数据核对"

### 阶段 B：五大机制设计
- [x] 逐项任务标签 M4 → 已完成规格 + 实现 + 10/0（`docs/m4_design.md`、`verify_tasks.py`）
- [x] 归属锚点 M5 → 已完成规格 + 实现 + 9/0（`docs/m5_design.md`、`verify_anchors.py`，复用 L1/L4 范式）
- [x] 指令锚点 M3 → 已完成规格 + 实现 + 5/0（`docs/m3_design.md`、`verify_intent.py`，C 级存在性闸）
- [x] 承诺日志 M1 + 校验证据纪律 M2（Phase 2；**claim↔执行记录结构化桥接 schema 已完成**，`docs/m1_m2_design.md`；`hook_record_exec.js` 原型 + `verify_claims.py` 匹配器 + 9 对抗式用例 9/0 + hook 端到端 smoke + 审计日志盲区实证）

### 阶段 C：实现与闸门
- [x] **选 MVP = M4**（裁定锁定；非原 design §五 的 S1/S2——因 M4 零基建、先交付确定性价值）
- [x] 实现 M4 机制 + 产出通道 `verify_tasks.py`（协议级结构闸，类比 emit.py；10/0 跑通）
- [x] 实现 10 个对抗式回归用例（tests/run_m4_tests.py，覆盖幻觉 #4 + neg7 双模式）
- [x] 全量回归 10/0 通过；真实宿主漏列盲区已实测印证（M4 放行漏列 manifest，符合 §1/§7 诚实边界）
- [x] **Phase 2：M1/M2 的 PostToolUse hook 原型 + 结构化执行记录匹配器已实现**：`hook_record_exec.js`（harness 上下文捕获真实 `tool_response` 写 hash 链记录）、`verify_claims.py`（claim↔记录对账，9 对抗式用例 9/0 + 端到端 smoke 通过 + 审计日志"allowed 不足以免 W2"实证）。
- [x] **v0.6 live 实测验证（用户授权"都做"后落地）**：
  - ① live 注册 `PostToolUse` 记录器 `ai_honest_record.js` 到 `~/.workbuddy/settings.json`（全局，matcher 覆盖 Bash/Write/Edit/Read/Grep/Glob/WebFetch/WebSearch/Skill/Agent）；本会话真实 Bash 被捕获、`exit=0` 真实落盘、hash 链正确；`verify_claims.py` 正例 PASS / 反例 W2 阻断。
  - ② 子代理端到端：真实 general-purpose 子代理跑带标记 Bash，其调用被 hook 捕获并写入**父会话文件**，`verify_claims.py` 匹配该子代理 claim 并 PASS → **子代理盲区实测消除**（feasibility_verdict v0.6 / m1_m2_design v0.2 已同步）。2026-11-14 补充实测 **Explore（+Read/Glob/Grep）与 Plan（+Read）** 子代理：调用同样被 hook 捕获并写入父会话文件、`verify_claims.py` 对真实读路径 PASS / 对未读路径 W2 阻断 → 泛化盲区进一步消除（Write/Edit 经子代理仍待逐一实测）。
  - ⚠️ 副作用：hook 现已全局生效，每次工具调用会向 `~/.workbuddy/ai-honest/exec-<session>.jsonl` 追加记录（永不拦截、仅记录）。如需关闭：从 `settings.json` 的 `hooks.PostToolUse` 移除该条目（备份 `settings.json.bak-20261114-1034`）。
- [x] **M5 归属锚点已实现 + 9/0**（`verify_anchors.py` + `tests/run_m5_tests.py` 9 用例 9/0；复用 L1/L4 provenance + coerce_num 比对；覆盖幻觉 #5：悬空锚/锚点漂移/孤儿源/id 重复/冲突共用全拦）。
- [x] **M3 指令锚点已实现 + 5/0**（`verify_intent.py` + `tests/run_m3_tests.py` 5 用例 5/0；C 级存在性闸：最长公共子串≥6 + 字符 2-gram 重叠率；零锚定硬拦、短/泛指令降级提示）。
- [x] **四机制协议级原型全绿**：M4 10/0、M5 9/0、M3 5/0、M1/M2 9/0 + 子代理聚合 + hook smoke；live hook 真宿主试跑 + 子代理端到端实测通过。

### 阶段 D：发布
- [ ] 升版号、build_dist 扁平包、SkillHub/GitHub 同发（遵守 sync 规矩、独立 slug）

## 不污染 AI防偷懒 的具体做法

- 源技能 ai-data-lineage-guard 不在此项目改动。
- 所有设计/实现只在 `AI很诚实/` 内进行。
- 发布用独立 slug，不与 ai-data-lineage-guard 冲突。
