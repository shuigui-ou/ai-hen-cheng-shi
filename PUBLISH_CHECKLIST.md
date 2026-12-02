# 上架自检清单（PUBLISH CHECKLIST）

> 技能名：**AI 很诚实**（slug `ai-hen-cheng-shi`，v1.1.0）。
> 本技能 = `ai-data-lineage-guard`（数值血缘四层闸）的独立副本 + 五机制扩展（M1–M5 防幻觉）。

## 一、发布物料（首次上传需备齐 6 类）

- [ ] **① PNG 图标**（包外单独上传）—— `icon.png`，512×512，**不要放进 zip**
- [ ] **② zip 包**（**无任何图片/二进制**，纯文本）—— 运行 `python build_dist.py` 生成
- [ ] **③ 显示名称** —— `AI 很诚实`
- [ ] **④ slug** —— `ai-hen-cheng-shi`
- [ ] **⑤ 描述** —— 见 `skillhub_meta.json` 的 `short_description` / `long_description`
- [ ] **⑥ 分类/标签/版本** —— 分类 `开发工具`；版本 `1.1.0`；标签见 `skillhub_meta.json`

> ⚠️ **压缩包里不能含任何图片**（png/jpg/svg/ico 等二进制）。上传接口会拦截并报
> 「不支持的文件类型」。图标必须在表单的「图标 → 自定义」处**单独上传**。

## 二、打包自检（`build_dist.py` 已自动执行）

- [x] zip 内无 `.png/.jpg/.xlsx/.parquet/.db/.pyc/.log` 等二进制
- [x] zip 内无点文件（`.gitignore` / `.DS_Store`）
- [x] `skillhub_meta.json` 随包自带（纯文本，供填表复制）
- [x] `trial/` 试跑证据已排除（含 xlsx，体积大且非发布必需）
- [x] `icon.png` 被排除在包外

**人工复核**：`python -c "import zipfile;print('\n'.join(zipfile.ZipFile('ai-hen-cheng-shi.zip').namelist()))"`
逐条确认无图片、无二进制。

## 三、metadata 与 frontmatter 一致性

- [x] `SKILL.md` frontmatter 含 `name / displayName / version / author / category / tags / summary / description / license / pricing / platforms / permission / dependency / trigger / icon`
- [x] frontmatter 的 `version` = `skillhub_meta.json` 的 `version` = `1.1.0`
- [x] frontmatter 的 `displayName` = meta 的 `display_name`（AI 很诚实）
- [x] 两处 `category` 均为 `开发工具`
- [x] 两处 `slug` 均为 `ai-hen-cheng-shi`

## 四、功能可用性（发布前必跑）

- [ ] `python tests/run_all.py` → 血缘四层闸 **30/0**
- [ ] `python tests/run_m4_tests.py` → **10/0**
- [ ] `python tests/run_m5_tests.py` → **9/0**
- [ ] `python tests/run_m3_tests.py` → **5/0**
- [ ] `python tests/run_m1m2_tests.py` → **9/0 + 子代理聚合 + hook 端到端**

## 五、安全与诚实性（SkillHub 审核重点）

- [x] **不含任何密钥 / token / 私有路径**（脚本内无硬编码本机绝对路径作为必需项）
- [x] **不修改用户的原始数据**（只读源文件与执行记录，只写校验报告）
- [x] **诚实边界已写明**：五机制默认协议级闸；机械强制已落地为 opt-in 闸门（Stop/PreToolUse + verify_session.py，见 SKILL.md）；Explore/Plan + Read/Glob/Grep 子代理盲区已实测消除；只验证过有限真实任务
- [x] **适用范围已写明**：结构化数值产出 + 任务汇报动作层 + 带事实断言的归属/指令锚定；不适用自由文本质量校验 / 代码验证 / 推理正确性
- [x] **协议门槛已前置说明**：`exit 2` 是「未按协议写」，不是「通过」也不是「工具坏了」
- [x] **强制力边界已写明**：默认协议层强制；机械强制已可经 harness 原生 Stop/PreToolUse 钩子 + verify_session.py 实现（opt-in 激活，非架构级障碍）

## 六、提交

- [ ] 打开 https://skillhub.cn → 微信扫码登录 → 「发布技能 / 上传技能」
- [ ] 上传 `ai-hen-cheng-shi.zip`
- [ ] 按上面 ③–⑥ 填表，图标单独传 `icon.png`
- [ ] 权限说明：只读你的数据文件与执行记录并写校验报告，不修改你的原始数据
- [x] 定价：公开免费发布（用户 2026-12-02 裁定，覆盖 11-14 的收费级暂缓定位）
- [ ] 提交审核

## 七、后续更新只需备 2 类

- [ ] 新 zip 包（重跑 `python build_dist.py`）
- [ ] 更新描述（描述或版本有变时同步 `skillhub_meta.json` 与 frontmatter）
- [ ] 除非换图标，**无需再传 PNG**

## 八、发布前仍需用户裁定的 3 项（非本清单自动项）

1. **全局 hook 去留**：已裁定（2026-11-14）——**保留**。该 hook 是用户全局要求，注册于 `~/.workbuddy/settings.json` 的 `PostToolUse`，持续记录真实执行轨迹，是 M1/M2 真值源，不删除。
2. **机械强制跃迁**：已落地（2026-11-14）——opt-in 闸门 `verify_session.py` + `hooks/stop_gate.py` + `hooks/pretool_gate.py`，经 `ai_honest_ctl.py arm` 激活，由 harness 原生 `Stop`/`PreToolUse` 钩子实现，agent 无法绕过；非架构级障碍。
3. **发布授权**：已裁定（2026-12-02）——**公开同步发布**。用户授权 GitHub 公开仓库 + SkillHub 同轮发布（版本一致）。
