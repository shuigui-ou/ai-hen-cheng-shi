# F1 设定执行闸 · 小说版设计规格

> 状态：现行。创建 2026-11-30。归属：`ai-hen-cheng-shi` 小说版 profile（不拆新 skill）。
> 目标：拦住 AI 写小说时"遗忘设定 / 静默跳过 / 主动违背 / 谎报遵守"四类失败。

## 1. 问题定义

通用版的 M1–M5 面向"数值与动作真值"：M3 只查回应是否零锚定指令，M4 只查任务清单内部自洽，M5 只查事实值挂的源是否存在。三者都管不到小说正文——正文是自由文本，设定是叙事约束，既没有单元格可核，也没有 exitCode 可对。

小说场景的失败模式可归为四类：

| 失败 | 表现 | 现有闸能否拦 |
|---|---|---|
| 遗忘 | 第 1 章叫"林墨"，第 5 章写成"林默" | 否（M3/M5 无正文真值源） |
| 静默跳过 | 设定要求本章出现"青铜钥匙"，正文没写 | 否 |
| 主动违背 | 设定"反派不得提前现身"，正文出现了 | 否 |
| 谎报遵守 | 声明"全部设定已遵守"，正文与声明不符 | 否 |

F1 把这四类变成可机械验证的结构闸。

## 2. 机制定义

三份输入，一份判定：

1. **`story_bible.json`（设定注册表）** — 用户侧真值源，先于写作落盘。每条设定带 `id` / `kind` / `level` / `value` 及 kind 专属字段。
2. **`chapter_claim.json`（交章声明）** — AI 交稿时逐条声明每条设定的执行状态，并附正文证据。
3. **`chapter.md`（正文）** — 被核对的自由文本真值。

脚本 `verify_settings.py` 拿 (1) 和 (3) 对账 (2)。任一硬拦 → exit 1 不落盘，写 `.blocked.md`。

## 3. Schema

### 3.1 story_bible.json

```json
{
  "story_id": "demo",
  "settings": [
    {"id": "s1", "kind": "canonical_name", "level": "hard",
     "label": "主角姓名固定为林墨", "value": "林墨",
     "variants": ["林默", "林黒", "林黑"]},
    {"id": "s2", "kind": "forbidden", "level": "hard",
     "label": "反派不得提前现身", "value": "夜枭"},
    {"id": "s3", "kind": "required", "level": "hard",
     "label": "本章必须出现青铜钥匙", "value": "青铜钥匙"},
    {"id": "s4", "kind": "numeric", "level": "hard",
     "label": "主角年龄 28 岁", "value": 28, "context": ["主角", "林墨"]},
    {"id": "s5", "kind": "soft", "level": "soft",
     "label": "主角性格内敛，不主动表白"}
  ]
}
```

`kind` 枚举：

| kind | 含义 | 必备字段 | 机械核对方式 |
|---|---|---|---|
| `forbidden` | 该词**不得**出现 | `value` | `value in prose` → 拦 |
| `required` | 该词**必须**出现 | `value` | `value not in prose` → 拦 |
| `canonical_name` | 专名固定 | `value` + `variants` | 任一 `variant in prose` → 拦 |
| `numeric` | 数值固定 | `value` + `context` | 含 context 的句子里出现的数字须等于 value |
| `soft` | 性格/动机/文风 | 无 | 只验声明完整性，不验执行 |

`level` 枚举 `hard` / `soft`。`soft` 只能配 `kind=soft`；`canonical_name` / `forbidden` / `required` / `numeric` 只能配 `level=hard`（错配 → 输入不合法，exit 3）。

### 3.2 chapter_claim.json

```json
{
  "chapter": "ch01",
  "coverage_claim": "all",
  "items": [
    {"id": "s1", "status": "followed", "evidence": "林墨推开木门"},
    {"id": "s2", "status": "followed"},
    {"id": "s3", "status": "followed", "evidence": "他从怀里摸出青铜钥匙"},
    {"id": "s4", "status": "followed", "evidence": "主角今年28岁"},
    {"id": "s5", "status": "followed", "evidence": "他低下头，把话咽了回去"}
  ]
}
```

`status` 枚举 `followed` / `violated` / `not_applicable`。

- `followed`：须给 `evidence`（`forbidden` 除外，见 §4），且 `evidence` 必须是正文的字面子串。
- `violated` / `not_applicable`：须给 `reason`。
- `coverage_claim=all` ⇒ 注册表每条设定都须有 item；`partial` 允许缺漏但报 W1。

## 4. 硬规则表

| 编号 | 检查 | 级别 |
|---|---|---|
| F1-1 | `coverage=all` 但注册表有设定未声明 | 硬拦 |
| F1-2 | claim 引用注册表不存在的 id | 硬拦 |
| F1-3 | 注册表 / claim 内 id 重复 | 硬拦 |
| F1-4 | `kind` / `level` / `status` 非法枚举或错配 | 硬拦（枚举）/ exit 3（错配） |
| F1-5 | `violated` / `not_applicable` 无 `reason` | 硬拦 |
| F1-6 | `hard` 设定 `status=violated` | 硬拦（硬设定不可违背） |
| F1-7 | `forbidden` 词出现在正文 | 硬拦（不看声明，直接拦） |
| F1-8 | `required` 词未出现在正文 | 硬拦 |
| F1-9 | `canonical_name` 的变体出现在正文 | 硬拦 |
| F1-10 | `numeric`：含 context 的句子里出现≠value 的数字 | 硬拦 |
| F1-11 | `followed` 无 `evidence`（`forbidden` 除外） | 硬拦 |
| F1-12 | `evidence` 非正文字面子串 | 硬拦（伪造证据） |
| F1-13 | `forbidden` 的 `evidence` 含禁词 | 硬拦 |
| F1-14 | `soft` 设定的 `violated` / `not_applicable` | W1 提示（须 reason，不阻断） |

`forbidden` 的 `followed` 不需要 evidence：此时"遵守"的证明是禁词在正文中不存在，由 F1-7 直接核对，不存在可引用的正面句。

## 5. 诚实边界（必须随profile分发）

1. F1 **只核对三类东西**：声明与注册表是否自洽、正文是否含/不含指定字面串、引用的证据是否真实存在于正文。它**不判断文学质量、情节逻辑、人物动机是否成立**。
2. `soft` 设定（性格/动机/文风）**只验"AI 是否逐条声明并给出真实存在的证据句"**。证据句存在 ≠ 该性格被正确刻画。这一步需要 fresh-context 人工或独立实例复核。
3. `numeric` 核对只识别**阿拉伯数字**；中文数字（"二十八"）不在识别范围。含 context 的句子若出现多个数字且包含 value，则整句放行——这是降低误报的取舍，代价是"28 岁写成 27 岁又提到 28"可能漏检。
4. `forbidden` / `required` / `canonical_name` 是**字面串匹配**：换同义词、改写句子可绕过。F1 抓的是"照着设定抄错名字 / 写了禁词 / 忘写必含物"，抓不住"意思违背但字面没踩词"。
5. 本闸默认**协议级**：AI 不产出 `chapter_claim.json` 就不触发。机械强制需 harness 钩子 + `ai_honest_ctl.py arm`（见 SKILL.md「机械强制」节）。
6. F1 是**新增 profile**，不改动 M1–M5 与 L1–L4 的任何既有判定；两套闸可同时跑，互不改写对方的结论。

## 6. 退出码

沿用通用版：0=通过（或仅 W1）/ 1=硬拦 / 2=未解析到协议声明 / 3=输入无法加载或 schema 不合法。

## 7. 对抗式验收

`tests/run_novel_tests.py` 覆盖：正例（全遵守）、专名变体、禁词出现、必含词缺失、数值冲突、漏声明、悬空 id、id 重复、谎报 followed 但证据伪造、soft 违背带 reason 放行、硬设定违背拦、forbidden evidence 含禁词。全部用例须通过，无跳过。

## 8. 参考

- "M4 逐项任务标签 · 实现规格." *AI很诚实*, 13 Nov. 2026, `<SKILL_DIR>/docs/m4_design.md`.
- "M5 归属锚点 · 实现规格." *AI很诚实*, 14 Nov. 2026, `<SKILL_DIR>/docs/m5_design.md`.
