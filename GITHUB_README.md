# AI 很诚实（ai-hen-cheng-shi）

> **用了这个 skill，AI 在说话、给结论、做事三条线上都更难糊弄你。**

它把五类高频幻觉变成可机械验证的：AI 交活时按协议附结构化声明，独立脚本拿**真值**（原始数据 / hook 捕获的真实执行记录 / 指令原文 / 来源登记）逐条对账，对不上就拦下、文件不落盘。

---

## 解决什么问题

你让 AI 干活，它最后说"全部完成 / 已修复 / 验证通过 / 结论见上"。但你可能不知道：它漏做了一步却说全做了、说"跑过脚本验证过"其实没跑、把 A 来源的数据说成 B。

这个 skill 不靠"读 AI 内心"判断，而是把问题变成**可机械验证**的：

> AI 附结构化声明（任务清单 / 承诺日志 / 来源锚点 / 指令复述）→ 脚本拿真值对账 → 对不上 = 拦下。

这是**消费者视角验证**——不依赖 AI 自证，用独立脚本拿真值对账。

## 五道防幻觉闸 + 四层数值血缘闸

| 机制 | 抓什么 | 级别 | 真值来源 |
|---|---|---|---|
| M1 承诺日志 | "做了 X"但记录无匹配 / 匹配执行 exitCode≠期望 | 硬拦 | PostToolUse hook 记录 |
| M2 校验证据纪律 | "已验证"却无 verification 命令 / 该命令 exit≠0 | 硬拦 | 同上 |
| M3 指令锚点 | 回应**零锚定**指令原文（答非所问检不出） | C 级存在性闸 | 无（启发式） |
| M4 逐项任务标签 | 谎报全完成 / 漏做无理由 / 缺状态 | 硬拦 | 纯 schema 结构校验 |
| M5 归属锚点 | 悬空锚 / 锚点漂移(A源说成B) / 孤儿源 | 硬拦 | 复用 L1/L4 坐标锚 |
| L1–L4 | 数值血缘四层（机械对账 / 落盘 / 语义审计 / 结论链） | 硬拦 + 提示 | 原始数据 / fresh-context |

## 快速上手

```bash
# 1. 让 AI 按协议产出结构化结果（每个断言带出处 / 任务带状态 / 承诺带证据）
# 2. 逐道过闸（任一 FAIL → exit 1 不落盘）
python verify_tasks.py   --claims delivery.json
python verify_anchors.py --claims delivery.json
python verify_claims.py  --claims delivery.json --records ~/.workbuddy/ai-honest/
python verify_intent.py  --instruction instr.txt --response resp.txt
```

## ⚠️ 最容易踩的坑

**它不检查你现有的报告，它要求你按协议产出。**
直接丢一份没有标签的普通报告进去，会拿到 `exit 2` —— 那是「**没按协议写**」，**不是**「检查通过」，也不是「工具坏了」。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | 通过 |
| 1 | 有错位/无法验证 → 不落盘，写 `.blocked.md` |
| 2 | **未按协议写**（未解析到带标签的声明） |
| 3 | 源数据无法加载 / 依赖缺失 |

## 数据源与算子

- **源**：`.csv` / `.json`（零依赖，纯标准库）、`.xlsx` / `.xlsm`（需 `openpyxl`，只读；公式无缓存值**显式报错**，绝不假 PASS）、`.parquet`（需 `pyarrow`）
- **算子**：`sum` / `mean` / `count` / `min` / `max` / `countrows` / `nulls` / `countdistinct`
- **rows**：连续区间 `"1-100"`、离散行集 `[1,4,6,11]`、全量
- **字符串身份**：`source` 指向文本列时自动逐字符比对 → 「实体名错位」也能机械抓

## 适用范围与诚实边界

**适用**：结构化数值产出核对；任务汇报的动作层对账；带事实断言的归属/指令锚定。
**不适用**：自由文本质量校验、代码正确性验证、推理"正确性"本身。

- 五机制 + 四层闸默认以**协议级闸**运行——AI 自愿走通道才生效，绕开通道即失效；**机械强制已可行并落地为 opt-in 闸门**（harness 原生 `Stop`/`PreToolUse` 钩子 + `verify_session.py`，经 `ai_honest_ctl.py arm` 激活后转 harness 级强制）。详见 SKILL.md「机械强制」节。
- M4 拦不住"漏列"；M3 拦不住"答非所问却复述"；M5 拦不住"源本身为假/推理错"。
- 只在**有限真实任务 + 对抗式样本**上验证过，**发布不等于验证充分**。

## 安装

- **SkillHub**：`skillhub install ai-hen-cheng-shi --namespace <your-namespace>`
- **本仓库**：直接下载 `ai-hen-cheng-shi.zip` 解压即用，或 clone 后运行 `python verify_*.py ...`
- **依赖**：Python ≥ 3.9（csv/json 零依赖；xlsx 需 `openpyxl`；parquet 需 `pyarrow`）；M1/M2 真值源需 PostToolUse hook（`ai_honest_record.js`，已附）

## 目录

```
SKILL.md                  完整协议
docs/                     各机制设计规格与可行性裁决
verify_tasks.py           M4 任务标签闸
verify_anchors.py         M5 归属锚点闸
verify_claims.py          M1/M2 承诺↔执行记录对账
verify_intent.py          M3 指令锚点闸
verify_lineage.py         L1 机械对账
emit.py                   L2 落盘闸门
audit_semantic.py         L3 语义审计（提示级）
verify_conclusions.py     L4 结论链检查
hook_record_exec.js       PostToolUse 执行记录器原型
tests/                    五套对抗式回归
build_dist.py             打包（纯文本 zip，无图片）
gh_publish.py             GitHub 发布（gh api Contents API，绕开 git push 代理阻断）
skillhub_meta.json        SkillHub 发布元数据
PUBLISH_CHECKLIST.md     上架自检清单
samples/                  演示数据
```

## 许可

MIT
