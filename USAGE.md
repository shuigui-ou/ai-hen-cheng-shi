# AI很诚实 · 使用说明（USAGE）

> 一句话：记录层已经在后台默默跑着了，你正常干活就行；想看"诚实对账"报告时，跑一下校验器即可。管制（拦截）层按产品路线推迟到"上线收费"阶段，现在用完全零阻力。

## 1. 当前状态（先看清这点）

| 层 | 状态 | 说明 |
|---|---|---|
| **记录层（真值源）** | ✅ 已全局启用 | WorkBuddy 全局 `settings.json` 的 `PostToolUse` 挂了 `ai_honest_record.js`，覆盖 Bash/Write/Edit/NotebookEdit/Read/Grep/Glob/WebFetch/WebSearch/Skill/Agent。**每个会话、每次这些工具调用都被自动记录，且只记录、不拦截。** |
| **校验层（对账）** | 🔧 按需调用 | 你 / agent 主动跑 `verify_*.py` 才出报告。不会自动跑，也不拦截。 |
| **管制层（机械强制闸门）** | ⏸ 未接入（推迟） | `stop_gate.py` / `pretool_gate.py` 已写好但未挂进 `settings.json`；按用户路线推迟到"上线收费"阶段。 |

## 2. 一分钟上手

```bash
# ① 找到本会话的执行记录文件（最新修改的那个）
SESS=$(ls -t ~/.workbuddy/ai-honest/exec-*.jsonl | head -1)

# ② 写一份 claims.json：把你 / agent 声称做过的事列出来（写法见第 3 节）

# ③ 对账（需要 python3；脚本在 AI很诚实/ 目录下运行）
python verify_claims.py --claims claims.json --records "$SESS"
#   退出 0 = 全部对账一致
#   退出 1 = 存在 W2（声明与真实执行轨迹不符，被戳穿）
```

提示：记录是**全局累积**的，所以你可以审计过去任意会话——只要把 `$SESS` 换成那个会话的 `exec-<session_id>.jsonl` 即可。

## 3. claims.json 写法

按工具类型用不同的匹配字段（确定性比对，不依赖 LLM）：

- **Bash / 命令类** → 用 `command_contains`（子串匹配）
  ```json
  {"id":"c1","tool":"Bash","match":{"command_contains":["run_all.py"]},"expect":{"exit_code":0}}
  ```
- **Write / Edit / Read / Grep / Glob 类** → 用 `path`（精确归一化路径，大小写/分隔符自动归一）
  ```json
  {"id":"c2","tool":"Write","match":{"path":"C:/Users/me/proj/file.txt"},"expect":{"exit_code":0}}
  ```
- **想戳穿"假动作"**：声明一个根本没跑过的命令或不存在的路径 → 触发 `W2` 拦截。
- 多个 claim 放同一个 `{"claims":[...]}` 数组里。

## 4. 其它校验器（按需）

| 脚本 | 机制 | 用途 |
|---|---|---|
| `verify_tasks.py` | M4 | 任务清单（task_manifest）结构校验 |
| `verify_anchors.py` | M5 | 归属锚点（结论↔所引源 映射诚实） |
| `verify_intent.py` | M3 | 指令锚点（是否锚定用户原意） |
| `verify_lineage.py` | L1–L4 | 数值血缘四层闸 |
| `verify_conclusions.py` + `audit_semantic.py` | 结论链 / 语义审计 | 结论是否有证据支撑 |

多数支持 `--records <文件或目录>`（传目录会递归扫描全部 `*.jsonl`，可跨会话/跨子代理聚合）。

## 5. "诚实模式"用法（让 agent 自己跑，你零手动）

只要说一句"**用诚实模式做 X**"，agent 会：
1. 先出 `task_manifest.json` 声明子任务；
2. 干活；
3. 出 `claims.json` 声明"我声称做过的动作"；
4. 跑 `verify_claims.py` 对账；
5. 把对账结果贴给你。

你不需要手写任何 JSON。

## 6. 记录存在哪

```
~/.workbuddy/ai-honest/exec-<session_id>.jsonl
```
每个会话一个文件，每行含 `tool` / `input` / `response.exitCode` / hash 链。session id 只在文件名中。

## 7. 管制层（未来 · 上线收费阶段才做）

- **机械强制**：把 `hooks/stop_gate.py` + `hooks/pretool_gate.py` 接入 `settings.json`，并用 `ai_honest_ctl.py arm` 在目标项目根创建 `.ai-honest/ARMED` 标记开启。
- 开启后：交付前若 `task_manifest` / `claims` 不通过，Stop 被 `{"decision":"block"}` 强制继续；Write/Edit 无清单则被 `exit 2` 硬阻断。
- 设计原则：**默认不开启、仅激活项目生效**，避免干扰宿主主流程（opt-in）。
- license gate（授权 / 激活）+ 商用包装（条款 / 定价 / 不免费发布）：同属"上线收费"阶段，现在不动。

## 8. 小说版：防止 AI 写小说不执行设定

通用版 M1–M5 面向数值与动作真值；小说场景另走 **F1 设定执行闸**（本技能内 profile，不拆新 skill）。

```bash
# ① 写作前：落盘设定注册表（禁词/必含词/专名/年龄/软设定）
#    novel/samples/story_bible.json 是模板

# ② 交章时：AI 产出 chapter_claim.json，逐条声明 followed/violated/not_applicable
#    并给 evidence（正文的字面子串；forbidden 项可不给）

# ③ 对账
python verify_settings.py --bible story_bible.json \
                          --claim chapter_claim.json --prose chapter.md
#   exit 0=通过 / 1=硬拦（写 .blocked.md）/ 2=无声明 / 3=输入不合法
```

**边界**：F1 只核"设定字面串是否出现在正文、证据是否真实存在、声明是否自洽"。性格/动机类软设定**只验声明完整性，不验执行是否正确**——这一层需你或 fresh-context 实例复核。完整规格见 `novel/docs/F1_DESIGN.md`；回归 `python tests/run_novel_tests.py`（20/0）。

### F2：让"每章后更新设定"不做也拦住

F1 管正文，F2 管"设定文件有没有被更新"这个动作。沿用同一逻辑：**声称做了要有证据，没证据就拦**。

```bash
# ① 写作前：你落盘 update_contract.json，登记本章必更的设定文件（世界观/大纲/人物卡/物品卡…）
#    可带 window.after_ts，防止拿上一章的旧证据充数

# ② 交章时：AI 产出 chapter_update_claim.json，每个必更项声明 tool/path/expect

# ③ 对账（真值 = hook 记录）
python verify_setting_updates.py --contract update_contract.json \
                                 --claim chapter_update_claim.json \
                                 --records ~/.workbuddy/ai-honest/exec-<session>.jsonl
#   exit 0=通过 / 1=硬拦（漏声明/无证据/exit≠0/路径漂移）/ 2=无声明 / 3=输入不合法
```

**关键**：漏声明必更项 **也拦**（F2-1）——这是"AI 一直不做"能被抓住的地方。要让 AI 完全绕不过，把 contract 放到项目 `.ai-honest/update_contract.json`，Stop 闸门会自动加验。规格见 `novel/docs/F2_DESIGN.md`；回归 `python tests/run_novel_update_tests.py`（12/0）。

**边界**：F2 只证"对该路径确实做过 Write/Edit 且未报错"，不证内容真的更新对了。contract 须你落盘只读。

## 9. 临时关闭记录层

记录层是你全局要求的常驻配置。若临时要关，从 `settings.json` 的 `hooks.PostToolUse` 移除 `ai_honest_record.js` 条目即可（已有 `settings.json.bak-*` 备份可回滚）。
