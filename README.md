# AI 很诚实（ai-hen-cheng-shi）

**用了这个 skill，AI 在说话、给结论、做事三条线上都更难糊弄你。**

它把五类高频幻觉变成可机械验证的：AI 交活时按协议附结构化声明，独立脚本拿**真值**（原始数据 / hook 捕获的真实执行记录 / 指令原文 / 来源登记）逐条对账，对不上就拦下、文件不落盘。

你拿到的每个断言——"我跑过了 / 全做完了 / 结论见上 / 数据来自 X"——都能被独立脚本核一遍。

## 解决什么问题

你让 AI 干活，它最后说"全部完成 / 已修复 / 验证通过 / 结论见上"。但你可能不知道：

- 它**漏做了一步**却说全做了（幻觉 #4）；
- 它说"跑过脚本验证过"，**其实没跑**（幻觉 #1）；
- 它说"已修复"，却**没有任何可独立复现的校验证据**（幻觉 #2）；
- 它**答非所问**却包装得像回了你（幻觉 #3）；
- 它把 **A 来源的数据说成 B**，或结论**挂错源**（幻觉 #5）。

这个 skill 不靠"读 AI 内心"判断，而是把问题变成**可机械验证**的：AI 附结构化声明 → 脚本拿真值对账 → 对不上就拦。

## 五道防幻觉闸 + 四层数值血缘闸

| 机制 | 抓什么 | 级别 | 真值来源 |
|---|---|---|---|
| M1 承诺日志 | "做了 X"但记录无匹配 / 匹配执行 exitCode≠期望 | 硬拦 | PostToolUse hook 记录（含真实 exitCode） |
| M2 校验证据纪律 | "已验证"却无 verification 命令 / 该命令 exit≠0 | 硬拦 | 同上 |
| M3 指令锚点 | 回应**零锚定**指令原文（答非所问检不出） | C 级存在性闸 | 无（启发式） |
| M4 逐项任务标签 | 谎报全完成 / 漏做无理由 / 缺状态 | 硬拦 | 纯 schema 结构校验 |
| M5 归属锚点 | 悬空锚 / 锚点漂移(A源说成B) / 孤儿源 / 冲突共用 | 硬拦 | 复用 L1/L4 坐标锚 |
| L1 机械对账 | 抄错 / 算错 / 编数 / 来源缺失 | 硬拦 | 原始数据 |
| L2 落盘闸门 | 不通过校验交付文件写不出 | 硬拦 | emit.py 通道 |
| L3 语义审计 | 单位/窗口/指代/身份错位，措辞撑不住证据，逻辑跳跃 | 提示级 | fresh-context 独立实例 |
| L4 结论链 | 悬空引用 / 数值抄错 / 阈值矛盾 / 方向矛盾 | 分级 | 已核验数字 |

## 小说版：防止 AI 写小说时"不执行设定"

新增 **F1 设定执行闸**（本技能内 profile，不拆新 skill）。写作前落盘 `story_bible.json`（禁词 / 必含词 / 专名 / 数值 / 软设定），交章时 AI 产出 `chapter_claim.json` 逐条声明，脚本拿正文真值对账：

```bash
python verify_settings.py --bible novel/samples/story_bible.json \
                          --claim novel/samples/chapter_claim.json \
                          --prose novel/samples/chapter.md
```

| 抓什么 | 机制 |
|---|---|
| 人名写错、必含物漏写、禁词出现、年龄写错 | hard 设定，正文真值对账，硬拦 |
| 声明遵守但证据是编的 | evidence 必须是正文字面子串 |
| 漏声明某条设定 | `coverage=all` 下逐条核对 |

**边界**：soft 设定（性格/动机/文风）只验声明完整性，不验执行正确性；F1 不判断文学质量。详见 `novel/docs/F1_DESIGN.md`。回归 `python tests/run_novel_tests.py`（20/0）。

再补 **F2 设定更新证据闸**：针对"每章后自动检查并更新世界观/大纲/人物卡/物品卡"这类规则。你落盘 `update_contract.json` 登记必更文件，AI 交章须逐条声明，脚本拿 hook 真实 Write/Edit 记录对账——**漏声明拦、声称更新但没证据拦、证据不在本章时间窗拦**。这就把"AI 一直不做"变成拦得住的。

```bash
python verify_setting_updates.py --contract novel/samples/update_contract.json \
  --claim novel/samples/chapter_update_claim.json --records novel/samples/exec-demo.jsonl
```

**边界**：F2 只证"对该路径做过一次 Write/Edit 且未报错"，不证内容正确。详见 `novel/docs/F2_DESIGN.md`。回归 `python tests/run_novel_update_tests.py`（12/0）。

## 快速上手

```bash
# 1. 让 AI 按协议产出结构化结果（任务清单 + 来源锚点 + 承诺）
#    delivery.json：
#    {"task_manifest": {"coverage_claim":"all",
#       "items":[{"id":"t1","label":"拉取报价","status":"done"}]},
#     "claims":[{"id":"c1","value":"19.80","anchor":"s1"}],
#     "sources":[{"id":"s1","kind":"data_cell","descriptor":"报价表.csv 行3列price","expected_value":"19.80"}],
#     "coverage_claim":"all"}

# 2. 逐道过闸（任一 FAIL → exit 1 不落盘）
python verify_tasks.py   --claims delivery.json                 # M4
python verify_anchors.py --claims delivery.json                 # M5
python verify_claims.py  --claims delivery.json \
                         --records ~/.workbuddy/ai-honest/      # M1/M2
python verify_intent.py  --instruction instr.txt --response resp.txt  # M3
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

## 适用范围与诚实边界

**适用**：结构化数值产出核对；任务汇报的动作层对账；带事实断言的报告/文档的归属与指令锚定。
**不适用**：自由文本质量校验、代码正确性验证、推理"正确性"本身。

- 五机制 + 四层闸默认以**协议级闸**运行——AI 自愿走通道才生效，绕开通道即失效；**机械强制已可行并落地为 opt-in 闸门**（harness 原生 `Stop`/`PreToolUse` 钩子 + `verify_session.py`，经 `ai_honest_ctl.py arm` 激活后转 harness 级强制，agent 无法绕过）。详见 SKILL.md「机械强制」节。
- M1/M2 真值源唯一 = PostToolUse hook 记录；harness 审计日志只覆盖 Bash/Write/Edit 且无 exitCode，不能证成功。
- M4 拦不住"漏列"（不写进 manifest 的项）；M3 拦不住"答非所问却复述"；M5 拦不住"源本身为假/推理错"。
- 子代理泛化：general-purpose + Bash、Explore + Read/Glob/Grep、Plan + Read 均已实测消除盲区；Write/Edit 经子代理仍待逐一实测。
- 只在**有限真实任务 + 对抗式样本**上验证过，**发布不等于验证充分**。

## 目录

```
SKILL.md                  完整协议（五机制 + 血缘四层 + F1 小说版 + 诚实边界）
docs/                     各机制设计规格与可行性裁决
novel/                    小说版 profile（F1 设计规格 + 样例）
verify_settings.py        F1 设定执行闸（小说版）
verify_setting_updates.py F2 设定更新证据闸（小说版）
verify_tasks.py           M4 任务标签闸
verify_anchors.py         M5 归属锚点闸
verify_claims.py          M1/M2 承诺↔执行记录对账
verify_intent.py          M3 指令锚点闸
verify_lineage.py         L1 机械对账
emit.py                   L2 落盘闸门
audit_semantic.py         L3 语义审计（提示级）
verify_conclusions.py     L4 结论链检查
hook_record_exec.js       PostToolUse 执行记录器原型（M1/M2 真值源）
tests/                    七套对抗式回归（M4 10/0、M5 9/0、M3 5/0、M1/M2 9/0、血缘 30/0、F1 20/0、F2 12/0）
build_dist.py             打包（纯文本 zip，无图片）
skillhub_meta.json        发布元数据
PUBLISH_CHECKLIST.md      上架自检清单
samples/                  演示数据（不含二进制）
```

## 许可

MIT
