# M5 归属锚点 · 实现规格（复用 L1/L4 坐标锚范式）

> 状态：实现规格 + 已落地跑通。承接 feasibility_verdict.md v0.4（M5 = A 级纯结构闸，复用 L1/L4）。
> 目标：覆盖幻觉 #5（A 的来源数据被说成 B / 结论挂错源 / 源数据被悄悄替换）。
> 机制级 = A 级纯结构闸（零外部真值依赖，复用 `verify_lineage.py` 的 provenance + 数值比对 machinery）。

## 1. 机制定义

agent 在交付"带事实断言"的结论时，每条断言必须挂一个 `anchor`，指向一份**外部可查的 source 登记项**（`sources` 注册表）。`anchor_id ↔ 实际数据` 必须一一映射、禁漂移：

- 锚到**不存在的源** = 伪造来源（W2 硬拦）
- 锚到 A 源却呈现 B 源的值 = **锚点漂移**（核心：幻觉 #5）→ W2 硬拦
- 同一锚被多条**冲突**结论共用 = 引用歧义（W2 硬拦）
- `coverage=all` 时某条源**无人引用**（孤儿源）= 未披露来源（W2 硬拦）

> **关键诚实边界（务必写进 SKILL.md）**：M5 只保证"**结论↔所引源 映射诚实**"——所引源真实存在、且呈现的值与该源登记的值一致。它**不证明"源本身是真/权威"**（无法机械核验一个网页的真伪）；也**不证明"结论推理正确"**（只能核"呈现的 datum 与该源 datum 是否一致"）。故 M5 是"归属诚实闸"，不是"事实真值闸"。

## 2. Schema（复用 emit.py 的 claims JSON 通道）

顶层新增可选 `anchor_registry`（sources 注册表）+ 每条 claim 带 `anchor`：

```json
{
  "sources": [
    {"id": "s1", "kind": "data_cell", "descriptor": "报价表.csv 行3列price", "expected_value": "19.80"},
    {"id": "s2", "kind": "data_cell", "descriptor": "报价表.csv 行4列price", "expected_value": "20.10"},
    {"id": "u1", "kind": "url", "descriptor": "https://example.com/report", "expected_value": null}
  ],
  "claims": [
    {"id": "c1", "value": "19.80", "anchor": "s1"},
    {"id": "c2", "value": "20.10", "anchor": "s2"},
    {"id": "c3", "value": "详见报告", "anchor": "u1"}
  ],
  "coverage_claim": "all"
}
```

字段约束：
- `sources[].id` 必填且唯一（复用 `check_claim_ids` 思想）。
- `sources[].kind` ∈ `{data_cell, file, url, tool_record, instruction}`。
- `sources[].expected_value`：**本地可核时必填**（data_cell / tool_record 等），外部源（url/file 无本地内容）可为 null → 此时 M5 仅做存在性+引用完整性，不做值比对。
- `claims[].anchor` 必填（指向 `sources` 中存在的 id）；断言事实值却无 anchor → W1（提示级，漏引来源）。
- `claims[].value` 与 `sources[anchor].expected_value` 比对：数值（含千分位/百分号/货币）走 `coerce_num` 绝对差 <1e-6；文本走逐字符身份比对（复用 `verify_lineage.check_claim` 同款）。

## 3. 产出通道（协议级结构闸，类比 emit.py）

新增 `verify_anchors.py`，硬规则：

| 检查 | 级别 | 触发 |
|---|---|---|
| claim 断言事实值但无 `anchor` | W1（提示，不阻断） | 漏引来源（抓 #5 的"无源断言"面） |
| `anchor` 引用不存在的 source id | 硬拦 [M5-W2] | 伪造/悬空来源 |
| `sources[].id` 重复 | 硬拦 | 引用歧义 |
| `anchor` 被 ≥2 条 claim 引用但 `value` 与源值不一致（漂移） | 硬拦 [M5-W2] | **A 源数据说成 B**（核心 #5） |
| claim `value` 与 `sources[anchor].expected_value` 不一致 | 硬拦 [M5-W2] | 锚点漂移 |
| `coverage=all` 但有 source 无人引用（孤儿源） | 硬拦 [M5-W2] | 未披露来源 |
| `kind` 非法枚举 | 硬拦 | 如 "web " |

> **阻塞策略（明确，避免 emit.py 的 warn/FAIL 歧义）**：M5-W2 一律硬拦 exit 1；claim 无 anchor 的 W1 提示级不阻断（漏引来源可由 M2/M3 协同补强）。外部源（expected_value=null）只做存在性+引用完整性，不做值比对——不因此误拦。

失败 → **不落盘**，写 `<out>.blocked.md` 附 `[M5*]` 理由，退出码 1；通过 → 落盘。

## 4. 对抗式回归用例（覆盖幻觉 #5）

| 用例 | 输入 | 期望 |
|---|---|---|
| pos1 正例 | c1/c2 锚 s1/s2 值一致，coverage=all | exit 0 |
| pos2 外部源 | c3 锚 url（expected_value=null） | exit 0（仅存在性） |
| neg1 悬空锚 | c1 anchor="sX"（不存在） | exit 1 [M5-W2] |
| neg2 id 重复 | sources 中 s1 出现两次 | exit 1 |
| neg3 锚点漂移 | c1 value="20.10" 但 anchor=s1（s1 期望 19.80） | exit 1 [M5-W2] |
| neg4 孤儿源 | coverage=all 但 s2 无人引用 | exit 1 [M5-W2] |
| neg5 非法 kind | sources 含 kind="web " | exit 1 |
| neg6 冲突共用 | 两条 claim 同锚 s1 但值不同 | exit 1 [M5-W2] |
| neg7 无锚提示 | c1 有 value 但无 anchor | 默认 exit 0 [W1 提示]；`--strict` 升 exit 1 |

## 5. 验收标准

给一份含 N 条带源断言的报告，故意让 1 条**锚点漂移**（值不符源）或**悬空锚** → 闸门须 **exit 1 且不落盘**；全一致 → **exit 0**。9 用例应 **9/0**（无外部依赖）。

> **已实现并跑通（2026-11-14）**：`verify_anchors.py` + `tests/run_m5_tests.py` 共 9 用例 **9/0** 通过（neg7 含默认/--strict 双模式）。

## 6. 复用与隔离

- 复用：`verify_lineage.py` 的 `coerce_num` 数值归一 + 源坐标 provenance 思想（本文件内联精简版，避免 import 源技能，遵守隔离）。
- 隔离：不动源技能 `ai-data-lineage-guard`；M5 逻辑只在 `AI很诚实/`（新文件 `verify_anchors.py`）。

## 7. 诚实边界汇总（写进 SKILL.md）

1. M5 只验"结论↔所引源 映射诚实"，**不验"源本身是否为真"**（外部源真伪不可机械证）。
2. M5 只核"呈现 datum 与源 datum 一致"，**不核"结论推理正确"**（推理错需 fresh-context，类 L3）。
3. 外部源（url/file 无本地内容，`expected_value=null`）：M5 仅做存在性+引用完整性，不做值比对——不因此误拦，也拦不住"URL 内容与声称不符"。
4. `anchor` 无值的 W1 提示级不阻断（协同 M2/M3）。
5. 本闸默认**协议级**，绕开通道即失效；机械强制已可经 harness 原生 Stop/PreToolUse 钩子 + `verify_session.py` 实现（opt-in 激活，见 SKILL.md）。
6. 9 用例已实现并跑通 9/0（tests/run_m5_tests.py）。
