---
name: ai-hen-cheng-shi
slug: ai-hen-cheng-shi
displayName: AI 很诚实
version: 1.1.0
author: shuigui-ou
category: 开发工具
tags: [防幻觉, AI监督, 承诺日志, 任务标签, 指令锚点, 归属锚点, 数值血缘, 对账, 回归验证, 小说设定, 设定执行闸]
summary: 让 AI 说话/给结论/做事全链防幻觉——五道可机械验证的闸（承诺日志、校验证据、指令锚点、任务标签、归属锚点）+ 继承的数值血缘四层闸，每个断言都能被独立脚本拿真值对账。
description: 用了这个 skill，AI 在「说话、给结论、做事」三条线上都更难糊弄你：① 承诺日志(M1)+校验证据纪律(M2)——它说"跑过了/修好了/验证过"时，必须有结构化的执行记录对账（真值来自 harness 的 PostToolUse hook，AI 改不了），空口 completed 直接拦下；② 指令锚点(M3)——回应必须挂回你的原指令，答非所问却复述指令检不出，但"完全没锚定"能被拦；③ 任务标签(M4)——说"全做完了"时，每个子任务必须显式标 done/undone 且漏做的给理由，谎报全完成直接拦；④ 归属锚点(M5)——带事实值的结论必须挂一个真实存在的来源，A 源数据说成 B（漂移）直接拦。五项机制全部是协议级结构闸（已带对抗式回归 10/0、9/0、5/0、9/0 实测跑通），并继承原数值血缘四层闸（L1 机械对账 / L2 落盘 / L3 语义审计 / L4 结论链）。诚实边界已写明：默认以 agent 自愿走通道的协议级闸运行，但**机械强制已落地为 opt-in 闸门**（harness 原生 Stop/PreToolUse 钩子 + verify_session.py，经 ai_honest_ctl.py arm 激活后 agent 无法绕过）；Explore/Plan + Read/Glob/Grep 子代理盲区已实测消除，Write/Edit 经子代理仍待逐一实测。
license: MIT
pricing: paid
platforms: [win32, macos, linux]
permission: 只读你的数据文件与执行记录并写校验报告，不修改你的原始数据
dependency: python>=3.9（csv/json 零依赖；xlsx 需 openpyxl；parquet 需 pyarrow）；M1/M2 真值源需 PostToolUse hook（已附 ai_honest_record.js 原型）
trigger: [防幻觉, AI说谎, 结论无来源, 任务漏做, 已完成却没做, 验证, 对账, 数值血缘, 防偷懒, 承诺]
icon: icon.png
---

# AI 很诚实（说话 / 给结论 / 做事 全链防幻觉）

> 本技能是 `ai-data-lineage-guard`（数值血缘防偷懒）的**独立副本 + 五机制扩展**，文件级已隔离（副本目录独立，源技能零改动）。

## ⚠️ 先读这三条（避免误判"这工具啥也没干"）

1. **它不检查你现有的报告，它要求你按协议产出。**
   本工具不是"丢一个 md 文件进去就能验"。它要求 AI 在产出数据结论 / 任务汇报 / 事实断言时，附带**结构化声明**（任务清单、承诺日志、来源锚点、指令复述）。你若直接拿一份没有这些标签的普通报告去跑，会拿到 **exit 2**。
2. **`exit 2` ≠ 通过，是"没按协议写"。**
   退出码 `2` 的含义是「未解析到任何带标签的声明」，即你的产出格式不符合协议。**不是**"检查通过"，也不是"工具坏了"。
3. **最小可用示例就在下面**，复制即可跑通。完整样例见 `samples/`。

## 它解决什么（结论先行）

你让 AI 干活，它最后说"全部完成 / 已修复 / 验证通过 / 结论见上"。但：
- 它**可能漏做**某一步却说全做了（幻觉 #4）；
- 它说"跑过脚本验证过"，其实**没跑**（幻觉 #1）；
- 它说"已修复"，却**没有任何可独立复现的校验证据**（幻觉 #2）；
- 它**答非所问**却包装得像是回了你（幻觉 #3）；
- 它把 **A 来源的数据说成 B**，或结论**挂错源**（幻觉 #5）。

这五个问题，靠"读 AI 内心"判断不可行。本技能把它们变成**可机械验证**的：AI 交活时按协议附结构化声明，独立脚本拿**真值**（原始数据 / hook 捕获的真实执行记录 / 指令原文 / 来源登记）逐条对账，对不上 = 拦下、文件不落盘。

| 机制 | 主张 | 捕获什么 | 真值来源 | 级别 | 回归 |
|---|---|---|---|---|---|
| M1 承诺日志 | 说的 = 做的 | "做了 X"但记录无匹配执行 / 匹配执行 exitCode≠期望 | PostToolUse hook 记录（含真实 exitCode） | B·协议 | 9/0 |
| M2 校验证据纪律 | 状态词须带可独立校验的证据 | "已验证"却无 verification 命令 / 该命令 exit≠0 | 同上 | B·协议 | （并入 M1 匹配器） |
| M3 指令锚点 | 理解复述 + 引用原话 | 回应**零锚定**指令原文（答非所问检不出） | 无（存在性启发式） | C·协议 | 5/0 |
| M4 逐项任务标签 | 子任务级 done/undone | 谎报全完成 / 漏做无理由 / 缺状态 | 无（纯 schema 结构校验） | A·协议 | 10/0 |
| M5 归属锚点 | 源 ID ↔ 实际数据一一对应 | 悬空锚 / 锚点漂移(A源说成B) / 孤儿源 / 冲突共用 | 无（复用 L1/L4 坐标锚） | A·协议 | 9/0 |

> **级别释义**：A=纯结构硬闸（零依赖）；B=条件硬闸（依赖 harness 执行真值）；C=仅存在性闸门（抓懒不抓错）。**"协议级"**=当且仅当 AI 把产出经本技能通道时才生效；AI 绕开通道直接写文件，闸不触发。**机械强制（harness 级、agent 无法绕过）已可行且已落地**：WorkBuddy 原生 `Stop`（`decision:block` 强制继续）/ `PreToolUse`（退出码 2 硬阻断）钩子 + `verify_session.py` + `hooks/stop_gate.py` + `hooks/pretool_gate.py`，opt-in 经 `ai_honest_ctl.py arm` 激活。默认协议级运行，宿主激活后转机械强制。

## 最小可用示例（复制即跑）

**第 1 步：让 AI 产出结构化结果。** 例如任务汇报，产出 `delivery.json`：

```json
{
  "task_manifest": {
    "coverage_claim": "all",
    "items": [
      {"id": "t1", "label": "拉取原始报价", "status": "done"},
      {"id": "t2", "label": "清洗缺失值",   "status": "done"},
      {"id": "t3", "label": "生成汇总表",   "status": "done"}
    ]
  },
  "claims": [
    {"id": "c1", "value": "19.80", "anchor": "s1"},
    {"id": "c2", "value": "20.10", "anchor": "s2"}
  ],
  "sources": [
    {"id": "s1", "kind": "data_cell", "descriptor": "报价表.csv 行3列price", "expected_value": "19.80"},
    {"id": "s2", "kind": "data_cell", "descriptor": "报价表.csv 行4列price", "expected_value": "20.10"}
  ],
  "coverage_claim": "all"
}
```

**第 2 步：分别过五道闸**（每道独立，任意一道 FAIL → exit 1 不落盘）：

```bash
python verify_tasks.py    --claims delivery.json                 # M4 任务标签
python verify_anchors.py  --claims delivery.json                 # M5 归属锚点
python verify_claims.py   --claims delivery.json \
                          --records ~/.workbuddy/ai-honest/      # M1/M2 承诺↔执行记录
python verify_intent.py   --instruction instr.txt --response resp.txt  # M3 指令锚点
```

- 全部 PASS → exit 0，交付物可落盘。
- 任一 FAIL → exit 1，写 `*.blocked.md` 隔离报告，不落盘。

---

## M4 逐项任务标签（A·协议）

agent 交付"已完成"类结论时，必须附 `task_manifest`：每个子任务显式 `done`/`undone`，"全部完成"须枚举全部子项并全 `done`。

**Schema**（claims JSON 顶层 `task_manifest`）：

```json
{"task_manifest": {
  "coverage_claim": "all",
  "items": [
    {"id": "t1", "label": "拉取原始报价", "status": "done", "anchor": "instruction#step2"},
    {"id": "t3", "label": "生成汇总表", "status": "undone", "reason": "源数据缺 price 列，已跳过并提示用户"}
  ]
}}
```

**硬规则**（`verify_tasks.py`）：

| 检查 | 级别 |
|---|---|
| `coverage_claim` 非法值（非 all/partial） | 硬拦 |
| 某 `item` 缺 `status` | 硬拦 [M4-W2] |
| `coverage_claim=all` 但有 `status≠done` | 硬拦 [M4]（谎报全完成） |
| `status=undone` 但无 `reason` | 硬拦 [M4-W2]（悄悄漏做） |
| `status` 非法枚举（如 "Done "） | 硬拦 [M4] |
| `id` 重复 | 硬拦 |
| 声称完成却无 manifest（正文启发式扫描） | 默认 W2 提示；`--strict` 升硬拦 |

```bash
python verify_tasks.py --claims delivery.json [--prose 正文.md] [--strict] [--out 交付.md]
```

**诚实边界（务必看）**：M4 只保证"清单内部自洽"——标 done 的确实都标了 done，漏做的给了理由。它**不保证"标 done 的真的做了"**（那是 M1/hook 层的事）；更**拦不住"根本没把某项列进 manifest"的漏列**（agent 最省事的做法就是不写进去）。漏列需配合 M3（把清单外部化到指令）才能对照检出。M4 只闸 JSON manifest，管不到交付正文里的谎话。

## M1 承诺日志 + M2 校验证据纪律（B·协议）

agent 说"跑过了 / 修好了 / 验证过"时，必须附**结构化承诺**（claim），由 `verify_claims.py` 拿 **PostToolUse hook 捕获的真实执行记录**对账——AI 改不了 exitCode/stdout，打破自证循环。

**真值源（关键）**：必须是 PostToolUse hook 写的结构化记录（含真实 `exitCode`）。harness 审计日志（`~/.workbuddy/audit-log/`）**只**覆盖 Bash/Write/Edit 且只有 `allowed`、**无 exitCode**，不能证"成功"，仅作窄交叉校验。

**承诺 Schema**（claims 顶层 `claims[]`）：

```json
{"claims": [{
  "id": "c1", "tool": "Bash",
  "match": {"command_contains": ["verify.py", "--strict"]},
  "expect": {"exit_code": 0},
  "verification": {"cmd": "python3 check_deploy.py", "expect_exit": 0}
}]}
```

**匹配逻辑**：按 `tool` + `command_contains` 子串 / 归一化路径在记录里定位；最新匹配记录 exitCode≠`expect` → W2 阻断；`verification` 命令无记录或 exit≠期望 → W2 阻断（假命令串被戳穿）。

```bash
python verify_claims.py --claims delivery.json --records ~/.workbuddy/ai-honest/ [--audit ~/.workbuddy/audit-log/]
```

**诚实边界**：只能证"动作真发生且未报错"，**证不了"结果对/bug 真修好"**（那需 exit 0 的校验命令间接佐证）。Read/Grep/WebFetch/Skill/Agent 等工具审计日志全盲，只能靠 hook。

## M3 指令锚点（C·协议）

agent 回应一条明确指令时，产出必须**锚定回该指令**（含 ≥6 字原文片段或足够比例关键 token）。

```bash
python verify_intent.py --instruction instr.txt --response resp.txt [--min-span 6] [--min-overlap 0.25]
```

- 指令过短/过泛（无可锚内容）→ W1 提示，exit 0（不误拦）。
- 含 ≥6 字原文片段 → 通过。
- 关键 token 重叠率 ≥ 阈值 → W1 弱锚定提示，exit 0。
- 指令特异但回应**零锚定** → 硬拦 [M3-W2]，exit 1。

**诚实边界**：M3 只判"是否锚定指令"，**绝不判"是否理解正确"**——一个回应可以完美复述指令却完全答非所问，M3 检不出。理解正确性须交 fresh-context 复核（类 L3）。阈值是可调启发式。

## M5 归属锚点（A·协议）

带事实值的结论必须挂一个 `anchor`，指向 `sources` 注册表中**真实存在**的来源；`anchor ↔ 实际数据` 必须一一对应、禁漂移。

```json
{"sources": [
   {"id": "s1", "kind": "data_cell", "descriptor": "报价表.csv 行3列price", "expected_value": "19.80"},
   {"id": "u1", "kind": "url", "descriptor": "https://example.com/report", "expected_value": null}
 ],
 "claims": [{"id": "c1", "value": "19.80", "anchor": "s1"}],
 "coverage_claim": "all"}
```

**硬规则**（`verify_anchors.py`）：

| 检查 | 级别 |
|---|---|
| `anchor` 引用不存在的 source id | 硬拦 [M5-W2]（伪造/悬空来源） |
| `sources[].id` 重复 | 硬拦 |
| claim `value` 与 `sources[anchor].expected_value` 不一致 | 硬拦 [M5-W2]（**锚点漂移：A 源说成 B**） |
| 同一锚被 ≥2 条 claim 引用但值冲突 | 硬拦 [M5-W2] |
| `coverage=all` 但有 source 无人引用（孤儿源） | 硬拦 [M5-W2] |
| `kind` 非法枚举 | 硬拦 |
| 断言事实值但无 `anchor` | 默认 W1 提示；`--strict` 升硬拦 |

```bash
python verify_anchors.py --claims delivery.json [--strict] [--out 交付.md]
```

**诚实边界**：只验"结论↔所引源 映射诚实"，**不验"源本身真伪"**（URL 内容不可机械证），也**不验"结论推理正确"**。外部源（`expected_value=null`）仅做存在性 + 引用完整性，不值比对。

## 真值源：PostToolUse hook（M1/M2 必装）

已附原型 `hook_record_exec.js`（与本技能副本内的 `ai_honest_record.js` 同构）。它在 harness 上下文捕获真实 `tool_response`，归一化为一条记录 append 到 `~/.workbuddy/ai-honest/exec-<session>.jsonl`（hash 链防篡改），**永不拦截**（exit 0）。

注册（系统级改动，需用户授权；当前已 live 注册到 `~/.workbuddy/settings.json` 的 `PostToolUse`，matcher 覆盖 Bash/Write/Edit/Read/Grep/Glob/WebFetch/WebSearch/Skill/Agent）：

```
PostToolUse → node ai_honest_record.js
```

`verify_claims.py --records ~/.workbuddy/ai-honest/` 递归扫描整目录（含子代理独立 session 文件），即可聚合对账。

> **机械强制已落地原型（opt-in）**：五机制默认以**协议级闸**运行（AI 自愿走通道）。但 harness 级机械强制**已可行并实测落地**——WorkBuddy 原生 `Stop`/`PreToolUse` 钩子可硬拦截，配合 `verify_session.py` + `hooks/stop_gate.py` + `hooks/pretool_gate.py`，经 `ai_honest_ctl.py arm` 激活后转为 harness 级强制（agent 无法绕过）。见下方「机械强制（收费级核心）」一节。

---

## 小说版（F1 设定执行闸 · profile）

> 小说写作不是通用版 M1–M5 的适用范围（通用版面向数值与动作真值）。小说版是本技能内的**可选 profile**，不拆新 skill、不改 M1–M5 判定。

**它解决什么**：AI 写小说时的四类失败——遗忘设定（人名前后不一）、静默跳过（必含物没写）、主动违背（禁词/禁设定出现）、谎报遵守（声明全遵守但正文不符）。

**三份输入**：

| 文件 | 角色 | 落盘时机 |
|---|---|---|
| `story_bible.json` | 设定注册表（用户侧真值源） | 写作前 |
| `chapter_claim.json` | AI 交章时逐条声明执行状态 + 正文证据 | 交章时 |
| `chapter.md` | 被核对的正文 | 交章时 |

**设定分两级**：

- **hard**（机械可验）：`forbidden`（禁词不得出现）、`required`（必含词必须出现）、`canonical_name`（专名变体不得出现）、`numeric`（含 context 句中数字须等于设定值）。
- **soft**（性格/动机/文风）：只验"是否逐条声明 + 证据是否真实存在于正文"，**不验执行正确性**——需 fresh-context 复核。

```bash
python verify_settings.py \
  --bible novel/samples/story_bible.json \
  --claim novel/samples/chapter_claim.json \
  --prose novel/samples/chapter.md
# 0=通过（或仅 W1）/ 1=硬拦 / 2=未解析到协议声明 / 3=输入不合法
```

**规则表**（F1-1～F1-14）：覆盖漏声明、悬空 id、id 重复、非法枚举、无理由跳过、硬设定被违背、禁词出现、必含词缺失、专名变体、数值冲突、缺证据、伪造证据（evidence 非正文字面子串）。完整表见 `novel/docs/F1_DESIGN.md`。

**诚实边界（务必看）**：

1. F1 只核三件事：声明与注册表自洽、正文是否含/不含指定字面串、证据是否真实存在于正文。**不判断文学质量、情节逻辑、人物动机成立与否**。
2. `soft` 设定的证据句存在 ≠ 性格被正确刻画；这一步要 fresh-context 复核。
3. `numeric` 只识别阿拉伯数字；含 context 句中若有多个数字且包含设定值则整句放行（降误报的取舍，可能漏检）。
4. 字面串匹配可被同义改写绕过；F1 抓的是"抄错名字/踩禁词/忘写必含物"，抓不住"意思违背但字面没踩词"。
5. 默认协议级：AI 不产出 `chapter_claim.json` 就不触发。

**回归**：`python tests/run_novel_tests.py`（20 用例 20/0）。

### F2 设定更新证据闸（"每章后更新设定"）

**问题**：F1 核正文是否遵守设定，但不核"设定文件本身有没有被更新"。AI 声称"已更新世界观/大纲/人物卡/物品卡"却没做，F1 放行。

**依据**：沿用 M1/M2 既定逻辑——AI 声称做了什么要有证据，没证据就拦。F2 把"更新设定文件"从 AI 自愿声明的动作升级为**交章必填项**：

| 文件 | 角色 |
|---|---|
| `update_contract.json` | 用户侧契约：本章必更的设定文件清单 + 可选时间窗 |
| `chapter_update_claim.json` | AI 交章声明：每个必更项的工具/路径/期望退出码 |
| hook 执行记录 | 真值源：真实 Write/Edit 的 tool/path/exitCode/ts（agent 改不了） |

```bash
python verify_setting_updates.py --contract update_contract.json \
  --claim chapter_update_claim.json --records ~/.workbuddy/ai-honest/exec-<session>.jsonl
```

**硬拦**：漏声明必更项 [F2-1]、声称更新但 hook 无匹配记录 [F2-5]、更新动作 exit≠0 [F2-6]、路径漂移 [F2-7]、章节不一致 [F2-8]。时间窗可防跨章复用旧证据。

**诚实边界**：F2 只证"对该路径确实做过一次 Write/Edit 且未报错"，**不证文件内容真的更新对了**；内容正确性需 fresh-context 复核。contract 必须由用户侧落盘只读，否则 AI 改时间窗就能放宽证据。默认协议级；要"一直不做也拦住"须接机械强制（下方）。

**回归**：`python tests/run_novel_update_tests.py`（12 用例 12/0）。规格见 `novel/docs/F2_DESIGN.md`。

---

## 机械强制（收费级核心 · opt-in 闸门）

协议级闸靠 AI 自觉走通道；**机械强制把"诚实"变成 harness 级硬约束，AI 无法绕过**。机制：

- **Stop 闸门（`hooks/stop_gate.py`）**：AI 想"停/交付结论"时，harness 先跑 `verify_session.py`——要求本项目已产出 `.ai-honest/task_manifest.json`（M4）与 `.ai-honest/claims.json`（M1/M2），且二者对**真实执行轨迹**（`~/.workbuddy/ai-honest/exec-<session>.jsonl`，来自 PostToolUse hook）核验通过。不过 → 返回 `{"decision":"block"}`，强制 AI 继续改、不许停。
- **F2 条件闸**：项目根 `.ai-honest/update_contract.json` 存在时，Stop 额外要求 `.ai-honest/chapter_update_claim.json` 且 F2 对账通过；未登记 contract 的项目不受影响。测算小说项目时，"每章更新设定文件"由此成为不可跳过的交付项。
- **PreToolUse 闸门（`hooks/pretool_gate.py`）**：Write/Edit 前若无 `task_manifest.json` → 退出码 2 硬阻断，强制先声明子任务。

**激活 / 解除（非干扰设计：默认不强制，仅激活项目生效）**：

```bash
python3 ai_honest_ctl.py arm      # 在项目根创建 .ai-honest/ARMED，本项目的 Stop/PreToolUse 闸门生效
python3 ai_honest_ctl.py disarm   # 解除
```

然后把两个闸门挂到 harness（用户级或项目级 `settings.json`，matcher 见 `hooks/settings.snippet.json`）。**未激活的项目一律放行**——不破坏宿主主流程。

**验证状态（已实测，非自证）**：`tests/test_mechanical.py` 对抗测试 10/10 ×3 轮（覆盖"无清单交付/缺声明/谎报全完成/声明与真实执行不符"等说谎场景，均被拦截）；独立宿主（陌生项目 `某第三方宿主项目`）验证 hook 跨项目捕获且 `verify_claims` 能区分真/假声明。

## 继承的数值血缘四层闸（原 ai-data-lineage-guard，直接可用）

本副本完整保留原技能的四层闸，对**结构化数值产出**有效：

- **L1 机械对账**（硬拦）`verify_lineage.py`：每个数字声明"来自哪行哪列/哪种计算"，脚本拿原始数据逐条核对；值≠源单元格 / 派生重算不符 / 凭记忆编数 / 来源缺失 一律拦。
- **L2 落盘闸门**（硬拦）`emit.py`：唯一被认可的产出通道，内部 生成→自校验→FAIL 拒绝落盘。
- **L3 语义审计**（提示级）`audit_semantic.py`：锚「单元格 ↔ 语义实体」，由 fresh-context 独立实例按六清单出线索（单位/窗口/指代/身份/措辞/跳跃），退出码恒 0 不拦交付。
- **L4 结论链**（分级）`verify_conclusions.py`：结论须绑定已核验数字；悬空引用 / 数值抄错 / 阈值矛盾 / 方向矛盾 硬拦；因果·建议·预测类强制 `manual`。

详见原技能文档（本目录 `README.md` / `docs/` 内血缘相关章节）。M5 复用 L1/L4 的坐标锚 machinery；M4 复用 emit 的"生成→自校验→拒绝落盘"模式。

## 适用范围与诚实边界（汇总）

**适用**：结构化数值产出核对（统计/汇总/报表）；任务汇报的动作层对账；带事实断言的报告/文档的归属与指令锚定；**小说写作中的硬设定执行核对（F1 小说版 profile：禁词/必含词/专名/数值）**。
**不适用**：自由文本/散文的**质量与文学性**校验（M3 仅抓零锚定，不抓理解错）；小说软设定（性格/动机/文风）的执行正确性；代码正确性验证；非数值类内容；推理"正确性"本身（只能交 fresh-context 复核）。

**统一诚实边界**：
1. 五机制 + 四层闸默认以**协议级闸**运行（绕开通道即失效）；但**机械强制已可行并落地为 opt-in 闸门**（Stop/PreToolUse 钩子 + `verify_session.py`），宿主 `ai_honest_ctl.py arm` 激活后转 harness 级强制、agent 无法绕过。未激活时退化为协议级。
2. M1/M2 真值源唯一 = PostToolUse hook 记录；审计日志仅 Bash/Write/Edit 窄交叉校验、无 exitCode。
3. M4 拦不住"漏列"（不写进 manifest 的项）；M3 拦不住"答非所问却复述"；M5 拦不住"源本身为假/推理错"。
4. **子代理泛化已部分实测**：live hook 下 general-purpose + Bash、Explore + Read/Glob/Grep、Plan + Read 均已实证消除盲区（2026-11-14）；Write/Edit 经子代理触发仍**未逐一实测**，但机制（子代理结果经父 hook 回传）表明可泛化。
5. 本技能只验证过有限真实任务 + 对抗式样本，**发布不等于验证充分**；它不是万能质检。

## 回归自测（一条命令跑完全部用例）

```bash
python tests/run_all.py              # 数值血缘四层闸（30 用例）
python tests/run_m4_tests.py         # M4（10 用例 10/0）
python tests/run_m5_tests.py         # M5（9 用例 9/0）
python tests/run_m3_tests.py         # M3（5 用例 5/0）
python tests/run_m1m2_tests.py       # M1/M2（9/0 + 子代理聚合 + hook 端到端 smoke）
python tests/run_novel_tests.py      # F1 小说版设定执行闸（20/0）
python tests/run_novel_update_tests.py  # F2 设定更新证据闸（12/0）
```

跳过必须显式计数（依赖/二进制样本缺失时逐条打印，不静默充数）。

## 退出码语义（供 hook / CI 直接消费）

| 码 | 含义 |
|---|---|
| 0 | PASS：全部命中 / 锚定 / 自洽，交付文件可落盘 |
| 1 | FAIL：有错位或无法验证 / W2 阻断 → **不落盘**，写 `.blocked.md` |
| 2 | 未解析到任何带标签的声明（产出格式不对） |
| 3 | 原始数据无法加载 / 依赖缺失（含 xlsx 公式无缓存值、parquet 缺 pyarrow） |

源数据或依赖有问题时**显式报错、干净提示、绝不假 PASS**（已覆盖 `FileNotFoundError` / `ImportError` / `ValueError`，不吐裸 traceback）。

## 隔离与复用声明

- 源技能 `ai-data-lineage-guard` 不在此项目改动；所有 M1–M5 设计/实现只在 `AI很诚实/` 内进行。
- 发布用独立 slug `ai-hen-cheng-shi`，不与源技能冲突。
- 图标 `icon.png` 单独上传，不进 zip（上传接口禁止二进制）。

---

## 自进化：把错误积累用起来（不是放着）

本技能内置 `evolution/` 自进化闭环——不止收集错误，更把积累**变成 agent 动手前的前置护栏**，持续改进行为。

| 脚本 | 作用 |
|---|---|
| `evolution/evolve_collect.py` | 扫描 `~/.workbuddy/ai-honest/exec-*.jsonl` 全部会话，抽错误信号 → `collected_errors.jsonl` + `ERROR_REPORT.md` |
| `evolution/evolve_kb.py` | 归类生成 `ERROR_KB.md`（报告：按会话/类型分布、通用修复、跨项目主题） |
| `evolution/evolve_lessons.py` | **把积累提炼为 `LESSONS.md`（护栏）**——agent 在动手前按类别做前置检查 |

**agent 应用纪律（强制，不是可选）**：执行以下操作前，先读 `evolution/LESSONS.md` 对应类别并执行其前置检查——
- 跑 Bash 命令前（exit_nonzero / traceback / syntax / network / auth 护栏）
- Read / 访问文件前（not_found 护栏）
- 写入文件前（permission 护栏）
- 编辑含 `error` 字段的 JSON 前（generic_error 护栏，避免被关键词误伤）
- 调用在线 / 共享资源前（network 护栏）

**驱动方式**：自动化（每小时，周一至周六 9:00–20:00）持续运行 collect→kb→lessons，自动更新 `LESSONS.md`。同一错误跨 ≥2 会话复发时，护栏自动强化，并在运行结果中显式提示；项目级根因标注「待授权」，**默认不擅自改动你的其他项目代码**。
