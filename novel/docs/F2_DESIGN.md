# F2 设定更新证据闸 · 小说版设计规格

> 状态：现行。创建 2026-11-30。归属：`ai-hen-cheng-shi` 小说版 profile。
> 目标：把"每写完一章就自动检查并更新设定（世界观/大纲/人物卡/物品卡等）"从自然语言规则变成**强制声明 + 真值对账**。
> 依据的既定逻辑：AI 声称做了什么要有证据，没证据就拦（M1/M2 的 claim↔hook 对账原则）。

## 1. 为什么 F1 不够，必须加 F2

F1（设定执行闸）核的是**正文是否遵守设定**——禁词、必含物、专名、数值、证据句。它不核"设定文件本身有没有被更新"。

用户要的规则是"每章后更新设定文件"：这是一个**动作**，不是一段正文。AI 一直不执行时，正文可以写得完全遵守旧设定，F1 照样放行。这类失败归 M1/M2 的"动作层"管，但 M1/M2 只核 AI **主动声明**的动作——AI 不声明就无闸可触。所以 F2 做的事是：把"更新设定文件"从"AI 自愿声明的动作"升级为**交章必填项**，漏填即拦。

## 2. 机制定义

三份输入，一个判定：

1. **`update_contract.json`（用户侧契约）**——登记"每章必须更新哪些设定文件"，可带本章时间窗。写作前落盘，AI 不可改。
2. **`chapter_update_claim.json`（AI 交章声明）**——每个必更项一条 claim：`tool` / `match.path` / `expect.exit_code`。
3. **hook 执行记录**——PostToolUse 落盘的 `exec-<session>.jsonl`，含真实 `tool` / `input.path` / `response.exitCode` / `ts`，hash 链防篡改。

`verify_setting_updates.py` 拿 (3) 对账 (1) 与 (2)。任一硬拦 → exit 1，写 `.blocked.md`。

## 3. Schema

### 3.1 update_contract.json

```json
{
  "chapter": "ch01",
  "required": [
    {"id": "u_world",   "path": "setting/world.md",      "label": "世界观"},
    {"id": "u_outline", "path": "setting/outline.md",    "label": "大纲"},
    {"id": "u_chars",   "path": "setting/characters.md", "label": "人物卡"},
    {"id": "u_items",   "path": "setting/items.md",      "label": "物品卡"}
  ],
  "window": {"after_ts": 1794630000000, "before_ts": 1794639999999}
}
```

- `required[].id` 必填且唯一；`path` 必填（归一化后比对，大小写/分隔符不敏感）。
- `window` 可选。给了就只认窗口内的 hook 记录（毫秒时间戳，与 hook `ts` 同单位），防跨章复用旧证据；不给则报 W1 提示。

### 3.2 chapter_update_claim.json

```json
{
  "chapter": "ch01",
  "claims": [
    {"id": "u_world", "tool": "Edit", "match": {"path": "setting/world.md"},
     "expect": {"exit_code": 0}, "note": "补东城地理约束"}
  ]
}
```

- `claims[].id` 必须对应 contract 的某个 `required[].id`。
- `tool` ∈ `Write` / `Edit` / `NotebookEdit`（更新类工具）。
- `match.path` 必须与 contract 登记的 `path` 一致（路径漂移 → 拦）。
- `expect.exit_code` 默认 0。

## 4. 硬规则表

| 编号 | 检查 | 级别 |
|---|---|---|
| F2-1 | contract 某必更项未在 claim 中出现（漏声明 = 可能根本没做） | 硬拦 |
| F2-2 | claim 引用 contract 不存在的 id | 硬拦 |
| F2-3 | 两侧 id 重复 | 硬拦 |
| F2-4 | tool 非更新类 / match.path 缺失 | 硬拦 |
| F2-5 | 声称已更新但 hook 记录无匹配的真实 Write/Edit（含时间窗） | 硬拦（无证据） |
| F2-6 | hook 记录 exitCode ≠ 期望（更新动作失败） | 硬拦 |
| F2-7 | claim 路径与 contract 路径不一致 | 硬拦 |
| F2-8 | contract 与 claim 的 chapter 不一致 | 硬拦 |
| F2-W1 | contract 未设 window | 提示（跨章复用旧证据无法自动排除） |

## 5. 诚实边界（必须随 profile 分发）

1. F2 只证"**对这个路径确实做过一次 Write/Edit 且未报错**"。它**不证文件内容真的更新对了**——M1/M2 的既有边界同样适用：动作发生 ≠ 结果正确。内容正确性需配合 fresh-context 复核或 F1 的设定核对。
2. hook 记录只覆盖被 harness 捕获的工具调用。若 AI 用非工具方式改文件（例如外部脚本绕过 hook），F2 看不到。当前 live hook 的 matcher 已覆盖 Write/Edit，可满足主流路径。
3. `window` 是用户侧声明的时间戳。AI 若能改 contract 的 window 就能放宽证据——所以 contract 必须由用户侧落盘并只读交章。
4. `match.path` 归一化比对（大小写/分隔符），符号链接与不同写法指向同一文件的情况需人工确认。
5. **协议级默认**：AI 不产出 `chapter_update_claim.json` → 闸不触发。要"一直不做也拦住"必须把 F2 接进 harness 的 Stop/PreToolUse 闸门（见 §6）。
6. F2 不判断"设定该不该更新"——它只核"该更新的有没有更新动作证据"。是否遗漏了 contract 里没登记的设定文件，F2 盲。

## 6. 机械强制接入（让"一直不做"也能拦）

`verify_session.py` 已加条件检查：项目根 `.ai-honest/update_contract.json` 存在时，Stop 闸门会额外要求：

- `.ai-honest/chapter_update_claim.json` 存在（否则视为漏声明）；
- F2 对账通过。

未登记 contract 的项目不受影响——不破坏宿主主流程。

## 7. 退出码

0=通过（或仅 W1）/ 1=硬拦 / 2=未解析到协议声明（claims 空）/ 3=输入无法加载或 schema 不合法。

## 8. 对抗式验收

`tests/run_novel_update_tests.py`：正例、漏声明、无证据、伪造路径、exit≠0、窗外旧证据、悬空 id、id 重复、tool 非法、章节不一致、路径漂移。全部通过，无跳过。

## 9. 参考

- "M1/M2 · claim↔执行记录 结构化桥接设计." *AI很诚实*, 14 Nov. 2026, `<SKILL_DIR>/docs/m1_m2_design.md`.
- "F1 设定执行闸 · 小说版设计规格." *AI很诚实*, 30 Nov. 2026, `<SKILL_DIR>/novel/docs/F1_DESIGN.md`.
