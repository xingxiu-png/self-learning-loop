# Self-Learning Loop — 改进点与优化建议

> 基于 SKILL.md 和 IMPLEMENTATION.md 的分析，结合能力边界与工程实践，提炼改进点。
> 按优先级排序：**P0**（必须修复）、**P1**（强烈建议）、**P2**（体验优化）

---

## P0 — 高优先级功能缺失

### P0-1: 计数器跨会话持久化

**现状：**
`_iters_since_skill` 存储在 `AgentState` 中（`IMPLEMENTATION.md:38-56`），会话结束后丢失。

**问题：**
- Agent 重启或会话断开后，计数器归零，导致审查触发频率不准确
- 长期低频使用场景下，可能永远达不到阈值

**建议方案：**
- 将计数器持久化到本地文件或数据库（如 `~/.agent/state.json`）
- 存储结构：`{ "iters_since_skill": N, "last_updated": timestamp }`
- Agent 启动时从持久化存储恢复状态

**预估工作量：** 1-2 天

---

### P0-2: Review Agent 结构化输出

**现状：**
`IMPLEMENTATION.md:157` 注释中提到"理想情况下让 review agent 输出结构化 JSON"，但当前实现依赖文本解析（`extract_skill_name`, `extract_skill_content`）。

**问题：**
- 非结构化输出导致解析不可靠，容易提取错误内容
- "Nothing to save." 的匹配是精确字符串匹配，鲁棒性差

**建议方案：**
- 强制 Review Agent 输出 JSON（通过 system prompt + output schema）
- 定义标准输出格式：
  ```json
  {
    "should_create_skill": boolean,
    "action": "create" | "update" | "none",
    "skill_name": string,
    "skill_description": string,
    "skill_content": string,
    "reason": string
  }
  ```
- 使用 LLM 的 structured output / function calling 能力

**预估工作量：** 1 天

---

### P0-3: `caution` 级别安全扫描的用户确认流程

**现状：**
`SKILL.md:194` 定义了 `caution` 级别应"向用户展示警告，经确认后加载"，但 `IMPLEMENTATION.md` 的安全扫描函数只返回风险等级，无确认流程实现。

**问题：**
- 安全风险等级为 `caution` 时，当前实现未定义如何展示警告、如何获取用户确认
- 可能导致用户体验不一致（有些实现直接加载，有些拒绝）

**建议方案：**
- 定义标准确认流程接口：`request_user_confirmation(risk_info) -> bool`
- 确认信息应包含：风险类型、命中模式、Skill 来源
- 提供"始终允许此来源"的选项（信任列表）

**预估工作量：** 1-2 天

---

## P1 — 工程优化点

### P1-1: 安全扫描增强（语义分析）

**现状：**
`IMPLEMENTATION.md:172-201` 的安全扫描仅使用正则表达式和关键词匹配。

**问题：**
- 无法检测语义层面的 Prompt 注入（如间接指令、上下文操纵）
- 无法识别编码绕过（base64、Unicode 混淆等）
- 误报率高（某些合法内容可能包含敏感关键词）

**建议方案：**
- 引入轻量级语义分析：用小型分类模型检测 Prompt 注入
- 支持解码检测：扫描前对内容进行多种解码（base64、URL、Unicode）
- 引入信誉系统：结合 Skill 来源（内置/官方/社区/自生成）调整风险评分

**预估工作量：** 3-5 天

---

### P1-2: Skill 去重与合并策略

**现状：**
`SKILL.md:241` 在 Pitfalls 中提到"建议定期合并相似 Skill"，但无自动化机制。

**问题：**
- 长期运行后 Skill 库膨胀，检索效率下降
- 相似 Skill 之间可能存在矛盾指令
- 用户或 Agent 难以判断哪个 Skill 是最新/最佳版本

**建议方案：**
- 在创建新 Skill 前，用嵌入模型（embedding）检索已有相似 Skill
- 如果相似度超过阈值（如 0.85），触发合并流程而非创建新文件
- 合并策略：保留更新版本、合并 `Pitfalls` 节、更新 `Verification` 节
- 提供手动合并命令：`skill_manage(action="merge", target="skill-a", source="skill-b")`

**预估工作量：** 3-5 天

---

### P1-3: Skill 版本管理与 Diff 视图

**现状：**
Skill 文件无版本管理，每次 `patch` 直接覆盖。

**问题：**
- 无法回溯 Skill 的演化历史
- Patch 引入新错误时，无法快速回滚
- 用户无法理解 Skill 的变更内容

**建议方案：**
- 在 Skill 元数据中添加版本号（语义化版本 `major.minor.patch`）
- Patch 时自动升级 patch 版本号
- 存储变更记录到独立文件（如 `.skill_history/` 目录）
- 提供 diff 视图：`skill_manage(action="diff", name="skill-name", version="all")`
- 可选：集成 Git 进行版本控制

**预估工作量：** 2-3 天

---

### P1-4: RL 闭环（基于反馈的学习）

**现状：**
当前系统使用启发式触发（计数器阈值），无反馈机制验证 Skill 的实际效果。

**问题：**
- 无法区分"有用 Skill"和"无用 Skill"
- 无机制清理从未成功使用或频繁导致错误的 Skill
- 无法优化审查阈值（固定阈值不一定适合所有用户）

**建议方案：**
- 跟踪 Skill 使用效果：
  - 使用时是否成功完成任务（基于 `Verification` 节）
  - 使用后用户是否给出正面/负面反馈
  - Skill 被 patch 的频率（高频 patch 可能说明设计不良）
- 基于效果评分自动归档低质量 Skill
- 动态调整审查阈值（基于历史触发准确率）

**预估工作量：** 5-8 天

---

## P2 — 体验优化

### P2-1: 跨会话记忆融合

**现状：**
Skill 在单个会话中创建，无机制融合跨会话的相似经验。

**建议方案：**
- 定期（如每天）运行"经验融合 Agent"
- 输入：近期创建的 Skill 列表 + 使用记录
- 输出：合并建议、冲突检测报告
- 可选：聚类分析，将相关 Skill 组织成"Skill 集"

**预估工作量：** 3-5 天

---

### P2-2: Skill 冲突消解机制

**现状：**
无机制处理多个 Skill 之间的冲突（如相同触发条件、矛盾建议）。

**建议方案：**
- 在 Skill 加载阶段检测冲突（基于 `When to Use` 节的相似度）
- 冲突时提供解决选项：
  1. 优先使用更高评分的 Skill
  2. 合并冲突 Skill
  3. 提示用户手动选择
- 记录冲突解决决策，用于改进未来 Skill 创建

**预估工作量：** 2-4 天

---

### P2-3: 多模态 Skill 支持

**现状：**
当前 Skill 格式仅支持文本内容。

**建议方案：**
- 扩展 Skill 文件格式，支持图片/图表引用（如 `![workflow](workflow.png)`）
- 在 `metadata` 中添加 `modalities: [text, image, ...]`
- 多模态内容的存储和检索策略（单独文件 + 索引）

**预估工作量：** 3-5 天

---

### P2-4: Review 阈值动态调整

**现状：**
`review_threshold` 是固定配置项（`SKILL.md:230`）。

**建议方案：**
- 基于历史审查结果动态调整阈值
- 如果近期审查多数返回"Nothing to save."，则提高阈值（减少无效审查）
- 如果近期频繁创建有用 Skill，则降低阈值（更及时发现经验）
- 提供用户手动调整接口

**预估工作量：** 1-2 天

---

## 总结

| 优先级 | 编号 | 改进点 | 预估工作量 |
|-------|------|--------|-----------|
| P0 | P0-1 | 计数器跨会话持久化 | 1-2 天 |
| P0 | P0-2 | Review Agent 结构化输出 | 1 天 |
| P0 | P0-3 | caution 级别用户确认流程 | 1-2 天 |
| P1 | P1-1 | 安全扫描增强（语义分析） | 3-5 天 |
| P1 | P1-2 | Skill 去重与合并策略 | 3-5 天 |
| P1 | P1-3 | Skill 版本管理与 Diff 视图 | 2-3 天 |
| P1 | P1-4 | RL 闭环（基于反馈的学习） | 5-8 天 |
| P2 | P2-1 | 跨会话记忆融合 | 3-5 天 |
| P2 | P2-2 | Skill 冲突消解机制 | 2-4 天 |
| P2 | P2-3 | 多模态 Skill 支持 | 3-5 天 |
| P2 | P2-4 | Review 阈值动态调整 | 1-2 天 |

**总计预估工作量（P0+P1，P2 可选）：** 约 17-29 天

---

## 建议实施顺序

1. **第一阶段（P0）**：修复基础可靠性问题（持久化、结构化输出、确认流程）
2. **第二阶段（P1 核心）**：版本管理 + 去重合并（解决 Skill 库膨胀问题）
3. **第三阶段（P1 高级）**：安全扫描增强 + RL 闭环
4. **第四阶段（P2）**：体验优化功能

---

*生成时间：2026-04-24*
*分析基于：SKILL.md, IMPLEMENTATION.md*
