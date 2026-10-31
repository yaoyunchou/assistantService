# Software Company 多智能体团队

来源：`C:\Users\yao\.workbuddy\plugins\marketplaces\experts\plugins\software-company`（v1.1.0）

> **注意**：`plugin.json` 是 WorkBuddy/CodeBuddy 的 team 插件元数据，Cursor **不会**自动加载它，因此界面上不会出现 WorkBuddy 那种「团队插件」入口。

## 在 Cursor 里怎么用

### 方式一：斜杠命令（推荐）

在 Agent 聊天框（`Ctrl+I`）输入：

```text
/software-company 帮我实现 XXX 功能
```

对应 skill：`.cursor/skills/software-company/SKILL.md`

### 方式二：直接调用主理人

```text
/software-team-lead 按团队 SOP 交付：<你的需求>
```

### 方式三：单独调用某个角色

```text
/software-engineer 修复 notify.py 里的 @ 用户问题
/software-architect 评审拼多多模块架构
```

### 查看是否已加载

1. 打开 **Customize**（自定义）
2. 在 **Subagents** 区域确认以下 5 个 agent 可见
3. 在 **Skills** 区域确认 `software-company` 可见

若看不到，执行 **Developer: Reload Window** 重载窗口。

## 团队成员

| Agent ID | 角色 | 文件 |
|----------|------|------|
| `software-team-lead` | 交付总监（齐活林） | `.cursor/agents/software-team-lead.md` |
| `software-product-manager` | 产品经理（许清楚） | `.cursor/agents/software-product-manager.md` |
| `software-architect` | 架构师（高见远） | `.cursor/agents/software-architect.md` |
| `software-engineer` | 工程师（寇豆码） | `.cursor/agents/software-engineer.md` |
| `software-qa-engineer` | QA 工程师（严过关） | `.cursor/agents/software-qa-engineer.md` |

## 工作流

- **快速模式**：小型需求（≤10 个源文件）→ 工程师 → QA
- **BugFix**：明确 Bug → 工程师修复 → QA 回归
- **标准 SOP**：中大型需求 → PM(PRD) → 架构师 → 工程师 → QA

## WorkBuddy vs Cursor 差异

| 能力 | Cursor | WorkBuddy |
|------|--------|-----------|
| `/software-company` | ✅ 通过 skill（本项目已配置） | ✅ 原生 team 插件 |
| `/software-team-lead` 等 | ✅ subagent | 视环境而定 |
| `TeamCreate` / `SendMessage` | ❌ | ✅ |
| `plugin.json` 团队 UI | ❌ 仅文档 | ✅ |
