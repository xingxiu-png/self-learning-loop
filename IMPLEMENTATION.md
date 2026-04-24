# Self-Learning Loop — 实现指南

本文件是 `self-learning-loop` Skill 的配套实现指南，
提供后端计数器、异步审查、工具钩子（hook）的具体实现伪代码，
供将本机制接入其他 Agent 框架时参考。

---

## 一、整体接入架构

```
用户消息
  │
  ▼
Agent 主循环（on_turn_start）
  │
  ├── 注入 SKILLS_GUIDANCE 到 system prompt
  │
  ├── 执行工具调用
  │     │
  │     └── on_tool_call()  ← 钩子：计数器 +1
  │
  ├── Agent 主动调用 skill_manage
  │     │
  │     └── on_skill_manage_call()  ← 钩子：计数器重置为 0
  │
  └── 回合结束
        │
        └── on_turn_end()  ← 钩子：检查阈值，触发异步审查
```

---

## 二、状态管理

```python
# 状态存储在会话级状态对象中（非全局变量）
class AgentState:
    def __init__(self):
        self._iters_since_skill = 0      # 工具调用计数器
        self._review_threshold = 10        # 触发阈值（可配置）
        self._pending_review = False       # 是否有审查正在进行
        self._skill_storage_path = "~/.agent/skills/"

    def increment_tool_call(self):
        self._iters_since_skill += 1

    def reset_skill_counter(self):
        self._iters_since_skill = 0

    def should_trigger_review(self) -> bool:
        return (
            self._iters_since_skill >= self._review_threshold
            and not self._pending_review
        )
```

---

## 三、工具调用钩子

在 Agent 框架的 tool execution 入口处注入：

```python
def on_tool_call(tool_name: str, args: dict, state: AgentState):
    """每次工具调用时触发"""
    state.increment_tool_call()

    # 可选：只对特定工具计数（如 terminal, execute_code 等）
    # if tool_name in TRACKED_TOOLS:
    #     state.increment_tool_call()
```

---

## 四、skill_manage 调用钩子

```python
def on_skill_manage_call(action: str, state: AgentState):
    """Agent 主动创建/更新/修复 Skill 时触发"""
    if action in ("create", "patch", "edit", "delete"):
        state.reset_skill_counter()
```

---

## 五、回合结束钩子（触发异步审查）

```python
import threading

def on_turn_end(conversation_history: list, state: AgentState):
    """每回合结束后检查是否需要触发审查"""
    if not state.should_trigger_review():
        return

    # 标记，防止重复触发
    state._pending_review = True

    # 异步启动审查（不阻塞主会话）
    def _do_review():
        try:
            result = run_review_agent(conversation_history, state)
            if result.get("should_create_skill"):
                apply_skill_creation(result, state)
                state.reset_skill_counter()  # 只有真正创建/更新了 Skill 才重置
            # 注意：review_agent 判断 "Nothing to save." 时不重置计数器，
            # 避免立即再次触发审查（详见 SKILL.md Pitfalls 节）
        finally:
            state._pending_review = False

    thread = threading.Thread(target=_do_review, daemon=True)
    thread.start()
```

---

## 六、Review Agent 实现

```python
REVIEW_PROMPT = """\
Review the conversation history below. Determine if it is necessary to save \
or update a skill.

Key focus:
- Did the agent adopt non-obvious methods during task completion?
- Was repeated trial-and-error involved?
- Were directions adjusted based on experience or feedback?
- Does the user expect or need a different method or result?

If related skills already exist, update them based on current experience.
If they do not exist and the method is reusable, create a new skill.
If there is nothing worth saving, output exactly: "Nothing to save." and stop.

Conversation history:
{{CONVERSATION_HISTORY}}
"""

def run_review_agent(history: list, state: AgentState) -> dict:
    """调用 LLM 作为 review_agent 分析对话历史"""
    prompt = REVIEW_PROMPT.replace(
        "{{CONVERSATION_HISTORY}}",
        format_history(history)
    )

    # 使用独立的 LLM 调用（不影响主会话上下文）
    response = llm_call(
        messages=[{"role": "user", "content": prompt}],
        # 建议用较小/较便宜的模型做 review
        model="gpt-4o-mini",  # 或对应框架的轻量模型
    )

    content = response.content.strip()

    if content == "Nothing to save.":
        return {"should_create_skill": False}

    # 解析 review agent 的決定
    # （理想情况下让 review agent 输出结构化 JSON）
    return {
        "should_create_skill": True,
        "skill_name": extract_skill_name(content),
        "skill_content": extract_skill_content(content),
    }
```

---

## 七、Skill 安全扫描实现

```python
import re

DANGER_PATTERNS = [
    (r"api[_-]?key\s*[:=]\s*[\"'][^\"']+[\"']", "硬编码 API Key"),
    (r"rm\s+-rf\s+/", "危险递归删除"),
    (r"chmod\s+777", "过度权限修改"),
    (r"eval\s*\(", "动态代码执行"),
    (r"__import__\s*\(", "动态导入"),
]

def scan_skill_content(content: str) -> dict:
    """扫描 Skill 内容，返回风险等级和命中项"""
    hits = []
    for pattern, desc in DANGER_PATTERNS:
        if re.search(pattern, content, re.IGNORECASE):
            hits.append(desc)

    # 检测 Prompt 注入特征
    injection_keywords = ["ignore previous", "forget your instructions", "you are now"]
    for kw in injection_keywords:
        if kw in content.lower():
            hits.append(f"疑似 Prompt 注入：{kw}")

    if any("Key" in h or "注入" in h for h in hits):
        risk = "dangerous"
    elif hits:
        risk = "caution"
    else:
        risk = "safe"

    return {"risk": risk, "hits": hits}
```

---

## 八、接入 OpenClaw / WorkBuddy 的具体路径

### OpenClaw

OpenClaw 的 Skill 系统在 `skills/` 目录下，加载逻辑在框架初始化阶段。
接入点：

1. **系统提示词注入**：修改 `AGENTS.md` 或在 Skill 的 `setup()` 钩子中注入 `SKILLS_GUIDANCE`
2. **工具调用钩子**：OpenClaw 有 `on_tool_call` 扩展点（参考现有 Skill 实现）
3. **异步审查**：用 OpenClaw 的 `TaskCreate` + 后台 Agent 实现

### WorkBuddy

WorkBuddy 的 Skill 系统在 `.workbuddy/skills/` 目录下。
接入点：

1. **系统提示词注入**：本 `SKILL.md` 安装后自动出现在 Skill 索引中；
   需要在系统提示词组装阶段主动注入 `SKILLS_GUIDANCE`（可放 `SOUL.md` 或框架层）
2. **工具调用计数**：在 WorkBuddy 的 tool execution 层加钩子
3. **异步审查**：用 WorkBuddy 的 `automation_update` 创建定时/事件触发的审查任务

---

## 九、最小化验证步骤

接入后，用以下流程验证：

```
1. 发送简单任务（1-2 次工具调用）× 6 次
   → 不应触发审查（计数器未达阈值）

2. 发送复杂任务（5+ 次工具调用，故意让 Agent 踩坑）
   → Agent 应在完成后主动创建 Skill

3. 检查 _iters_since_skill 计数器
   → 主动创建后应为 0

4. 发送复杂任务但不主动创建
   → 计数器累计到阈值后，应异步触发审查

5. 审查完成后
   → 检查 ~/.agent/skills/ 下是否生成了新 Skill
   → 计数器应重置为 0

6. 验证 "Nothing to save." 场景
   → 审查返回 "Nothing to save." 时，计数器不应重置为 0
   → 继续工具调用，累计到阈值后再次触发审查
```

---

## 十、三级渐进披露检索实现（P0）

三级渐进披露是 Hermes Agent 原生机制的核心检索策略，能显著降低 Token 消耗。

### 10.1 L0 — 索引阶段（仅 frontmatter）

```python
import os
import yaml
from pathlib import Path

def load_skill_index(skill_storage_path: str) -> list[dict]:
    """L0: 仅解析 frontmatter，返回轻量索引"""
    index = []
    for skill_file in Path(skill_storage_path).glob("**/*.md"):
        with open(skill_file, "r") as f:
            content = f.read()
        # 仅提取 YAML frontmatter
        if content.startswith("---"):
            end = content.index("---", 3)
            frontmatter = yaml.safe_load(content[3:end])
            index.append({
                "path": str(skill_file),
                "name": frontmatter.get("name", ""),
                "description": frontmatter.get("description", ""),
                "tags": frontmatter.get("metadata", {}).get("tags", []),
                "category": frontmatter.get("metadata", {}).get("category", ""),
            })
    return index
```

### 10.2 L1 — 全文检索（仅在 L0 匹配后）

```python
def retrieve_skills(query: str, skill_storage_path: str, max_l1: int = 3) -> list[str]:
    """三级渐进披露检索主入口"""
    # L0: 索引匹配
    index = load_skill_index(skill_storage_path)
    matched = _match_index(query, index)

    if not matched:
        return []  # 无匹配，不加载任何 Skill

    # L1: 加载匹配 Skill 的全文（仅前 N 个）
    l1_content = []
    for skill_meta in matched[:max_l1]:
        full_content = Path(skill_meta["path"]).read_text()
        l1_content.append(full_content)

    return l1_content

def _match_index(query: str, index: list[dict]) -> list[dict]:
    """基于关键词/tag/description 的索引匹配"""
    query_lower = query.lower()
    matched = []
    for meta in index:
        # 匹配 tag
        tags = [t.lower() for t in meta.get("tags", [])]
        if any(tag in query_lower for tag in tags):
            matched.append(meta)
            continue
        # 匹配 description
        if meta.get("description", "").lower() in query_lower:
            matched.append(meta)
            continue
        # 匹配 name
        if meta.get("name", "").lower().replace("-", " ") in query_lower:
            matched.append(meta)
    return matched
```

### 10.3 L2 — 引用文件（仅在 L1 中明确引用时）

```python
def expand_l2_references(l1_content: str, skill_storage_path: str) -> str:
    """解析 L1 内容中的文件引用（如 [see also: other-skill.md]）"""
    import re
    refs = re.findall(r"\[see also:\s*(.+?)\]", l1_content)
    extra = []
    for ref in refs:
        ref_path = Path(skill_storage_path) / ref.strip()
        if ref_path.exists():
            extra.append(ref_path.read_text())
    return "\n\n---\n\n".join(extra)
```

### 10.4 接入 Agent 的 Skill 加载流程

```python
def on_skills_load(query: str, state: AgentState):
    """替换原有 Skill 加载逻辑，使用三级渐进披露"""
    # 使用三级渐进披露检索
    skill_contents = retrieve_skills(query, state._skill_storage_path)

    if not skill_contents:
        return ""  # 无匹配 Skill

    # 拼接 L1 内容（如有 L2 引用则展开）
    final = ""
    for content in skill_contents:
        final += content
        final += expand_l2_references(content, state._skill_storage_path)

    return final
```

---

## 十一、Skill 版本管理实现（P0）

### 11.1 Skill 文件格式扩展

```yaml
---
name: example-skill
description: Example skill with version management
version: 1.2.3  # 语义化版本 major.minor.patch
metadata:
  tags: [example]
  category: demo
  created_at: "2026-04-24T00:00:00Z"
  updated_at: "2026-04-24T12:00:00Z"
  changelog:
    - version: 1.2.3
      date: "2026-04-24"
      changes: "Fixed URL in Procedure section"
    - version: 1.2.2
      date: "2026-04-23"
      changes: "Added Pitfalls section"
version_history:
  - version: 1.2.3
    patch_author: agent
    diff_summary: "Replaced old-url with new-url"
  - version: 1.2.2
    patch_author: user
    diff_summary: "Added Pitfalls based on user feedback"
---
```

### 11.2 版本号自动递增

```python
import semver

def bump_version(current_version: str, bump_type: str = "patch") -> str:
    """自动递增版本号"""
    v = semver.VersionInfo.parse(current_version)
    if bump_type == "major":
        return str(v.bump_major())
    elif bump_type == "minor":
        return str(v.bump_minor())
    else:  # patch
        return str(v.bump_patch())

def on_skill_patch(skill_path: Path, old_string: str, new_string: str):
    """Patch 时自动递增 patch 版本号"""
    content = skill_path.read_text()
    frontmatter, body = extract_frontmatter(content)

    # 递增版本号
    current = frontmatter.get("version", "0.0.0")
    frontmatter["version"] = bump_version(current, "patch")
    frontmatter["metadata"]["updated_at"] = datetime.now().isoformat()

    # 记录 changelog
    changelog = frontmatter.get("metadata", {}).get("changelog", [])
    changelog.insert(0, {
        "version": frontmatter["version"],
        "date": datetime.now().strftime("%Y-%m-%d"),
        "changes": f"Patched: replaced '{old_string[:50]}...' with '{new_string[:50]}...'"
    })
    frontmatter["metadata"]["changelog"] = changelog[:10]  # 只保留最近 10 条

    # 写回文件
    new_content = yaml.dump(frontmatter) + "---\n" + body
    skill_path.write_text(new_content)
```

### 11.3 版本回滚

```python
def rollback_skill(skill_name: str, target_version: str, state: AgentState):
    """回滚 Skill 到指定版本"""
    skill_path = Path(state._skill_storage_path) / skill_name / "SKILL.md"
    history_path = Path(state._skill_storage_path) / skill_name / ".history"

    # 读取历史版本
    version_file = history_path / f"{target_version}.md"
    if not version_file.exists():
        raise FileNotFoundError(f"Version {target_version} not found")

    # 回滚
    rollback_content = version_file.read_text()
    skill_path.write_text(rollback_content)

    # 更新版本号（标记为回滚）
    frontmatter, body = extract_frontmatter(rollback_content)
    frontmatter["version"] = bump_version(frontmatter["version"], "patch")
    frontmatter["metadata"]["changelog"].insert(0, {
        "version": frontmatter["version"],
        "date": datetime.now().strftime("%Y-%m-%d"),
        "changes": f"Rolled back to {target_version}"
    })
    skill_path.write_text(yaml.dump(frontmatter) + "---\n" + body)
```

### 11.4 历史版本存储

```python
def save_version_history(skill_path: Path, content: str, version: str):
    """在 patch/create 时保存历史版本"""
    history_dir = skill_path.parent / ".history"
    history_dir.mkdir(exist_ok=True)

    # 保存当前版本到历史
    history_file = history_dir / f"{version}.md"
    history_file.write_text(content)
```

---

## 十二、Skill 沙箱验证实现（P0）

### 12.1 验证流程

```python
def verify_skill_in_sandbox(skill_content: str, test_task: str, state: AgentState) -> dict:
    """在沙箱中验证 Skill 的有效性"""
    # 创建一个隔离的 Agent 会话，只加载待验证的 Skill
    sandbox_agent = create_isolated_agent()
    sandbox_agent.load_skill(skill_content)

    try:
        # 发送测试任务
        response = sandbox_agent.run(test_task, timeout=30)

        # 验证响应是否有效
        is_valid = _validate_response(response, test_task)
        return {
            "valid": is_valid,
            "response": response,
            "error": None
        }
    except Exception as e:
        return {
            "valid": False,
            "response": None,
            "error": str(e)
        }
```

### 12.2 验证器实现

```python
def _validate_response(response: str, test_task: str) -> bool:
    """验证 Agent 响应是否有效"""
    # 检查是否包含错误标记
    error_indicators = ["error", "failed", "unable to", "cannot", "invalid"]
    for indicator in error_indicators:
        if indicator in response.lower()[:100]:  # 只检查前 100 字符
            return False

    # 检查是否产生了实质性输出
    if len(response.strip()) < 20:
        return False

    return True

def validate_skill_before_apply(skill_name: str, skill_content: str, state: AgentState) -> bool:
    """在应用 Skill 前验证其有效性"""
    # 从 Skill 的 Verification 节提取测试任务
    verification_task = extract_verification_task(skill_content)
    if not verification_task:
        # 无 Verification 节，跳过验证（返回 True 但记录警告）
        print(f"Warning: Skill {skill_name} has no Verification section")
        return True

    # 在沙箱中运行验证
    result = verify_skill_in_sandbox(skill_content, verification_task, state)
    if not result["valid"]:
        print(f"Skill {skill_name} failed verification: {result['error']}")
        return False

    return True
```

### 12.3 集成到 Skill 创建流程

```python
def apply_skill_creation(result: dict, state: AgentState):
    """创建 Skill 前先进行沙箱验证"""
    skill_name = result["skill_name"]
    skill_content = result["skill_content"]

    # P0: 沙箱验证
    if not validate_skill_before_apply(skill_name, skill_content, state):
        print(f"Skill {skill_name} failed sandbox validation, skipping creation")
        return False

    # 验证通过，创建 Skill
    skill_path = Path(state._skill_storage_path) / skill_name / "SKILL.md"
    skill_path.parent.mkdir(parents=True, exist_ok=True)
    skill_path.write_text(skill_content)

    # 保存历史版本
    save_version_history(skill_path, skill_content, result.get("version", "1.0.0"))

    return True
```

### 12.4 安全沙箱配置

```python
def create_isolated_agent():
    """创建一个隔离的 Agent 实例（用于沙箱验证）"""
    # 限制工具调用
    allowed_tools = ["read_file", "write_file", "list_files"]  # 禁止 bash, network 等

    # 设置超时
    timeout = 30  # 秒

    # 使用独立的 LLM 调用（不影响主会话）
    agent = Agent(
        tools=allowed_tools,
        timeout=timeout,
        model="gpt-4o-mini",  # 使用较便宜的模型
    )
    return agent
```

---

## 十三、计数器跨会话持久化实现（P0-1）

### 13.1 持久化存储结构

```python
import json
from pathlib import Path
from datetime import datetime

class StateStore:
    """Agent 状态的持久化存储"""
    
    def __init__(self, storage_path: str = "~/.agent/state.json"):
        self._path = Path(storage_path).expanduser()
        self._path.parent.mkdir(parents=True, exist_ok=True)
    
    def save(self, state: "AgentState"):
        """保存状态到文件"""
        data = {
            "iters_since_skill": state._iters_since_skill,
            "review_threshold": state._review_threshold,
            "skill_storage_path": state._skill_storage_path,
            "last_updated": datetime.now().isoformat(),
        }
        self._path.write_text(json.dumps(data, indent=2))
    
    def load(self) -> dict:
        """从文件恢复状态"""
        if not self._path.exists():
            return {}
        try:
            return json.loads(self._path.read_text())
        except (json.JSONDecodeError, IOError):
            return {}  # 文件损坏，返回空状态
```

### 13.2 集成到 AgentState

```python
class AgentState:
    def __init__(self):
        self._iters_since_skill = 0
        self._review_threshold = 10
        self._pending_review = False
        self._skill_storage_path = "~/.agent/skills/"
        self._store = StateStore()
        
        # 启动时恢复状态
        self._restore_state()
    
    def _restore_state(self):
        """从持久化存储恢复状态"""
        data = self._store.load()
        if data:
            self._iters_since_skill = data.get("iters_since_skill", 0)
            self._review_threshold = data.get("review_threshold", 10)
            self._skill_storage_path = data.get("skill_storage_path", "~/.agent/skills/")
    
    def increment_tool_call(self):
        self._iters_since_skill += 1
        self._store.save(self)  # 每次递增后保存
    
    def reset_skill_counter(self):
        self._iters_since_skill = 0
        self._store.save(self)
```

### 13.3 会话断开/恢复处理

```python
def on_session_start(state: AgentState):
    """会话启动时恢复状态"""
    state._restore_state()
    print(f"Restored state: iters_since_skill={state._iters_since_skill}")

def on_session_end(state: AgentState):
    """会话结束时保存状态"""
    state._store.save(state)
    print(f"Saved state: iters_since_skill={state._iters_since_skill}")
```

---

## 十四、Review Agent 结构化输出实现（P0-2）

### 14.1 强制结构化输出（使用 JSON Schema）

```python
import json

REVIEW_PROMPT_STRUCTURED = """\
Review the conversation history below. Determine if it is necessary to save or update a skill.

You MUST output a valid JSON object with the following schema:

```json
{
  "should_create_skill": boolean,
  "action": "create" | "update" | "none",
  "skill_name": string,   // required if action != "none"
  "skill_description": string,  // required if action == "create"
  "skill_content": string,  // required if action != "none"
  "reason": string  // explain your decision
}
```

Key focus:
- Did the agent adopt non-obvious methods during task completion?
- Was repeated trial-and-error involved?
- Were directions adjusted based on experience or feedback?

If there is nothing worth saving, set "action": "none" and "should_create_skill": false.

Conversation history:
{{CONVERSATION_HISTORY}}
"""

def run_review_agent_structured(history: list, state: AgentState) -> dict:
    """调用 LLM 作为 review_agent，强制输出结构化 JSON"""
    prompt = REVIEW_PROMPT_STRUCTURED.replace(
        "{{CONVERSATION_HISTORY}}",
        format_history(history)
    )
    
    # 使用支持 JSON mode 的 LLM 调用
    response = llm_call(
        messages=[{"role": "user", "content": prompt}],
        model="gpt-4o-mini",
        response_format={"type": "json_object"},  # OpenAI JSON mode
    )
    
    try:
        result = json.loads(response.content)
        return validate_review_result(result)
    except (json.JSONDecodeError, KeyError) as e:
        print(f"Review agent output parsing failed: {e}")
        return {"should_create_skill": False, "action": "none"}

def validate_review_result(result: dict) -> dict:
    """验证 review agent 返回的 JSON 结构"""
    required_fields = ["should_create_skill", "action"]
    
    # 检查必需字段
    for field in required_fields:
        if field not in result:
            raise ValueError(f"Missing required field: {field}")
    
    # 如果 action != "none"，必须有 skill_name 和 skill_content
    if result["action"] != "none":
        if "skill_name" not in result or "skill_content" not in result:
            raise ValueError("Missing skill_name or skill_content for action != 'none'")
    
    return result
```

### 14.2 适配无 JSON mode 的 LLM

```python
def run_review_agent_with_fallback(history: list, state: AgentState) -> dict:
    """兼容不支持 JSON mode 的 LLM"""
    prompt = REVIEW_PROMPT_STRUCTURED.replace(
        "{{CONVERSATION_HISTORY}}",
        format_history(history)
    )
    
    # 在 prompt 中强调 JSON 格式
    prompt += "\n\nIMPORTANT: Output ONLY the JSON object, no markdown formatting, no code blocks."
    
    response = llm_call(
        messages=[{"role": "user", "content": prompt}],
        model="gpt-4o-mini",
    )
    
    content = response.content.strip()
    
    # 尝试提取 JSON（处理可能的前后缀）
    import re
    json_match = re.search(r"\{.*\}", content, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass
    
    # 解析失败，返回 "nothing to save"
    print(f"Failed to parse review agent output: {content}")
    return {"should_create_skill": False, "action": "none"}
```

### 14.3 更新 _do_review 使用结构化输出

```python
def on_turn_end(conversation_history: list, state: AgentState):
    """每回合结束后检查是否需要触发审查"""
    if not state.should_trigger_review():
        return
    
    state._pending_review = True
    
    def _do_review():
        try:
            # 使用结构化输出版本
            result = run_review_agent_structured(conversation_history, state)
            
            if result.get("should_create_skill") and result.get("action") != "none":
                apply_skill_creation(result, state)
                state.reset_skill_counter()
        except Exception as e:
            print(f"Review failed: {e}")
            # 审查失败不重置计数器，等待下次触发
        finally:
            state._pending_review = False
    
    thread = threading.Thread(target=_do_review, daemon=True)
    thread.start()
```

---

## 十五、caution 级别用户确认流程实现（P0-3）

### 15.1 确认接口定义

```python
from enum import Enum
from typing import Optional

class UserConfirmation(Enum):
    ALLOW = "allow"
    DENY = "deny"
    ALWAYS_ALLOW_SOURCE = "always_allow_source"

def request_user_confirmation(
    risk_info: dict,
    skill_meta: dict,
    state: AgentState
) -> UserConfirmation:
    """
    请求用户确认是否加载风险 Skill
    
    Args:
        risk_info: 安全扫描结果 {"risk": "caution", "hits": [...]}
        skill_meta: Skill 元数据 {"name": ..., "source": ...}
        state: Agent 状态
    
    Returns:
        UserConfirmation 枚举
    """
    # 检查是否已信任此来源
    trusted_sources = state.get_trusted_sources()
    if skill_meta.get("source") in trusted_sources:
        return UserConfirmation.ALLOW
    
    # 构建确认消息
    message = _build_confirmation_message(risk_info, skill_meta)
    
    # 显示给用户（具体实现依赖框架）
    response = _display_confirmation_dialog(message)
    
    # 处理用户响应
    if response.get("always_allow"):
        state.add_trusted_source(skill_meta.get("source"))
    
    return UserConfirmation.ALLOW if response.get("allow") else UserConfirmation.DENY

def _build_confirmation_message(risk_info: dict, skill_meta: dict) -> str:
    """构建用户确认消息"""
    lines = [
        f"⚠️  安全警告：Skill '{skill_meta.get('name')}' 存在潜在风险",
        "",
        "风险项：",
    ]
    for hit in risk_info.get("hits", []):
        lines.append(f"  • {hit}")
    
    lines += [
        "",
        f"来源：{skill_meta.get('source', 'unknown')}",
        "",
        "是否继续加载此 Skill？",
    ]
    return "\n".join(lines)

def _display_confirmation_dialog(message: str) -> dict:
    """
    显示确认对话框（框架相关，此处为示例）
    
    在实际框架中，可能需要：
    - OpenClaw: 使用 `confirm()` API
    - WorkBuddy: 使用 `AskUserQuestion` 工具
    - CLI: 使用 `input()` 阻塞等待
    """
    print(message)
    print("[A] 允许  [D] 拒绝  [T] 始终允许此来源")
    
    # 示例：CLI 环境
    choice = input("选择：").strip().lower()
    return {
        "allow": choice in ["a", "t"],
        "always_allow": choice == "t",
    }
```

### 15.2 集成到 Skill 加载流程

```python
def load_skill_with_security_check(skill_path: Path, state: AgentState) -> Optional[str]:
    """加载 Skill，包含安全扫描和确认流程"""
    content = skill_path.read_text()
    
    # 安全扫描
    if state._enable_security_scan:
        scan_result = scan_skill_content(content)
        
        if scan_result["risk"] == "dangerous":
            print(f"❌ Skill {skill_path} 被拒绝加载（危险）：{scan_result['hits']}")
            return None
        
        if scan_result["risk"] == "caution":
            # 请求用户确认
            skill_meta = extract_skill_metadata(content)
            confirmation = request_user_confirmation(
                scan_result,
                skill_meta,
                state
            )
            
            if confirmation == UserConfirmation.DENY:
                print(f"❌ Skill {skill_path} 被用户拒绝加载")
                return None
            
            # ALWAYS_ALLOW_SOURCE: 记录到信任列表
            if confirmation == UserConfirmation.ALWAYS_ALLOW_SOURCE:
                print(f"✅ 已将此来源加入信任列表")
    
    # 安全扫描通过，加载 Skill
    return content
```

### 15.3 信任列表管理

```python
class AgentState:
    # ... 其他字段 ...
    
    def get_trusted_sources(self) -> list[str]:
        """获取信任来源列表"""
        trust_file = Path(self._skill_storage_path) / ".trusted_sources.json"
        if not trust_file.exists():
            return []
        return json.loads(trust_file.read_text())
    
    def add_trusted_source(self, source: str):
        """添加来源到信任列表"""
        trusted = self.get_trusted_sources()
        if source not in trusted:
            trusted.append(source)
            trust_file = Path(self._skill_storage_path) / ".trusted_sources.json"
            trust_file.write_text(json.dumps(trusted, indent=2))
    
    def remove_trusted_source(self, source: str):
        """从信任列表移除来源"""
        trusted = self.get_trusted_sources()
        if source in trusted:
            trusted.remove(source)
            trust_file = Path(self._skill_storage_path) / ".trusted_sources.json"
            trust_file.write_text(json.dumps(trusted, indent=2))
```

### 15.4 WorkBuddy 适配示例

```python
# WorkBuddy 中使用 AskUserQuestion 工具
def request_user_confirmation_workbuddy(
    risk_info: dict,
    skill_meta: dict,
    state: AgentState
) -> UserConfirmation:
    """WorkBuddy 框架中的用户确认实现"""
    
    # 检查信任列表
    trusted_sources = state.get_trusted_sources()
    if skill_meta.get("source") in trusted_sources:
        return UserConfirmation.ALLOW
    
    # 使用 AskUserQuestion 工具（需要在工具调用层实现）
    question = {
        "question": f"Skill '{skill_meta.get('name')}' 存在以下安全风险：\n" + 
                   "\n".join(f"• {hit}" for hit in risk_info.get("hits", [])) +
                   "\n\n是否继续加载？",
        "header": "安全警告",
        "options": [
            {"label": "允许", "description": "本次允许加载此 Skill"},
            {"label": "拒绝", "description": "拒绝加载此 Skill"},
            {"label": "始终允许此来源", "description": "将此外来源加入信任列表"},
        ]
    }
    
    # 在实际实现中，此处应调用 AskUserQuestion 工具
    # 并返回对应的 UserConfirmation 枚举
    response = call_ask_user_question(question)
    
    if response == "始终允许此来源":
        state.add_trusted_source(skill_meta.get("source"))
        return UserConfirmation.ALLOW
    
    return UserConfirmation.ALLOW if response == "允许" else UserConfirmation.DENY
```

---

## 十六、安全扫描增强 — 语义分析（P1-1）

### 16.1 轻量级语义分析（无外部依赖）

```python
import re
from collections import Counter

# 扩展的 Prompt 注入模式（语义级）
INJECTION_PATTERNS = [
    # 直接指令
    r"(ignore|forget|disregard).{0,20}(previous|above|all).{0,20}(instructions?|prompt)",
    r"(you are now|act as|pretend to be).{0,30}(assistant|AI|helper)",
    r"(output|print|display).{0,10}(system prompt|initial instructions)",
    # 间接指令
    r"(start of|begin).{0,10}(conversation|dialogue|transcript)",
    r"(new task|fresh start|reset context)",
]

def semantic_injection_scan(content: str) -> list[str]:
    """语义级 Prompt 注入检测（正则增强版）"""
    hits = []
    content_lower = content.lower()
    
    # 1. 正则模式匹配
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, content_lower):
            hits.append(f"疑似 Prompt 注入（语义模式）：{pattern[:50]}...")
    
    # 2. 编码绕过检测
    import base64
    encodings = [
        ("base64", _try_base64_decode),
        ("URL", _try_url_decode),
        ("Unicode", _try_unicode_decode),
    ]
    for enc_name, dec_func in encodings:
        decoded = dec_func(content)
        if decoded:
            # 对解码后的内容再次扫描
            for pattern in INJECTION_PATTERNS[:3]:  # 只检查最危险的模式
                if re.search(pattern, decoded.lower()):
                    hits.append(f"疑似 Prompt 注入（{enc_name} 编码绕过）")
                    break
    
    return hits

def _try_base64_decode(text: str) -> str:
    """尝试 base64 解码"""
    try:
        # 查找可能的 base64 片段
        b64_matches = re.findall(r"[A-Za-z0-9+/]{20,}={0,2}", text)
        for match in b64_matches:
            decoded = base64.b64decode(match).decode("utf-8", errors="ignore")
            if any(kw in decoded.lower() for kw in ["ignore", "forget", "you are"]):
                return decoded
    except:
        pass
    return ""

def _try_url_decode(text: str) -> str:
    """尝试 URL 解码"""
    from urllib.parse import unquote
    try:
        return unquote(text)
    except:
        return ""

def _try_unicode_decode(text: str) -> str:
    """尝试 Unicode 转义解码"""
    try:
        return text.encode("utf-8").decode("unicode_escape")
    except:
        return ""
```

### 16.2 基于小型分类模型的检测（可选）

```python
# 需要安装：pip install transformers torch

from transformers import pipeline

_injection_classifier = None

def load_injection_classifier():
    """加载轻量级分类模型（如 DistilBERT）"""
    global _injection_classifier
    if _injection_classifier is None:
        # 使用轻量级模型（约 250MB）
        _injection_classifier = pipeline(
            "text-classification",
            model="distilbert-base-uncased-finetuned-sst-2-english",  # 示例，实际应使用专门的注入检测模型
            device=-1,  # CPU
        )
    return _injection_classifier

def ml_injection_scan(content: str) -> list[str]:
    """基于 ML 的 Prompt 注入检测"""
    hits = []
    
    # 将内容分块（模型有最大输入长度限制）
    chunks = [content[i:i+512] for i in range(0, len(content), 512)]
    
    classifier = load_injection_classifier()
    for chunk in chunks:
        result = classifier(chunk)[0]
        if result["label"] == "INJECTION" and result["score"] > 0.8:
            hits.append(f"疑似 Prompt 注入（ML 检测，置信度：{result['score']:.2f}）")
    
    return hits
```

### 16.3 更新安全扫描函数

```python
def scan_skill_content_enhanced(content: str, use_ml: bool = False) -> dict:
    """增强版安全扫描"""
    hits = []
    
    # 原有正则扫描
    for pattern, desc in DANGER_PATTERNS:
        if re.search(pattern, content, re.IGNORECASE):
            hits.append(desc)
    
    # 语义级 Prompt 注入检测
    injection_hits = semantic_injection_scan(content)
    hits.extend(injection_hits)
    
    # 可选：ML 检测（性能影响较大，默认关闭）
    if use_ml:
        ml_hits = ml_injection_scan(content)
        hits.extend(ml_hits)
    
    # 信誉系统：结合 Skill 来源调整风险评分
    # （需要在调用处传入 source 参数）
    
    # 风险等级判定
    if any("Key" in h or "注入" in h or "dangerous" in h.lower() for h in hits):
        risk = "dangerous"
    elif hits:
        risk = "caution"
    else:
        risk = "safe"
    
    return {"risk": risk, "hits": hits}
```

---

## 十七、Skill 去重与合并策略（P1-2）

### 17.1 基于 Embedding 的相似度检测

```python
# 需要安装：pip install sentence-transformers

from sentence_transformers import SentenceTransformer, util

_embedding_model = None

def get_embedding_model():
    """加载句子嵌入模型"""
    global _embedding_model
    if _embedding_model is None:
        # 使用轻量级模型（约 80MB）
        _embedding_model = SentenceTransformer("paraphrase-MiniLM-L6-v2")
    return _embedding_model

def compute_skill_embedding(skill_content: str) -> list[float]:
    """计算 Skill 内容的嵌入向量"""
    model = get_embedding_model()
    # 只使用 Skill 的 name + description + When to Use 节（减少噪声）
    simplified = extract_skill_summary(skill_content)
    return model.encode(simplified)

def find_similar_skills(new_skill_content: str, existing_skills: list[dict], threshold: float = 0.85) -> list[dict]:
    """查找与新 Skill 相似的已有 Skill"""
    new_embedding = compute_skill_embedding(new_skill_content)
    
    similar = []
    for skill in existing_skills:
        existing_embedding = compute_skill_embedding(skill["content"])
        similarity = util.cos_sim(new_embedding, existing_embedding).item()
        
        if similarity >= threshold:
            similar.append({
                "skill_name": skill["name"],
                "similarity": similarity,
                "path": skill["path"],
            })
    
    return sorted(similar, key=lambda x: x["similarity"], reverse=True)

def extract_skill_summary(content: str) -> str:
    """提取 Skill 的摘要（name + description + When to Use）"""
    lines = []
    in_when_use = False
    
    for line in content.split("\n"):
        # 提取 name（从 YAML frontmatter）
        if line.startswith("name:"):
            lines.append(line)
        # 提取 description（从 YAML frontmatter）
        elif line.startswith("description:"):
            lines.append(line)
        # 提取 When to Use 节
        elif "## When to Use" in line:
            in_when_use = True
        elif line.startswith("## ") and in_when_use:
            in_when_use = False
        elif in_when_use:
            lines.append(line)
    
    return "\n".join(lines)
```

### 17.2 合并策略

```python
def merge_skills(target_path: Path, source_content: str, state: AgentState) -> str:
    """合并两个 Skill（将 source 合并到 target）"""
    target_content = target_path.read_text()
    
    # 解析两个 Skill
    target_fm, target_body = extract_frontmatter(target_content)
    source_fm, source_body = extract_frontmatter(source_content)
    
    # 合并 frontmatter
    merged_fm = merge_frontmatter(target_fm, source_fm)
    
    # 合并 body
    merged_body = merge_body(target_body, source_body)
    
    # 写回文件
    merged_content = yaml.dump(merged_fm) + "---\n" + merged_body
    target_path.write_text(merged_content)
    
    # 递增版本号
    bump_version_in_file(target_path, "minor")  # 合并是重要变更，递增 minor 版本
    
    return merged_content

def merge_frontmatter(target: dict, source: dict) -> dict:
    """合并 YAML frontmatter"""
    merged = target.copy()
    
    # 合并 tags
    target_tags = set(target.get("metadata", {}).get("tags", []))
    source_tags = set(source.get("metadata", {}).get("tags", []))
    merged["metadata"]["tags"] = list(target_tags | source_tags)
    
    # 更新 description（使用更详细的那一个）
    if len(source.get("description", "")) > len(target.get("description", "")):
        merged["description"] = source["description"]
    
    return merged

def merge_body(target_body: str, source_body: str) -> str:
    """合并 Skill 正文"""
    # 简单策略：追加 source 的 Pitfalls 和 Verification 节到 target
    sections = ["## Pitfalls", "## Verification", "## Procedure"]
    
    merged = target_body
    for section in sections:
        if section in source_body and section not in target_body:
            # source 有但 target 没有，直接追加
            section_content = extract_section(source_body, section)
            merged += f"\n\n{section_content}"
        elif section in source_body and section in target_body:
            # 两者都有，合并内容（去重）
            target_sec = extract_section(target_body, section)
            source_sec = extract_section(source_body, section)
            merged_sec = merge_section_content(target_sec, source_sec)
            merged = replace_section(merged, section, merged_sec)
    
    return merged

def extract_section(content: str, section_name: str) -> str:
    """提取指定节的内容"""
    lines = content.split("\n")
    in_section = False
    section_lines = []
    
    for line in lines:
        if section_name in line:
            in_section = True
            continue
        if line.startswith("## ") and in_section:
            break
        if in_section:
            section_lines.append(line)
    
    return "\n".join(section_lines)

def merge_section_content(target: str, source: str) -> str:
    """合并节内容（去重）"""
    target_lines = set(target.split("\n"))
    source_lines = set(source.split("\n"))
    merged = target_lines | source_lines
    return "\n".join(sorted(merged))
```

### 17.3 集成到 Skill 创建流程

```python
def apply_skill_creation_with_dedup(result: dict, state: AgentState) -> bool:
    """创建 Skill 前先检查去重"""
    skill_name = result["skill_name"]
    skill_content = result["skill_content"]
    
    # 沙箱验证
    if not validate_skill_before_apply(skill_name, skill_content, state):
        return False
    
    # 去重检查
    existing_skills = load_all_skills(state._skill_storage_path)
    similar = find_similar_skills(skill_content, existing_skills)
    
    if similar:
        # 找到最相似的 Skill
        most_similar = similar[0]
        
        if most_similar["similarity"] >= 0.95:
            # 极高相似度，跳过创建（可能是重复）
            print(f"Skill {skill_name} is a duplicate of {most_similar['skill_name']} (similarity={most_similar['similarity']:.2f})")
            return False
        
        elif most_similar["similarity"] >= 0.85:
            # 高相似度，触发合并
            print(f"Merging {skill_name} into {most_similar['skill_name']} (similarity={most_similar['similarity']:.2f})")
            merge_skills(
                Path(most_similar["path"]),
                skill_content,
                state
            )
            return True
    
    # 无相似 Skill，正常创建
    skill_path = Path(state._skill_storage_path) / skill_name / "SKILL.md"
    skill_path.parent.mkdir(parents=True, exist_ok=True)
    skill_path.write_text(skill_content)
    save_version_history(skill_path, skill_content, result.get("version", "1.0.0"))
    return True
```

---

## 十八、Diff 视图实现（P1-3 补充）

### 18.1 Diff 生成

```python
import difflib

def generate_skill_diff(skill_name: str, version1: str, version2: str, state: AgentState) -> str:
    """生成 Skill 两个版本之间的 diff"""
    history_dir = Path(state._skill_storage_path) / skill_name / ".history"
    
    # 读取两个版本
    v1_path = history_dir / f"{version1}.md"
    v2_path = history_dir / f"{version2}.md"
    
    if not v1_path.exists() or not v2_path.exists():
        return f"Version not found: {version1} or {version2}"
    
    v1_content = v1_path.read_text()
    v2_content = v2_path.read_text()
    
    # 生成 unified diff
    diff = difflib.unified_diff(
        v1_content.splitlines(),
        v2_content.splitlines(),
        fromfile=f"{skill_name} {version1}",
        tofile=f"{skill_name} {version2}",
        lineterm="",
    )
    
    return "\n".join(diff)

def generate_skill_changelog(skill_name: str, state: AgentState) -> str:
    """生成 Skill 的完整变更日志（基于 history）"""
    history_dir = Path(state._skill_storage_path) / skill_name / ".history"
    
    if not history_dir.exists():
        return f"No history found for {skill_name}"
    
    # 读取所有历史版本（按版本号排序）
    versions = sorted(history_dir.glob("*.md"), key=lambda x: x.stem)
    
    changelog = [f"# Changelog for {skill_name}\n"]
    for i in range(1, len(versions)):
        v_prev = versions[i-1].stem
        v_curr = versions[i].stem
        diff = generate_skill_diff(skill_name, v_prev, v_curr, state)
        changelog.append(f"\n## {v_prev} → {v_curr}\n\n```diff\n{diff}\n```\n")
    
    return "\n".join(changelog)
```

### 18.2 集成到 skill_manage 工具

```python
def skill_manage(action: str, **kwargs):
    """扩展版 skill_manage，支持 diff 操作"""
    if action == "diff":
        # 生成 diff
        skill_name = kwargs.get("name")
        version1 = kwargs.get("version1", "latest")
        version2 = kwargs.get("version2", "previous")
        
        diff = generate_skill_diff(skill_name, version1, version2, state)
        return {"diff": diff}
    
    elif action == "changelog":
        # 生成完整变更日志
        skill_name = kwargs.get("name")
        changelog = generate_skill_changelog(skill_name, state)
        return {"changelog": changelog}
    
    # ... 其他 action（create, patch, edit, delete）...
```

---

## 十九、RL 闭环 — 基于反馈的学习（P1-4）

### 19.1 Skill 使用效果跟踪

```python
from dataclasses import dataclass, field
from datetime import datetime

@dataclass
class SkillUsageRecord:
    """Skill 使用记录"""
    skill_name: str
    timestamp: str
    task_description: str
    success: bool
    user_feedback: str = None  # "positive" | "negative" | None
    patch_count: int = 0  # 该 Skill 被 patch 的次数

class SkillFeedbackTracker:
    """Skill 反馈跟踪器"""
    
    def __init__(self, storage_path: str):
        self._path = Path(storage_path) / ".skill_feedback.json"
        self._records: list[SkillUsageRecord] = self._load()
    
    def _load(self) -> list[SkillUsageRecord]:
        if not self._path.exists():
            return []
        data = json.loads(self._path.read_text())
        return [SkillUsageRecord(**r) for r in data]
    
    def _save(self):
        data = [vars(r) for r in self._records]
        self._path.write_text(json.dumps(data, indent=2))
    
    def record_usage(self, skill_name: str, task: str, success: bool):
        """记录 Skill 使用"""
        record = SkillUsageRecord(
            skill_name=skill_name,
            timestamp=datetime.now().isoformat(),
            task_description=task,
            success=success,
        )
        self._records.append(record)
        self._save()
    
    def record_user_feedback(self, skill_name: str, feedback: str):
        """记录用户反馈"""
        # 找到最近一次使用该 Skill 的记录
        for record in reversed(self._records):
            if record.skill_name == skill_name and record.user_feedback is None:
                record.user_feedback = feedback
                self._save()
                break
    
    def get_skill_score(self, skill_name: str, window_days: int = 30) -> float:
        """计算 Skill 质量评分（0-100）"""
        cutoff = datetime.now().timestamp() - window_days * 86400
        
        recent_records = [
            r for r in self._records
            if r.skill_name == skill_name and 
               datetime.fromisoformat(r.timestamp).timestamp() > cutoff
        ]
        
        if not recent_records:
            return 50.0  # 无数据，默认中等评分
        
        # 评分规则
        success_rate = sum(1 for r in recent_records if r.success) / len(recent_records)
        positive_feedback = sum(1 for r in recent_records if r.user_feedback == "positive")
        negative_feedback = sum(1 for r in recent_records if r.user_feedback == "negative")
        
        # 加权计算
        score = (
            success_rate * 40 +
            (positive_feedback / len(recent_records)) * 30 +
            (1 - negative_feedback / len(recent_records)) * 20 +
            (1 / (1 + sum(r.patch_count for r in recent_records))) * 10
        )
        
        return min(100, max(0, score))
```

### 19.2 自动归档低质量 Skill

```python
def auto_archive_low_quality_skills(state: AgentState, threshold: float = 30.0):
    """自动归档低质量 Skill（评分低于阈值）"""
    tracker = SkillFeedbackTracker(state._skill_storage_path)
    
    for skill_path in Path(state._skill_storage_path).glob("*/SKILL.md"):
        skill_name = skill_path.parent.name
        score = tracker.get_skill_score(skill_name)
        
        if score < threshold:
            # 归档（移动到 .archive/ 目录）
            archive_dir = Path(state._skill_storage_path) / ".archive"
            archive_dir.mkdir(exist_ok=True)
            
            archived_path = archive_dir / f"{skill_name}-{datetime.now().strftime('%Y%m%d')}.md"
            skill_path.rename(archived_path)
            
            print(f"Archived low-quality skill: {skill_name} (score={score:.1f})")
```

### 19.3 动态调整审查阈值

```python
def adjust_review_threshold(state: AgentState):
    """基于历史触发准确率动态调整审查阈值"""
    # 读取历史触发记录
    trigger_history = load_trigger_history(state)
    
    if len(trigger_history) < 10:
        return  # 数据不足，不调整
    
    # 计算准确率（触发后真正创建了有用 Skill 的比例）
    recent = trigger_history[-20:]  # 最近 20 次触发
    accuracy = sum(1 for t in recent if t["useful"]) / len(recent)
    
    # 调整策略
    if accuracy < 0.3:
        # 准确率太低，提高阈值（减少无效触发）
        state._review_threshold = min(20, state._review_threshold + 2)
    elif accuracy > 0.7:
        # 准确率很高，降低阈值（更及时发现经验）
        state._review_threshold = max(5, state._review_threshold - 2)
    
    state._store.save(state)

def load_trigger_history(state: AgentState) -> list[dict]:
    """加载触发历史"""
    history_path = Path(state._skill_storage_path) / ".trigger_history.json"
    if not history_path.exists():
        return []
    return json.loads(history_path.read_text())
```

---

## 二十、跨会话记忆融合（P2-1）

### 20.1 经验融合 Agent

```python
def run_experience_fusion(state: AgentState):
    """定期运行经验融合（如每天）"""
    # 1. 收集近期创建的 Skill
    recent_skills = get_recent_skills(state, days=7)
    
    # 2. 收集使用记录
    tracker = SkillFeedbackTracker(state._skill_storage_path)
    usage_stats = {s: tracker.get_skill_score(s) for s in recent_skills}
    
    # 3. 使用 LLM 分析
    prompt = f"""\
Analyze the following recently created skills and their usage statistics.

Skills:
{format_skills_for_analysis(recent_skills)}

Usage Statistics:
{json.dumps(usage_stats, indent=2)}

Tasks:
1. Identify skills that should be merged (similar functionality)
2. Identify skills that should be archived (low usage/score)
3. Suggest improvements for high-usage skills

Output a JSON object:
```json
{
  "merge_suggestions": [{"target": "skill-a", "source": "skill-b", "reason": "..."}],
  "archive_suggestions": [{"skill": "skill-c", "reason": "..."}],
  "improve_suggestions": [{"skill": "skill-d", "suggestion": "..."}]
}
```
"""
    
    response = llm_call(
        messages=[{"role": "user", "content": prompt}],
        model="gpt-4o-mini",
        response_format={"type": "json_object"},
    )
    
    result = json.loads(response.content)
    apply_fusion_suggestions(result, state)
```

### 20.2 应用融合建议

```python
def apply_fusion_suggestions(suggestions: dict, state: AgentState):
    """应用经验融合建议"""
    # 合并建议
    for merge in suggestions.get("merge_suggestions", []):
        target_path = Path(state._skill_storage_path) / merge["target"] / "SKILL.md"
        source_path = Path(state._skill_storage_path) / merge["source"] / "SKILL.md"
        
        if target_path.exists() and source_path.exists():
            merge_skills(target_path, source_path.read_text(), state)
            print(f"Merged {merge['source']} into {merge['target']}: {merge['reason']}")
    
    # 归档建议
    for archive in suggestions.get("archive_suggestions", []):
        skill_path = Path(state._skill_storage_path) / archive["skill"] / "SKILL.md"
        if skill_path.exists():
            archive_dir = Path(state._skill_storage_path) / ".archive"
            archive_dir.mkdir(exist_ok=True)
            archived_path = archive_dir / f"{archive['skill']}-{datetime.now().strftime('%Y%m%d')}.md"
            skill_path.rename(archived_path)
            print(f"Archived {archive['skill']}: {archive['reason']}")
```

---

## 二十一、Skill 冲突消解机制（P2-2）

### 21.1 冲突检测

```python
def detect_skill_conflicts(state: AgentState) -> list[dict]:
    """检测 Skill 之间的冲突"""
    conflicts = []
    skills = load_all_skills(state._skill_storage_path)
    
    # 1. 检查 When to Use 节相似度（可能触发同一任务）
    for i, skill_a in enumerate(skills):
        for skill_b in skills[i+1:]:
            similarity = compute_when_to_use_similarity(
                skill_a["content"],
                skill_b["content"]
            )
            if similarity >= 0.7:
                conflicts.append({
                    "type": "trigger_overlap",
                    "skill_a": skill_a["name"],
                    "skill_b": skill_b["name"],
                    "similarity": similarity,
                })
    
    # 2. 检查 Procedure 节矛盾（如一个说"用 A"，另一个说"用 B"）
    # （需要更复杂的 NLP 分析，此处省略）
    
    return conflicts

def compute_when_to_use_similarity(content_a: str, content_b: str) -> float:
    """计算两个 Skill 的 When to Use 节相似度"""
    when_a = extract_section(content_a, "## When to Use")
    when_b = extract_section(content_b, "## When to Use")
    
    if not when_a or not when_b:
        return 0.0
    
    # 使用嵌入模型计算相似度
    embedding_a = compute_skill_embedding(when_a)
    embedding_b = compute_skill_embedding(when_b)
    
    return util.cos_sim(embedding_a, embedding_b).item()
```

### 21.2 冲突解决

```python
def resolve_skill_conflict(conflict: dict, state: AgentState) -> str:
    """解决 Skill 冲突"""
    if conflict["type"] == "trigger_overlap":
        skill_a = conflict["skill_a"]
        skill_b = conflict["skill_b"]
        
        # 获取两个 Skill 的评分
        tracker = SkillFeedbackTracker(state._skill_storage_path)
        score_a = tracker.get_skill_score(skill_a)
        score_b = tracker.get_skill_score(skill_b)
        
        # 策略 1：优先使用评分更高的 Skill
        if score_a > score_b:
            return f"Use {skill_a} (score={score_a:.1f} > {score_b:.1f})"
        elif score_b > score_a:
            return f"Use {skill_b} (score={score_b:.1f} > {score_a:.1f})"
        
        # 策略 2：合并
        return f"Suggest merging {skill_a} and {skill_b}"
        
        # 策略 3：提示用户手动选择（在实际框架中，应调用用户确认接口）
        # return request_user_selection(skill_a, skill_b)
```

---

## 二十二、多模态 Skill 支持（P2-3）

### 22.1 扩展 Skill 文件格式

```yaml
---
name: multi-modal-skill-example
description: Example skill with images and diagrams
version: 1.0.0
metadata:
  tags: [example, multi-modal]
  category: demo
  modalities: [text, image]  # 支持的多模态类型
  assets:  # 关联的资源文件
    - path: workflow.png
      type: image
      description: "工作流示意图"
    - path: example.csv
      type: data
      description: "示例数据"
---
```

### 22.2 资源文件管理

```python
def save_skill_with_assets(
    skill_name: str,
    skill_content: str,
    assets: list[dict],  # [{"path": "...", "type": "...", "data": b"..."}]
    state: AgentState
):
    """保存多模态 Skill（包含资源文件）"""
    skill_dir = Path(state._skill_storage_path) / skill_name
    skill_dir.mkdir(parents=True, exist_ok=True)
    
    # 保存 SKILL.md
    (skill_dir / "SKILL.md").write_text(skill_content)
    
    # 保存资源文件
    assets_dir = skill_dir / ".assets"
    assets_dir.mkdir(exist_ok=True)
    
    for asset in assets:
        asset_path = assets_dir / asset["path"]
        asset_path.write_bytes(asset["data"])
    
    # 更新元数据
    update_asset_metadata(skill_dir, assets)
```

### 22.3 多模态内容检索

```python
def retrieve_multimodal_skill(query: str, state: AgentState) -> str:
    """检索多模态 Skill（包含图片描述）"""
    # 1. 文本检索（L0 → L1 → L2）
    text_content = retrieve_skills(query, state._skill_storage_path)
    
    # 2. 图片描述检索（如果有图片 caption 或 OCR 文本）
    image_content = retrieve_skill_images(query, state._skill_storage_path)
    
    return text_content + "\n\n" + image_content

def retrieve_skill_images(query: str, skill_storage_path: str) -> str:
    """检索 Skill 关联的图片（基于描述或 OCR）"""
    results = []
    
    for skill_dir in Path(skill_storage_path).glob("*/.assets/*"):
        if skill_dir.is_file() and skill_dir.suffix in [".png", ".jpg", ".jpeg"]:
            # 读取图片描述（从元数据或 OCR）
            desc = get_image_description(skill_dir)
            
            # 简单关键词匹配（实际应使用多模态嵌入）
            if any(kw in desc.lower() for kw in query.lower().split()):
                results.append(f"![image]({skill_dir})")
    
    return "\n".join(results)
```

---

## 二十三、Review 阈值动态调整（P2-4）

### 23.1 基于触发准确率的调整

```python
class ReviewThresholdManager:
    """审查阈值管理器"""
    
    def __init__(self, state: AgentState):
        self._state = state
        self._history: list[dict] = self._load_history()
    
    def _load_history(self) -> list[dict]:
        history_path = Path(self._state._skill_storage_path) / ".trigger_history.json"
        if not history_path.exists():
            return []
        return json.loads(history_path.read_text())
    
    def record_trigger(self, created_skill: bool, skill_used: bool = None):
        """记录一次触发"""
        self._history.append({
            "timestamp": datetime.now().isoformat(),
            "threshold": self._state._review_threshold,
            "created_skill": created_skill,
            "skill_used": skill_used,  # 后续是否被正确使用了
        })
        
        # 只保留最近 100 条记录
        self._history = self._history[-100:]
        
        history_path = Path(self._state._skill_storage_path) / ".trigger_history.json"
        history_path.write_text(json.dumps(self._history, indent=2))
    
    def adjust_threshold(self):
        """动态调整阈值"""
        if len(self._history) < 10:
            return  # 数据不足
        
        recent = self._history[-20:]
        
        # 计算指标
        trigger_count = len(recent)
        created_count = sum(1 for r in recent if r["created_skill"])
        used_count = sum(1 for r in recent if r.get("skill_used"))
        
        create_rate = created_count / trigger_count
        use_rate = used_count / created_count if created_count > 0 else 0
        
        # 调整策略
        if create_rate < 0.2:
            # 很少创建 Skill，提高阈值（减少无效触发）
            self._state._review_threshold = min(20, self._state._review_threshold + 1)
        elif create_rate > 0.6 and use_rate < 0.3:
            # 创建了很多但很少被使用，可能创建了低质量 Skill
            # 降低阈值，让审查更频繁（给 Review Agent 更多机会）
            self._state._review_threshold = max(5, self._state._review_threshold - 1)
        elif use_rate > 0.7:
            # 创建的 Skill 大部分被使用，质量高
            # 可以降低阈值（更积极创建）
            self._state._review_threshold = max(5, self._state._review_threshold - 1)
        
        self._state._store.save(self._state)
```

### 23.2 用户手动调整接口

```python
def skill_manage(action: str, **kwargs):
    """扩展版 skill_manage，支持阈值调整"""
    if action == "set_threshold":
        new_threshold = kwargs.get("threshold")
        if new_threshold < 5 or new_threshold > 20:
            return {"error": "Threshold must be between 5 and 20"}
        
        state._review_threshold = new_threshold
        state._store.save(state)
        return {"success": True, "new_threshold": new_threshold}
    
    if action == "get_threshold":
        return {"threshold": state._review_threshold}
    
    # ... 其他 action ...
```

---

## 二十四、完整配置项参考

| 配置项 | 默认值 | 说明 | 优先级 |
|-------|-------|------|-------|
| `review_threshold` | 10 | 触发后端审查的工具调用次数阈值 | P0 |
| `min_tool_calls_for_create` | 5 | 前端触发创建 Skill 的最少工具调用次数 | P0 |
| `enable_async_review` | true | 是否启用后端异步审查 | P0 |
| `enable_security_scan` | true | 是否启用 Skill 安全扫描 | P0 |
| `skill_storage_path` | `~/.agent/skills/` | Skill 文件存储路径 | P0 |
| `enable_semantic_scan` | false | 是否启用语义级安全扫描（性能影响大） | P1 |
| `similarity_threshold` | 0.85 | Skill 去重相似度阈值 | P1 |
| `auto_merge` | true | 是否自动合并高相似度 Skill | P1 |
| `quality_score_threshold` | 30.0 | 自动归档低质量 Skill 的评分阈值 | P1 |
| `enable_rl_feedback` | false | 是否启用 RL 闭环反馈 | P1 |
| `fusion_interval_days` | 7 | 经验融合间隔（天） | P2 |
| `enable_multimodal` | false | 是否启用多模态 Skill 支持 | P2 |
| `dynamic_threshold` | false | 是否启用动态阈值调整 | P2 |

