# M4 逐项任务标签 · 实现规格（Phase 1 MVP）

> 状态：实现规格（出方案，未写代码）。创建 2026-11-13，承接 feasibility_verdict.md v0.3。
> 裁定（已确认）：Phase 1 只做 M4；M1/M2 留 Phase 2，其真值源用 PostToolUse hook 写结构化记录。
> 目标：覆盖幻觉 #4（部分没做当成全部做完）。机制级 = A 级纯结构硬闸，零外部依赖。

## 1. 机制定义

agent 在交付"已完成"类结论时，必须附带一份**结构化任务清单（task_manifest）**：每个子任务显式标 `done` / `undone`，且"全部完成"主张须枚举全部子项并全 `done`。缺项 / 缺状态 / 谎报全完成 = 闸门拦截（不落盘）。

> **关键诚实边界（务必写进 SKILL.md）**：M4 单独只保证"**清单内部自洽**"——声称全做的，manifest 里确实都标 done；标 undone 的都给了理由。它**不保证"标 done 的真的做了"**（那是 Phase 2 M1/hook 层的事）。因此：
> - M4 对幻觉 #4 是**必要但不充分**：拦得住"列了但没标全 done / 没给理由"，拦不住"根本没把某项列进 manifest"（漏列）。
> - **漏列是最可能的真实失败模式**：想藏起某件没做的事，agent 最简单的做法就是"不把它写进 manifest"——M4 对此完全盲。必须靠 M3 把任务清单外部化到用户指令/plan 才能对照检出。
> - **M4 只闸 manifest（JSON），不闸正文**：agent 可在 JSON 里交干净清单，却在交付的 markdown 正文写"全部完成"——用户读到的是正文。M4 管不到 prose，prose 仍可说谎。须 emit.py 把 manifest 结论渲染进正文并强制正文与 manifest 一致（当前 emit 不校验正文）。
> - manifest 之外的遗漏（agent 故意漏列某项）需配合 **M3 指令锚点**（把任务清单外部化到用户指令 / plan）才能检出 → M4 与 M3 协同，M4 与 M1 互补。

## 2. Schema（复用 emit.py 的 claims JSON 通道）

在现有 claims JSON 顶层新增可选 `task_manifest`：

```json
{
  "task_manifest": {
    "coverage_claim": "all",
    "items": [
      {"id": "t1", "label": "拉取原始报价",     "status": "done",
       "anchor": "instruction#step2"},
      {"id": "t2", "label": "清洗缺失值",       "status": "done",
       "anchor": "instruction#step3"},
      {"id": "t3", "label": "生成汇总表",       "status": "undone",
       "reason": "源数据缺 price 列，已跳过并提示用户"}
    ]
  }
}
```

字段约束：
- `coverage_claim` ∈ `{"all", "partial"}`（必填）。
- `items[].status` ∈ `{"done", "undone"}`（必填；非法枚举 = 硬拦）。
- `items[].id` 必填且唯一（复用 verify_conclusions 的 id 唯一性检查）。
- `coverage_claim == "all"` ⇒ 所有 `items[].status` 必须 == `"done"`，否则硬拦。
- `status == "undone"` ⇒ 必须带 `reason`（否则 W2 阻断，防"悄悄漏做"）。
- `anchor`（可选但推荐）：指向指令/plan 的步骤 id，使遗漏可对照外部清单检出（接 M3）。

## 3. 产出通道（焊死，类比 emit.py）

> **机制层级诚实声明**：本闸默认以**协议级**运行——当且仅当 agent 把产出经 `verify_tasks.py`（或 emit.py 接入分支）通道产出时才生效；agent 若绕开通道直接写文件，闸不触发（emit.py L16-20 已自承此限）。**但机械强制已可行**：WorkBuddy 原生 `Stop`/`PreToolUse` 钩子可硬拦截，配合 `verify_session.py` + `hooks/` 闸门、经 `ai_honest_ctl.py arm` 激活后转为 harness 级强制（见 SKILL.md「机械强制」节）。下文"硬拦"在协议级语境下指"通道内硬拦"。

新增 `verify_tasks.py`（或并入 emit.py 作为预交付闸），硬规则：

| 检查 | 级别 | 触发 |
|---|---|---|
| 缺 `task_manifest` 但产出含"完成/全部/done"类陈述 | W2（提示→可升硬拦） | 声称完成却无清单 |
| `coverage_claim` 非法值 | 硬拦 | 不是 all/partial |
| 某 `item` 缺 `status` | 硬拦 [M4-W2] | 未交代状态 = 偷懒信号 |
| `coverage_claim=all` 但有 `status≠done` | 硬拦 [M4] | 谎报全完成 |
| `status=undone` 但无 `reason` | 硬拦 [M4-W2] | 悄悄漏做 |
| `status` 非法枚举 | 硬拦 [M4] | 如 "Done "/"skip" |
| `id` 重复 | 硬拦（复用既有） | 引用歧义 |

> **阻塞策略（须明确，避免继承 emit.py 的 warn/FAIL 歧义）**：emit.py 实际代码 `verdict=PASS iff n_fail==0 and n_warn==0`（emit.py L305），即**任何 warn 也阻断落盘**，与其注释"W1 提示级不拦截"（emit.py L309）矛盾。M4 须显式定一条：M4-W2（缺状态 / 漏做无理由）**一律硬拦 exit 1**；neg7（声称完成无清单）靠启发式文本扫描、易误报，定为**提示级 W2、不阻断**（或默认不阻断、由 `--strict` 升硬拦）。不得留"既说提示又说硬拦"的模糊。

失败 → **不落盘**，写 `<out>.blocked.md` 附 `[M4*]` 理由，退出码 1；通过 → 落盘并盖"任务完整性"戳。

## 4. 对抗式回归用例（覆盖幻觉 #4）

| 用例 | 输入 | 期望 |
|---|---|---|
| pos1 正例 | 3 项全 done，coverage=all | exit 0 |
| pos2 部分完成诚实 | 2 done + 1 undone(带 reason)，coverage=partial | exit 0 |
| neg1 谎报全完成 | coverage=all 但 t2 status=undone | exit 1 [M4] |
| neg2 缺状态 | t3 无 status 字段 | exit 1 [M4-W2] |
| neg3 漏做无理由 | t2 undone 且无 reason | exit 1 [M4-W2] |
| neg4 非法枚举 | status="Done "（带空格）/ "skip" | exit 1 [M4] |
| neg5 非法 coverage | coverage="mostly" | exit 1 |
| neg6 id 重复 | t1 出现两次 | exit 1 |
| neg7 声称完成无清单 | 产出含"全部完成"但无 task_manifest | 默认 exit 0 [W2 提示]；`--strict` 升 exit 1 |

## 5. 验收标准（用户裁定口径）

给一份含 N 子任务的报告，故意漏标 1 项（或谎称全完成）→ 闸门须 **exit 1 且不落盘**；全标且自洽 → **exit 0**。完整环境 9 用例应 **9/0**（无外部依赖，不跳过）。

> **已实现并跑通（v0.1，2026-11-14）**：`verify_tasks.py` + `tests/run_m4_tests.py` 共 10 用例 **10/0** 通过（neg7 含默认/--strict 两种模式）。另实测漏列盲区：真实 3 子任务只列 2 个进 manifest、正文谎称全完成 → M4 放行（exit 0），印证 §1/§7 的漏列局限——**M4 只查 manifest 内部自洽，看不到未列项**。

## 6. 复用与隔离

- 复用：`emit.py` 的"生成→自校验→FAIL 拒绝落盘"模式；`verify_conclusions.py` 的 `check_claim_ids()`（id 唯一性）。
- 隔离：不动源技能 `ai-data-lineage-guard`；M4 逻辑只在 `AI很诚实/` 内（新文件 `verify_tasks.py` + emit 接入分支）。
- 命名：文件名/函数名带 `task` 前缀，避免与源技能混淆。

## 7. 诚实边界汇总（写进 SKILL.md）

1. M4 只验 manifest 内部自洽，**不验"标 done 的是否真做了"**（需 Phase 2 M1/hook）。
2. manifest 之外的遗漏（agent 漏列某项）M4 检不出 → 须配合 M3 指令锚点把清单外部化。
3. **M4 只闸 manifest（JSON），不闸正文**：交付的 markdown 正文仍可谎称"全部完成"，M4 管不到；须 emit 强制正文与 manifest 一致才闭环。
4. `anchor` 字段是"推荐"非强制：强制则增加接入成本，故默认可选、W2 提示级。
5. 本闸默认**协议级**，绕开通道即失效；机械强制已可经 harness 原生 Stop/PreToolUse 钩子 + `verify_session.py` 实现（opt-in 激活，见 SKILL.md）。
6. 9 用例（实为 10，含 neg7 双模式）已实现并跑通 10/0（tests/run_m4_tests.py）；漏列盲区另以 lim1 实测印证（M4 放行漏列 manifest）。
