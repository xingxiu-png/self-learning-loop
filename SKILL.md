---
name: self-learning-loop
description: >
  赋予 Agent 自我进化能力：从任务经验中自动提取、创建、修复 Skills。
  实现"前端意识注入 + 后端异步审查"双擎触发机制，
  以及 skill_manage 式的 patch 自修复流程。
  适用于任何支持工具调用和 Skills 机制的 Agent 框架。
version: 1.0.0
metadata:
  hermes:
    tags: [meta, self-improvement, agent-architecture]
    category: agent-core
  workbuddy:
    tags: [meta, self-improvement]
    category: agent-core
---

# Self-Learning Loop — Agent 自我进化 Skill

## 概述

本 Skill 将 Hermes Agent 的"技能自增长"机制抽象为可复用流程，
使任何支持工具调用的 Agent 都能具备从经验中自主学习的能力。

**核心能力：**
- 双擎触发：前端意识注入 + 后端异步审查
- 经验蒸馏：将工具调用链转化为结构化 Skill
- 自修复：使用 Skill 时发现错误，自动 patch
- 安全扫描：加载 Skill 前做静态安全检查

---

## 一、前端意识注入（SKILLS_GUIDANCE）

将以下提示词注入 Agent 的系统提示词中（在工具列表之前）：

```
## Skills Self-Learning Guidelines

When you complete a complex task (e.g., requiring multiple tool calls, typically 5 or more),
solved a tricky error, or discovered a non-obvious but reusable workflow,
please save this method as a skill using skill_manage (action="create"),
so it can be reused in similar scenarios next time.

When using a skill, if you find it is outdated, incomplete, or has errors,
please immediately use skill_manage (action="patch") to fix it —
do not wait until explicitly asked.

A skill that is not maintained will eventually become a burden rather than an asset.
```

**中文版（用于中文 Agent）：**

```
## 技能自主学习指引

当你完成一个复杂任务（例如需要多次工具调用，通常 5 次以上）、
解决了一个棘手的错误、或发现了一个不明显但可复用的工作流时，
请使用 skill_manage（action="create"）将此方法保存为 Skill，
以便下次在类似场景中复用。

使用某个 Skill 时，如果发现它已过期、不完整或有错误，
请立即使用 skill_manage（action="patch"）修复它 —
不要等到被明确要求才处理。

不维护的 Skill 终将从资产变成负担。
```

---

## 二、后端异步审查机制

### 触发条件

维护一个跨任务的工具调用计数器 `_iters_since_skill`：
- 每次 Agent 进行工具调用，计数器 +1
- 当计数器 ≥ 阈值（默认 10，可配置），触发异步审查
- 审查完成后计数器重置为 0
- Agent 主动调用 `skill_manage` 创建/更新 Skill 时，计数器立即重置

### 审查 Agent 提示词（_SKILL_REVIEW_PROMPT）

```
Review the conversation history below. Determine if it is necessary to save or update a skill.

Key focus:
- Did the agent adopt non-obvious methods during task completion?
- Was repeated trial-and-error involved?
- Were directions adjusted based on experience/feedback?
- Does the user expect or need a different method or result?

If related skills already exist, update them based on current experience.
If they do not exist and the method is reusable, create a new skill.
If there is nothing worth saving, output exactly: "Nothing to save." and stop.
```

### 实现建议

```
# 伪代码
_on_tool_call():
    state["_iters_since_skill"] += 1
    if state["_iters_since_skill"] >= config.review_threshold:
        launch_async_review(conversation_history)
        state["_iters_since_skill"] = 0

_on_skill_manage_call():
    state["_iters_since_skill"] = 0
```

---

## 三、Skill 文件格式（标准）

```markdown
---
name: skill-name
description: Brief description of what this skill does
version: 1.0.0
metadata:
  tags: [tag1, tag2]
  category: appropriate-category
---

# Skill Name

## When to Use
Trigger conditions. When should this skill be loaded?

## Procedure
1. Step-by-step instructions
2. Include tool call patterns
3. Note any dependencies

## Pitfalls
- Known failure modes
- How to recover from errors
- What NOT to do

## Verification
How to confirm the task completed successfully.
```

**关键节说明：**
- `## When to Use` — 供检索系统判断何时注入此 Skill
- `## Pitfalls` — 自修复的核心依据：记录踩过的坑
- `## Verification` — 让 Agent 能自我验证执行结果

---

## 四、自修复（Patch）机制

当 Agent 使用某个 Skill 时遇到错误：

1. Agent 判断错误是否来源于 Skill 内容本身（而非环境/输入）
2. 如果是，调用 `skill_manage(action="patch")`
3. 提供 `old_string`（要替换的文本）和 `new_string`（修正后的文本）
4. Skill 文件原地更新

**示例：**

```python
# Agent 发现某 Skill 中的 URL 已过期
skill_manage(
    action="patch",
    name="feature-publish",
    old_string="https://old-registry.example.com",
    new_string="https://registry.example.com"
)
```

**原则：**
- 优先使用 `patch`（精准替换），而非 `edit`（全量重写）
- `patch` 更 token 高效，且改动可追溯

---

## 五、安全扫描

在加载任何 Skill 之前，必须对其进行静态扫描。

### 检测项

| 风险类型 | 检测目标 |
|---------|---------|
| 硬编码密钥 | API Key、密码、Token 等明文凭证 |
| 可疑代码执行 | 未经验证的代码执行路径 |
| Prompt 注入 | 试图操纵 Agent 行为的指令 |
| 危险命令 | `rm -rf`、`chmod 777` 等高风险操作 |

### 风险等级

- `safe` — 允许加载
- `caution` — 向用户展示警告，经确认后加载
- `dangerous` — 拒绝加载，记录日志

### 综合判定

结合 Skill 来源（内置 / 官方认证 / 社区 / 自生成）和扫描结果综合判定。

---

## 六、移植到目标 Agent 的检查清单

- [ ] 目标 Agent 支持系统提示词自定义（用于注入 SKILLS_GUIDANCE）
- [ ] 目标 Agent 支持工具调用（用于实现 skill_manage 工具）
- [ ] 目标 Agent 有持久化存储（用于存放 Skills 文件）
- [ ] 已实现三级渐进披露（索引 → 全文 → 引用文件）
- [ ] 已实现安全扫描模块
- [ ] 已配置 `_iters_since_skill` 计数器和后端的异步审查

### 对各 Agent 框架的适配说明

**Hermes Agent**：原生支持，直接安装本 Skill 即可。

**OpenClaw**：原生支持 Skills 机制，将本 Skill 放入 `~/.openclaw/skills/` 即可。
注意：OpenClaw 的 skill 格式略有差异，metadata 节需调整为 OpenClaw 格式。

**WorkBuddy**：支持 Skills 机制，将本 Skill 放入 workspace 的 `.workbuddy/skills/` 目录即可。
WorkBuddy 的 skill 加载支持条件激活（`fallback_for_toolsets` 等）。

**自定义 Agent**：参考"实现建议"伪代码，在 Agent 主循环中接入计数器和审查逻辑。

---

## 七、配置项

| 配置项 | 默认值 | 说明 |
|-------|-------|------|
| `review_threshold` | 10 | 触发后端审查的工具调用次数阈值 |
| `min_tool_calls_for_create` | 5 | 前端触发创建 Skill 的最少工具调用次数 |
| `enable_async_review` | true | 是否启用后端异步审查 |
| `enable_security_scan` | true | 是否启用 Skill 安全扫描 |
| `skill_storage_path` | `~/.agent/skills/` | Skill 文件存储路径 |

---

## Pitfalls

- **过度生成 Skill**：并非每次任务都值得生成 Skill。review_agent 应严格判断"是否踩了坑"、"是否有非显而易见的方法"。
- **Skill 膨胀**：Skill 数量过多会导致索引负担。建议定期合并相似 Skill（见版本管理章节）。
- **计数器重置时机**：只有真正创建了/更新了 Skill 才重置计数器，review_agent 判断"Nothing to save"时不重置（避免死循环）。
- **异步审查的时机**：不要在用户等待的同步路径上触发审查，始终用独立线程/进程。
- **版本管理**：每次 patch 后版本号自动递增，历史版本保存在 `.history/` 目录，支持回滚。
- **沙箱验证**：Skill 创建/更新前必须在沙箱中验证有效性，避免加载无效 Skill。

---

## Verification

安装本 Skill 后，可通过以下方式验证：

1. 向 Agent 发送一个需要 5+ 工具调用的复杂任务
2. 观察 Agent 是否在完成后主动调用 skill_manage 创建 Skill
3. 查看存储路径下是否生成了对应的 SKILL.md
4. 手动修改该 SKILL.md 引入错误，再次触发相同任务
5. 观察 Agent 是否调用 patch 进行修复
6. 验证版本号是否自动递增（检查 frontmatter 中的 `version` 字段）
7. 验证历史版本是否保存在 `.history/` 目录
