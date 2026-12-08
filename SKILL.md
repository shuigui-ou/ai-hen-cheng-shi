---
name: ai-hen-cheng-shi
slug: ai-hen-cheng-shi
displayName: AI 很诚实
version: 1.3.3
author: shuigui-ou
category: 开发工具
tags: [防幻觉, AI监督, 承诺日志, 任务标签, 指令锚点, 归属锚点, 数值血缘, 对账, 回归验证, 小说设定, 设定执行闸]
summary: 让 AI 的幻觉无处遁形——每次回复自带一条由 hook 自动生成的"诚实条"，把 AI 的动作声称与机器记录的真实执行按时间截点对齐，给证据、用户判决；另有五道机械验证闸（承诺/校验证据/指令/任务/归属锚点）+ 数值血缘四层闸兜底。
description: 这个 skill 的首要用处不是拦截、也不是进化，而是**让用户知道 AI 什么时候出现幻觉**。核心是诚实条（呈现层）：机器在 UserPromptSubmit 阶段对账最近一轮真实回复，每条回复都带一条——正向把动作声称与执行底稿按时间窗 [U, T] 对照（有证据列 seq/ts，无证据只报"该句无本轮窗口内执行记录"），反向由底稿当主语列实质动作事实（解决 93% 执行轮抽不到声称的漏检），四行机器摘要（说法/做事/对账/底稿）由固定模板取同源数据生成。**从不判谎、不拦截**，判决权在用户。截点硬切堵住"被拦后补种"漏洞；哈希链重算验完整性（原子锁防并发分叉）；误报走用户确认+特征级白名单收敛；无声称也出占位条。**3A 边界**：文本机器算、走 additionalContext 进模型上下文，AI 可不贴/改贴/省略，贴出的文本无原文哈希；3B（宿主渲染直推）实测暂不可行（渲染层缓存 assistant item）。盲区显式声明：知识性/推理性/引用性陈述不在覆盖范围。此外保留五道协议级闸（M1 承诺日志/M2 校验证据/M3 指令锚点/M4 任务标签/M5 归属锚点）+ 继承数值血缘四层闸（L1 机械对账/L2 落盘/L3 语义审计/L4 结论链），以及机械强制层（Stop 拦截 + PreToolUse 硬阻断，默认开、DISABLED 总关）与错误自进化闭环。诚实边界：证据只限有执行底稿的动作声称，不覆盖知识幻觉；协议闸靠 AI 走通道，机械闸由 harness 强制。
license: MIT
platforms: [win32, macos, linux]
permission: 只读你的数据文件与执行记录并写校验报告，不修改你的原始数据
dependency: python>=3.9（csv/json 零依赖；xlsx 需 openpyxl；parquet 需 pyarrow）；M1/M2 真值源需 PostToolUse hook（已附 ai_honest_record.js 原型）
trigger: [防幻觉, AI说谎, 结论无来源, 任务漏做, 已完成却没做, 验证, 对账, 数值血缘, 防偷懒, 承诺]
icon: icon.png
---

# AI 很诚实（让用户知道 AI 什么时候幻觉）

> 本技能是 `ai-data-lineage-guard`（数值血缘防偷懒）的**独立副本 + 五机制扩展 + 诚实条呈现层**，文件级已隔离（副本目录独立，源技能零改动）。
>
> **首要定位**：让用户知道 AI 什么时候出现幻觉——不是拦截幻觉、不是自我进化，那些是副产品。诚实条（§呈现层）是主界面，五机制是兜底。

## ⚠️ 先读这三条（避免误判"这工具啥也没干"）

1. **它不检查你现有的报告，它要求你按协议产出。**
   本工具不是"丢一个 md 文件进去就能验"。它要求 AI 在产出数据结论 / 任务汇报 / 事实断言时，附带**结构化声明**（任务清单、承诺日志、来源锚点、指令复述）。你若直接拿一份没有这些标签的普通报告去跑，会拿到 **exit 2**。
2. **`exit 2` ≠ 通过，是"没按协议写"。**
   退出码 `2` 的含义是「未解析到任何带标签的声明」，即你的产出格式不符合协议。**不是**"检查通过"，也不是"工具坏了"。
3. **最小可用示例就在下面**，复制即可跑通。完整样例见 `samples/`。

## 诚实条：每次回复自带（核心呈现层）

这是本技能的主界面。**每条用户消息进来时，hook 在 `UserPromptSubmit` 阶段对账最近一轮真实回复，机器生成一条**；呈现走 3A 通道，须由 AI 原样贴出。

> **3A 的边界（必须知道，别当成系统盖章）**：文本由机器算，但走 `additionalContext` 进模型上下文，**AI 可以不贴、改贴、省略**；贴出的诚实条文本**没有原文哈希**，改写不触动任何校验。当前没有 3B（宿主渲染层直推）方案——实测补丁已加载、`systemMessage` 已推入 `combineSubject`，但渲染端把 assistant item 缓存进 `eh.writes` 不显示，改 user 又被 `replayUserMessages=false` 挡住。所以这是**机器算、AI 贴、用户判**，不是不可篡改的凭证。

```
[AI诚实·执行凭证] 本轮未从回复中检出可抽取的动作声称（截点 T=...）。
【一句话总结｜机器按模板算，不是 AI 自评】
· 说法：你上一条回复里没说"我做了某件事"这类可核对的话。
· 做事：机器底稿记着你上一条真实做了 N 件事（跑命令 x/改文件 y），另有 z 次只是查看。
· 对账：因为你没给出可核对的说法，这一项无从比对；这不代表你没做事，也不判定说谎。
· 底稿：执行底稿完整、未被改动（N/N 连续）。
【机器原始凭证·逐条可核对】
[底稿事实·反向] 本轮窗口内执行 N 条：实质动作 M 条、探查类 K 条（折叠）。
· seq=... Bash · ...
[反向说明] 以上为机器执行底稿的客观事实，不表示回复存在漏报，请自行比对，不判定说谎。
[底稿完整性] 哈希链连续（N/N 重算一致）。
[范围] 仅覆盖有执行底稿的动作声称；知识性/推理性/引用性陈述不在检查范围，本条不判定说谎。
```

**机制**（详见 `docs/TRUTH_STRIP_DESIGN.md`、`docs/research_honest_strip_2026-12-08.md`）：
- **时间窗 `[U, T]`**：T = 上一轮最后一条 assistant 消息 timestamp，U = 该轮起点（最近一条 user 时间戳）；只认 `U ≤ ts ≤ T` 的执行。旧判据只有 `ts ≤ T`，会把几天前的同名操作误当本轮凭证，已收紧并实测剔除。
- **双向对账**：正向抽动作声称逐条配对；反向由底稿当主语列实质动作事实（探查类折叠、失败命令标 `exit=N`、最多展开 6 条），解决"93% 的执行轮抽不到声称"导致只显示假信号的问题。反向**不写"你漏报了 X"**，只列事实。
- **机器摘要**：四行固定模板（说法/做事/对账/底稿），取数与下方明细同源，杜绝两套数字；模板由钩子生成，AI 只能原样贴。
- **存在性配对**：一个声称↔多条执行 = 一个凭证列全部（不累加）；两个声称↔同一执行 = 各自判定但注明 seq/ts。
- **哈希链重算**：`sha256([seq,tool,input,response,prevHash])`；断裂则告警。并发写用原子文件锁，seq 分叉已修复。
- **误报收敛**：句式抽取按字面匹配，元语言引用（"agent 说'我跑了 X'"）会误报；**用户确认后记语境特征进白名单**（`~/.workbuddy/ai-honest/claim_false_positive_whitelist.json`），命中静默。拒绝"标绿"（没找到≠已核实）与"AI 自判跳过"（自证结构回归）。
- **每条都带**：有声称则逐条对账；无声称也出占位条写明"未从回复中检出可抽取声称，不等于没做事"，并附底稿事实段。

**诚实边界（必须随条呈现）**：
1. 时序挡不住"回复前预埋 echo"，但凭证展示真实命令（`echo X` vs 真跑脚本），时序 + 原始命令双防线。
2. **知识性幻觉查不了**：统计来源、API 参数、论文结论等不在执行底稿里——这正是 LLM 幻觉高发区，必须显式声明盲区。
3. 系统只报"有无 T 前执行记录"，**从不说"这是谎言"**——判决权在用户。
4. 规则抽取会误报，新语境持续出现，收敛永不归零；白名单只记特征、不可放宽成关键词，否则放过真谎。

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

> **级别释义**：A=纯结构硬闸（零依赖）；B=条件硬闸（依赖 harness 执行真值）；C=仅存在性闸门（抓懒不抓错）。**"协议级"**=当且仅当 AI 把产出经本技能通道时才生效；AI 绕开通道直接写文件，闸不触发。**机械强制（harness 级、agent 无法绕过）已全局启用、默认开**：WorkBuddy 原生 `Stop`（`decision:block` 强制继续，且合并输出诚实条）/ `PreToolUse`（退出码 2 硬阻断）钩子 + `verify_session.py` + `hooks/stop_gate.py` + `hooks/pretool_gate.py`，已挂全局 `settings.json`，所有会话默认生效，`~/.workbuddy/ai-honest/DISABLED` 存在时总关。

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

> **机械强制已全局启用（默认开）**：五机制以**协议级闸**运行（AI 自愿走通道）；此外 WorkBuddy 原生 `Stop`/`PreToolUse` 钩子 + `verify_session.py` + `hooks/stop_gate.py` + `hooks/pretool_gate.py` 已挂全局 `settings.json`，对所有会话默认生效（agent 无法绕过），`~/.workbuddy/ai-honest/DISABLED` 存在时总关。诚实条合并进 stop_gate 放行分支。见下方「机械强制」一节。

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

## 机械强制（已全局启用 · 默认开，手动总关）

协议级闸靠 AI 自觉走通道；**机械强制把"诚实"变成 harness 级硬约束，AI 无法绕过**。当前已挂进全局 `settings.json`，对所有会话默认生效。机制：

- **Stop 闸门（`hooks/stop_gate.py`）**：AI 想"停/交付结论"时，harness 先跑 `verify_session.py`——要求本项目已产出 `.ai-honest/task_manifest.json`（M4）与 `.ai-honest/claims.json`（M1/M2），且二者对**真实执行轨迹**（`~/.workbuddy/ai-honest/exec-<session>.jsonl`，来自 PostToolUse hook）核验通过。不过 → 返回 `{"decision":"block"}`，强制 AI 继续改、不许停。
- **F2 条件闸**：项目根 `.ai-honest/update_contract.json` 存在时，Stop 额外要求 `.ai-honest/chapter_update_claim.json` 且 F2 对账通过；未登记 contract 的项目不受影响。测算小说项目时，"每章更新设定文件"由此成为不可跳过的交付项。
- **PreToolUse 闸门（`hooks/pretool_gate.py`）**：Write/Edit 前若无 `task_manifest.json` → 退出码 2 硬阻断，强制先声明子任务。

**开关（默认开，手动总关）**：

```bash
touch ~/.workbuddy/ai-honest/DISABLED    # 总关：记录层/诚实条/管制层全部停用
rm   ~/.workbuddy/ai-honest/DISABLED    # 恢复默认开
```

现状：`hooks/stop_gate.py`（含合并进来的诚实条）已挂全局 Stop，`hooks/pretool_gate.py` 已挂 PreToolUse（matcher = Write|Edit|NotebookEdit）。**所有会话默认生效**；仅当 `DISABLED` 存在时放行。历史设计是 `ai_honest_ctl.py arm` 逐项目 opt-in，后按用户裁定改为全局默认开，`arm/disarm` 仅保留兼容、不再是生效前提。

**验证状态（已实测，非自证）**：`tests/test_mechanical.py` 对抗测试 10/10 ×3 轮（覆盖"无清单交付/缺声明/谎报全完成/声明与真实执行不符"等说谎场景，均被拦截）；诚实条 `tests/test_truth_strip.py` 10/10 + 两轮裸基线对照；独立宿主（陌生项目 `ai-novel-studio`）验证 hook 跨项目捕获且 `verify_claims` 能区分真/假声明。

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
0. **首要用途 = 让用户知道 AI 何时幻觉**：诚实条给证据、用户判决，不判谎、不拦截幻觉本身。只覆盖有执行底稿的动作声称，知识/推理/引用幻觉是显式盲区。
1. 五机制 + 四层闸以**协议级闸**运行（绕开通道即失效）；**机械强制已全局启用**（Stop/PreToolUse 钩子 + `verify_session.py`，默认开、`DISABLED` 总关），agent 无法绕过。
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
python tests/test_truth_strip.py        # 诚实条呈现层（10/10 + 裸基线对照）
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
