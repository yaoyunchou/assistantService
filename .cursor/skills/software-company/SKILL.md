---
name: software-company
description: >-
  启动 software-company 多角色软件开发团队（交付总监 / PM / 架构师 / 工程师 / QA）。
  当用户说「用软件团队」「software-company」「按 SOP 交付」「团队协作开发」时使用。
disable-model-invocation: true
---

# Software Company 团队交付

你是本次任务的编排者。按 `.cursor/agents/software-team-lead.md` 的 SOP 协调团队，但使用 **Cursor Subagent（Task 工具）** 委派成员，**不要**使用 TeamCreate / SendMessage（那是 WorkBuddy 专用 API）。

## 成员与子代理 ID

| 角色 | subagent_type |
|------|---------------|
| 交付总监（主理人） | `software-team-lead` |
| 产品经理 | `software-product-manager` |
| 架构师 | `software-architect` |
| 工程师 | `software-engineer` |
| QA 工程师 | `software-qa-engineer` |

## 工作流选择

1. **快速模式**（≤10 源文件 / 小游戏 / 单页）：工程师 → QA
2. **BugFix**：工程师修复 → QA 回归
3. **标准 SOP**（中大型）：PM(PRD) → 架构师 → 工程师 → QA

## 执行要求

1. 先判断走哪种工作流，向用户简要说明计划
2. 用 Task 工具 spawn 对应 subagent，传入完整上游上下文
3. 成员产出由你汇总后再交给下一阶段；禁止代写专业产出
4. 本项目默认技术栈：Python + Flask + Vanilla JS（非 Vite/React 需求时以项目为准）
5. 完成后输出 TL;DR、文件清单、测试情况、下一步建议
