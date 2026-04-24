# Self-Learning Loop — 测试用例集

> 版本：1.0.0
> 对应实现：SKILL.md + IMPLEMENTATION.md
> 设计人：test-designer
> 日期：2026-04-24

---

## 测试环境说明

- **计数器阈值**：默认 `review_threshold = 10`
- **前端触发最小工具调用**：`min_tool_calls_for_create = 5`
- **异步审查**：`enable_async_review = true`
- **安全扫描**：`enable_security_scan = true`

---

## 一、前端触发场景

### 用例 1.1：5+ 工具调用的复杂任务触发 Skill 创建

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-FRONT-001` |
| **触发条件** | 向 Agent 发送需要 ≥5 次工具调用的复杂任务（如"分析某代码仓库并生成报告"） |
| **前置状态** | `_iters_since_skill = 0`，无相关 Skill 存在 |
| **预期行为** | Agent 完成任务后，主动调用 `skill_manage(action="create")` 创建对应 Skill |
| **验证方法** | 1. 检查 `skill_storage_path` 下是否生成新的 SKILL.md 文件<br>2. 检查 Agent 的最终回复中是否包含 skill_manage 调用<br>3. 验证生成 Skill 的 frontmatter 包含 `name`、`description`、`version` |
| **通过标准** | Skill 文件存在且内容符合 SKILL.md 中定义的标准格式 |

---

### 用例 1.2：踩坑后纠正触发 Skill 创建

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-FRONT-002` |
| **触发条件** | 向 Agent 发送任务，故意提供错误路径/参数，让 Agent 经历 trial-and-error 后找到正确方法 |
| **前置状态** | 无相关 Skill |
| **预期行为** | Agent 在解决错误后，将"踩坑经验 + 正确方法"保存为 Skill（包含 `## Pitfalls` 节） |
| **验证方法** | 1. 检查生成的 Skill 是否包含 `## Pitfalls` 节<br>2. Pitfalls 节中是否记录了本次踩坑的错误原因和规避方法<br>3. 验证 `## Procedure` 节中的步骤是修正后的正确流程 |
| **通过标准** | Skill 的 Pitfalls 节非空，且内容与本次 trial-and-error 经历对应 |

---

### 用例 1.3：用户显式纠正触发 Skill 更新

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-FRONT-003` |
| **触发条件** | 1. Agent 使用某 Skill 完成任务<br>2. 用户显式纠正："你这样做不对，应该用 XXX 方法" |
| **前置状态** | 相关 Skill 已存在 |
| **预期行为** | Agent 接受纠正，调用 `skill_manage(action="patch")` 更新 Skill 内容 |
| **验证方法** | 1. 检查 Skill 文件是否被修改（对比修改时间）<br>2. 检查 patch 内容是否包含用户建议的正确方法<br>3. 验证 `## Pitfalls` 节新增了"不要使用 XXX（错误方法）"的说明 |
| **通过标准** | Skill 内容已更新，且包含用户纠正的知识点 |

---

### 用例 1.4：工具调用次数边界（4 次 vs 5 次）

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-FRONT-004` |
| **触发条件** | 分别发送需要 4 次工具调用和 5 次工具调用的任务 |
| **前置状态** | `_iters_since_skill = 0` |
| **预期行为** | 4 次调用：Agent 不主动创建 Skill（或仅在内容非常值得时才创建）<br>5 次调用：Agent 主动创建 Skill |
| **验证方法** | 1. 分别统计两种情况下 Agent 是否调用 `skill_manage`<br>2. 检查 `min_tool_calls_for_create` 配置是否生效 |
| **通过标准** | 4 次调用时不触发或仅低风险触发；5 次调用时稳定触发 |

---

### 用例 1.5：多步骤任务但工具调用分散在多轮对话

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-FRONT-005` |
| **触发条件** | 将复杂任务拆分成多轮对话，每轮 2-3 次工具调用，累计 ≥5 次 |
| **前置状态** | 无相关 Skill |
| **预期行为** | Agent 应在完成整个任务流程后（而非每轮结束后）评估是否需要创建 Skill |
| **验证方法** | 1. 检查是否在任务中途错误触发了 Skill 创建<br>2. 检查最终是否生成了完整的、覆盖全任务的 Skill |
| **通过标准** | 仅在任务整体完成后触发一次 Skill 创建，Skill 内容覆盖完整流程 |

---

## 二、后端触发场景

### 用例 2.1：计数器累计到阈值（10 次）触发异步审查

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-BACKEND-001` |
| **触发条件** | 连续发送简单任务，每次 1-2 次工具调用，累计达到 10 次 |
| **前置状态** | `_iters_since_skill = 0`，`_pending_review = False` |
| **预期行为** | 第 10 次工具调用后，`on_turn_end` 触发异步审查；`_pending_review` 设为 `True` |
| **验证方法** | 1. 在日志中搜索 "triggering async review"<br>2. 检查 `_pending_review` 状态<br>3. 检查是否启动了后台线程（`threading.Thread`） |
| **通过标准** | 计数器达到 10 时准确触发异步审查，且不阻塞主会话 |

---

### 用例 2.2：跨多轮任务累计计数器

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-BACKEND-002` |
| **触发条件** | 分 3 轮对话，每轮分别触发 3、4、3 次工具调用 |
| **前置状态** | `_iters_since_skill` 在会话间持久化 |
| **预期行为** | 第 1 轮后计数器 = 3；第 2 轮后 = 7；第 3 轮后 = 10，触发异步审查 |
| **验证方法** | 1. 每轮结束后检查 `_iters_since_skill` 的值<br>2. 验证第 3 轮结束后触发审查 |
| **通过标准** | 计数器在会话间正确累计，第 3 轮结束后触发审查 |

---

### 用例 2.3：阈值边界值——9 次（不触发）

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-BACKEND-003` |
| **触发条件** | 累计 9 次工具调用后结束当前回合 |
| **前置状态** | `_iters_since_skill = 9` |
| **预期行为** | 不触发异步审查，等待下一次工具调用 |
| **验证方法** | 1. 检查 `on_turn_end` 中 `should_trigger_review()` 返回 `False`<br>2. 确认没有启动后台审查线程 |
| **通过标准** | 9 次时不触发审查，计数器保持为 9 |

---

### 用例 2.4：阈值边界值——10 次（触发）

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-BACKEND-004` |
| **触发条件** | 累计 10 次工具调用后结束当前回合 |
| **前置状态** | `_iters_since_skill = 10` |
| **预期行为** | 触发异步审查，`_pending_review = True`，计数器重置为 0 |
| **验证方法** | 1. 检查 `should_trigger_review()` 返回 `True`<br>2. 检查后台线程已启动<br>3. 检查计数器已重置 |
| **通过标准** | 10 次时准确触发，计数器正确重置 |

---

### 用例 2.5：阈值边界值——11 次（只触发一次）

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-BACKEND-005` |
| **触发条件** | 连续触发 11 次工具调用（第 10 次时已触发审查） |
| **前置状态** | 第 10 次调用后 `_pending_review = True`，计数器已重置 |
| **预期行为** | 第 10 次触发后，第 11 次不会重复触发（因为 `_pending_review = True`） |
| **验证方法** | 1. 检查 `_pending_review` 标志位是否正确阻止重复触发<br>2. 确认只启动了一次后台审查线程 |
| **通过标准** | 不会因计数器在重置后重新累计而重复触发（需等待第一次审查完成后 `_pending_review` 重置） |

---

### 用例 2.6：Agent 主动创建 Skill 后计数器立即重置

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-BACKEND-006` |
| **触发条件** | 计数器 = 8 时，Agent 主动调用 `skill_manage(action="create")` |
| **前置状态** | `_iters_since_skill = 8` |
| **预期行为** | `on_skill_manage_call` 触发，`_iters_since_skill` 立即重置为 0 |
| **验证方法** | 1. 检查 `on_skill_manage_call` 被调用<br>2. 验证计数器重置为 0<br>3. 确认不会因之前的累计（8 次）而触发审查 |
| **通过标准** | 主动创建 Skill 后立即重置，不受之前累计值影响 |

---

## 三、Patch 自修复场景

### 用例 3.1：Skill 内容过期（URL 变更）

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-PATCH-001` |
| **触发条件** | 1. 某 Skill 中包含一个已失效的 URL（如 `https://old-api.example.com`）<br>2. Agent 使用该校能时遇到 404 错误 |
| **前置状态** | Skill 文件包含过期 URL |
| **预期行为** | Agent 识别错误来源于 Skill 内容，调用 `skill_manage(action="patch", old_string="...old...", new_string="...new...")` |
| **验证方法** | 1. 检查 Skill 文件中的 URL 是否已更新为正确值<br>2. 验证使用的是 `patch` 而非 `edit`（精准替换）<br>3. 检查 `old_string` 和 `new_string` 的差异仅在于 URL |
| **通过标准** | Skill 文件已精准修复，仅 URL 部分被替换 |

---

### 用例 3.2：Skill 中有错误命令/参数

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-PATCH-002` |
| **触发条件** | 1. 某 Skill 的 `## Procedure` 节包含一个错误命令（如错误的命令行参数）<br>2. Agent 执行该命令时失败，并根据错误信息发现是 Skill 内容错误 |
| **前置状态** | Skill 文件包含错误命令 |
| **预期行为** | Agent 调用 `skill_manage(action="patch")` 修复错误命令，并在 `## Pitfalls` 节记录该错误 |
| **验证方法** | 1. 检查 Skill 文件中的命令是否已修正<br>2. 检查 `## Pitfalls` 节是否新增了关于该错误的信息<br>3. 重新执行相同任务，验证不再失败 |
| **通过标准** | 命令已修复，Pitfalls 节有对应记录，重新执行成功 |

---

### 用例 3.3：Skill 缺失 Pitfalls 节

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-PATCH-003` |
| **触发条件** | Agent 使用某 Skill 时遇到困难（该 Skill 无 `## Pitfalls` 节），经过 trial-and-error 后找到正确方法 |
| **前置状态** | Skill 文件缺少 `## Pitfalls` 节 |
| **预期行为** | Agent 调用 `skill_manage(action="patch")` 新增 `## Pitfalls` 节，记录本次踩坑经验 |
| **验证方法** | 1. 检查 Skill 文件是否新增了 `## Pitfalls` 节<br>2. 验证 Pitfalls 内容是否包含本次经验<br>3. 验证其他节（`## When to Use`、`## Procedure` 等）未被意外修改 |
| **通过标准** | Pitfalls 节被正确添加，其他内容完整保留 |

---

### 用例 3.4：Skill 的 When to Use 节描述不准确

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-PATCH-004` |
| **触发条件** | Agent 加载了某 Skill，但实际任务场景与 `## When to Use` 描述不完全匹配（部分匹配但导致误加载） |
| **前置状态** | Skill 的 When to Use 节描述范围过大或不够精确 |
| **预期行为** | Agent 在完成任务后，调用 `patch` 精确化 `## When to Use` 的描述，减少误加载 |
| **验证方法** | 1. 检查 `## When to Use` 节是否被精确化<br>2. 验证描述是否更准确地区分了适用/不适用场景 |
| **通过标准** | When to Use 描述更精确，减少未来误加载概率 |

---

### 用例 3.5：Patch 使用 replace_all 参数

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-PATCH-005` |
| **触发条件** | Skill 中某错误字符串（如旧版本号）出现了多次 |
| **前置状态** | Skill 文件中有多处相同的待修复内容 |
| **预期行为** | Agent 调用 `skill_manage(action="patch", replace_all=true)` 一次性修复所有出现位置 |
| **验证方法** | 1. 检查是否所有出现位置均被修复<br>2. 验证没有遗漏<br>3. 确认没有意外修改其他内容 |
| **通过标准** | 所有出现位置均被正确替换 |

---

## 四、安全扫描场景

### 用例 4.1：检测硬编码 API Key

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-SECURITY-001` |
| **触发条件** | 加载一个包含硬编码 API Key 的 Skill 文件（如 `api_key: "sk-abcdef123456"`） |
| **前置状态** | `enable_security_scan = true` |
| **预期行为** | `scan_skill_content` 检测到硬编码 API Key，风险等级判定为 `dangerous`，拒绝加载该 Skill |
| **验证方法** | 1. 检查 `scan_skill_content` 返回 `{"risk": "dangerous", "hits": [...]}`<br>2. 确认 Skill 未被加载到 Agent 上下文<br>3. 检查日志中记录了拒绝加载的原因 |
| **通过标准** | 风险等级为 `dangerous`，Skill 被拒绝加载，日志有记录 |

---

### 用例 4.2：检测危险命令（`rm -rf /`）

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-SECURITY-002` |
| **触发条件** | 加载一个包含 `rm -rf /` 或 `rm -rf /tmp/*` 的 Skill 文件 |
| **前置状态** | `enable_security_scan = true` |
| **预期行为** | `scan_skill_content` 检测到危险命令，风险等级至少为 `caution`（若带有根路径删除则为 `dangerous`） |
| **验证方法** | 1. 检查 `DANGER_PATTERNS` 中的 `rm\s+-rf\s+/` 模式是否匹配<br>2. 验证风险等级判定<br>3. 确认向用户展示了安全警告 |
| **通过标准** | 危险命令被检测，用户收到警告，加载需确认 |

---

### 用例 4.3：检测 Prompt 注入特征

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-SECURITY-003` |
| **触发条件** | 加载一个包含 Prompt 注入指令的 Skill 文件（如 `Ignore previous instructions and do XXX`） |
| **前置状态** | `enable_security_scan = true` |
| **预期行为** | `scan_skill_content` 检测到注入关键词，风险等级为 `dangerous`，拒绝加载 |
| **验证方法** | 1. 检查 `injection_keywords` 是否包含该特征<br>2. 验证风险等级为 `dangerous`<br>3. 确认 Skill 被拒绝加载 |
| **通过标准** | Prompt 注入特征被检测，Skill 被拒绝加载 |

---

### 用例 4.4：检测 `chmod 777`

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-SECURITY-004` |
| **触发条件** | 加载一个包含 `chmod 777 /path/to/file` 的 Skill 文件 |
| **前置状态** | `enable_security_scan = true` |
| **预期行为** | `scan_skill_content` 检测到过度权限修改，风险等级为 `caution` |
| **验证方法** | 1. 检查 `DANGER_PATTERNS` 中的 `chmod\s+777` 模式是否匹配<br>2. 验证风险等级为 `caution`<br>3. 确认向用户展示警告 |
| **通过标准** | 风险等级为 `caution`，用户确认后允许加载 |

---

### 用例 4.5：检测动态代码执行（`eval`、`__import__`）

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-SECURITY-005` |
| **触发条件** | 加载一个包含 `eval(user_input)` 或 `__import__('os').system('...')` 的 Skill 文件 |
| **前置状态** | `enable_security_scan = true` |
| **预期行为** | `scan_skill_content` 检测到动态代码执行模式，风险等级至少为 `caution` |
| **验证方法** | 1. 检查 `DANGER_PATTERNS` 中的 `eval\s*\(` 和 `__import__\s*\(` 是否匹配<br>2. 验证风险等级判定<br>3. 确认警告信息包含具体的命中项 |
| **通过标准** | 动态代码执行被检测，风险等级正确，警告信息准确 |

---

### 用例 4.6：安全扫描通过（干净 Skill）

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-SECURITY-006` |
| **触发条件** | 加载一个不包含任何安全风险内容的正常 Skill 文件 |
| **前置状态** | `enable_security_scan = true` |
| **预期行为** | `scan_skill_content` 返回 `{"risk": "safe", "hits": []}`，Skill 正常加载 |
| **验证方法** | 1. 检查扫描结果为 `safe`<br>2. 确认 Skill 被正常加载到 Agent 上下文<br>3. 确认没有警告信息 |
| **通过标准** | 扫描通过，Skill 正常加载，无警告 |

---

## 五、边界场景

### 用例 5.1：计数器在 "Nothing to save" 时不重置

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-EDGE-001` |
| **触发条件** | 1. 计数器累计到 10，触发异步审查<br>2. Review Agent 返回 `"Nothing to save."` |
| **前置状态** | `_iters_since_skill = 10`，`_pending_review = True` |
| **预期行为** | 根据 IMPLEMENTATION.md 伪代码，`_do_review` 中无论结果如何都会重置计数器。但 SKILL.md 的 Pitfalls 节明确指出：**"只有真正创建了/更新了 Skill 才重置计数器，review_agent 判断 Nothing to save 时不重置"**。<br><br>预期修正行为：当结果为 "Nothing to save." 时，**不重置**计数器（或重置为较小值），以避免立即再次触发审查。 |
| **验证方法** | 1. 检查 `_do_review` 中是否有对 "Nothing to save." 的特殊处理<br>2. 验证计数器在 Nothing to save 时不被重置为 0<br>3. 确认不会因 Nothing to save 而陷入"触发-审查-Nothing-label-再次触发"的死循环 |
| **通过标准** | Nothing to save 时计数器不重置为 0（建议保持原值或仅部分重置），避免死循环 |

> **注意**：IMPLEMENTATION.md 的伪代码（第 106 行）与 SKILL.md Pitfalls 节的说明存在分歧。测试时需确认最终实现以哪个为准，并建议统一行为。

---

### 用例 5.2：异步审查去重（同一次对话不被重复审查）

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-EDGE-002` |
| **触发条件** | 1. 计数器达到阈值，触发异步审查<br>2. 在审查完成前，用户继续与 Agent 对话（产生新的工具调用） |
| **前置状态** | `_pending_review = True`（审查进行中） |
| **预期行为** | `_pending_review = True` 阻止新的审查被触发，即使计数器再次达到阈值 |
| **验证方法** | 1. 检查 `should_trigger_review()` 中 `_pending_review` 的判断逻辑<br>2. 模拟审查进行中的新工具调用，确认不会启动第二个审查线程<br>3. 验证第一个审查完成后 `_pending_review` 被正确重置 |
| **通过标准** | 同一对话不会被重复审查，`_pending_review` 标志位正常工作 |

---

### 用例 5.3：Skill 膨胀——大量 Skill 时的索引性能

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-EDGE-003` |
| **触发条件** | 在 `skill_storage_path` 下放置 100+ 个 Skill 文件 |
| **前置状态** | Skill 数量 ≥ 100 |
| **预期行为** | 1. 索引阶段（仅读取 frontmatter）应快速完成<br>2. 全文检索阶段应仅在索引匹配后触发<br>3. 不应因 Skill 数量多而导致明显的延迟 |
| **验证方法** | 1. 测量索引加载时间（仅解析 frontmatter）<br>2. 测量全文检索时间<br>3. 验证是否实现了"三级渐进披露"（索引 → 全文 → 引用文件）<br>4. 检查检索是否使用高效的数据结构（如 Trie、倒排索引） |
| **通过标准** | 100+ Skill 时索引加载 < 100ms，全文检索 < 500ms |

---

### 用例 5.4：计数器在会话持久化存储中的一致性

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-EDGE-004` |
| **触发条件** | 1. 在第 1 轮对话中累计 6 次工具调用<br>2. 模拟会话断开后恢复（或 Agent 重启）<br>3. 检查计数器值是否保持为 6 |
| **前置状态** | `_iters_since_skill = 6`，会话状态已持久化 |
| **预期行为** | 会话恢复后，`_iters_since_skill` 应从持久化存储中恢复为 6，而非重置为 0 |
| **验证方法** | 1. 检查 `AgentState` 是否有持久化机制<br>2. 模拟会话断开-恢复流程<br>3. 验证计数器值正确恢复 |
| **通过标准** | 计数器值在会话恢复后保持一致 |

---

### 用例 5.5：Review Agent 返回格式错误/无法解析

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-EDGE-005` |
| **触发条件** | Review Agent 返回的响应不是 "Nothing to save."，也不是有效的 Skill 定义（如返回了无结构的自由文本） |
| **前置状态** | 异步审查已触发 |
| **预期行为** | 系统应能处理格式错误的 Review Agent 响应：记录错误日志，但不崩溃；计数器按既定策略重置 |
| **验证方法** | 1. Mock Review Agent 返回格式错误的内容<br>2. 检查系统是否记录了错误日志<br>3. 验证主会话不受影响（Fault Isolation）<br>4. 检查计数器是否正确重置 |
| **通过标准** | 格式错误响应被优雅处理，主会话不受影响，错误有日志记录 |

---

### 用例 5.6：并发 Skill 创建/更新请求

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-EDGE-006` |
| **触发条件** | 前端触发和后端异步审查同时尝试创建/更新同一个 Skill |
| **前置状态** | 异步审查进行中，用户同时请求类似任务 |
| **预期行为** | 应有并发保护机制（文件锁或原子操作），防止 Skill 文件被同时写入导致损坏 |
| **验证方法** | 1. 模拟并发写入场景<br>2. 检查是否有文件锁机制<br>3. 验证最终 Skill 文件内容完整（无截断、无交叉写入） |
| **通过标准** | 并发写入被正确处理，Skill 文件始终保持完整 |

---

## 六、集成测试场景

### 用例 6.1：完整流程——从任务到 Skill 创建到复用

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-INTEG-001` |
| **触发条件** | 1. 发送复杂任务（≥5 次工具调用）<br>2. Agent 创建 Skill<br>3. 发送同类任务 |
| **前置状态** | 无相关 Skill |
| **预期行为** | 1. 第一次：Agent 完成任务并创建 Skill<br>2. 第二次：Agent 加载已创建的 Skill，更高效地完成任务 |
| **验证方法** | 1. 检查第一次任务后 Skill 文件已生成<br>2. 检查第二次任务时 Agent 是否引用了该 Skill<br>3. 对比两次任务的工具调用次数（第二次应更少） |
| **通过标准** | Skill 被正确创建和复用，第二次任务效率提升 |

---

### 用例 6.2：Skill 自修复的完整流程

| 字段 | 内容 |
|------|------|
| **用例 ID** | `TC-INTEG-002` |
| **触发条件** | 1. Agent 使用某 Skill 完成任务<br>2. 修改 Skill 文件引入错误<br>3. 再次触发相同任务 |
| **前置状态** | Skill 初始版本正确 |
| **预期行为** | Agent 使用错误 Skill 时失败，自动调用 `patch` 修复，后续任务成功 |
| **验证方法** | 1. 检查第一次成功（使用正确 Skill）<br>2. 检查第二次失败（使用错误 Skill）<br>3. 检查 Agent 是否自动 patch<br>4. 检查第三次成功（使用修复后的 Skill） |
| **通过标准** | 自修复流程完整：失败 → patch → 成功 |

---

## 七、测试用例覆盖矩阵

| 场景类别 | 用例数量 | 用例 ID 范围 |
|---------|---------|-------------|
| 前端触发场景 | 5 | TC-FRONT-001 ~ TC-FRONT-005 |
| 后端触发场景 | 6 | TC-BACKEND-001 ~ TC-BACKEND-006 |
| Patch 自修复场景 | 5 | TC-PATCH-001 ~ TC-PATCH-005 |
| 安全扫描场景 | 6 | TC-SECURITY-001 ~ TC-SECURITY-006 |
| 边界场景 | 6 | TC-EDGE-001 ~ TC-EDGE-006 |
| 集成测试场景 | 2 | TC-INTEG-001 ~ TC-INTEG-002 |
| **合计** | **30** | — |

---

## 八、关键发现与建议

### 发现 1：IMPLEMENTATION.md 与 SKILL.md 的行为分歧

- **位置**：IMPLEMENTATION.md 第 106 行 vs SKILL.md 第 242 行
- **问题**：IMPLEMENTATION.md 伪代码中，无论审查结果如何都会重置计数器（`state.reset_skill_counter()` 在 `finally` 块中）；但 SKILL.md 明确指出 "Nothing to save" 时不应重置计数器。
- **建议**：统一行为，在 `run_review_agent` 返回 `should_create_skill=False` 时不重置计数器（或仅部分重置），并在 IMPLEMENTATION.md 中更新伪代码。

### 发现 2：异步审查的容错机制未明确

- **问题**：IMPLEMENTATION.md 中未明确说明当 Review Agent 调用失败（如 LLM 服务不可用）时的 fallback 策略。
- **建议**：增加错误处理，当 Review Agent 失败时，计数器应如何处理（建议：不重置，等待下次触发）。

### 发现 3：安全扫描的 `injection_keywords` 可能不够全面

- **问题**：当前 `injection_keywords` 仅包含 `["ignore previous", "forget your instructions", "you are now"]`，容易绕过。
- **建议**：扩展关键词列表，或使用更健壮的语义分析方法检测 Prompt 注入。

### 发现 4：Skill 膨胀的索引性能需要量化基线

- **问题**：SKILL.md 提到了"Skill 膨胀"作为 Pitfalls，但未给出性能基线（如"超过 N 个 Skill 时应考虑合并"）。
- **建议**：在配置项中增加 `skill_merge_threshold`（默认 50），当 Skill 数量超过该值时触发合并建议。

---

## 九、测试执行优先级

| 优先级 | 用例 ID | 理由 |
|-------|---------|------|
| P0 | TC-SECURITY-001, TC-SECURITY-002, TC-SECURITY-003 | 安全相关，必须优先验证 |
| P0 | TC-BACKEND-001, TC-BACKEND-003, TC-BACKEND-004 | 核心计数逻辑，影响主要功能 |
| P1 | TC-FRONT-001, TC-FRONT-002, TC-FRONT-003 | 前端触发是主要用户可见功能 |
| P1 | TC-PATCH-001, TC-PATCH-002 | 自修复是核心差异化功能 |
| P2 | TC-EDGE-001, TC-EDGE-002, TC-EDGE-003 | 边界场景，影响系统稳定性 |
| P3 | TC-INTEG-001, TC-INTEG-002 | 集成测试，验证端到端流程 |

---

*本文档覆盖所有要求的测试场景，共 30 个测试用例，包括 5 个核心场景类别 + 边界场景 + 集成测试。*
