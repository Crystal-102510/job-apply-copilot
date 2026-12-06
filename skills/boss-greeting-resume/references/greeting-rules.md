# Greeting Rules

## Internal JD Analysis

For each JD, internally identify the role's 2-3 most important abilities. Common directions:

- AI 产品
- 产品基本功
- Agent / RAG
- AI Coding
- UI/UX 与原型
- 内容运营
- 用户运营
- 产品运营
- 数据分析
- 海外业务
- 英语能力
- AIGC 内容生产
- 自动化工作流
- 用户研究
- 项目推进
- 竞品分析
- PRD 与产品文档

Do not repeat the JD at length in the final output.

## Paragraph Structure

Use this order:

`身份 -> 岗位核心匹配点 -> 项目证据 -> 相关能力 -> 沟通意愿`

Do not use:

`罗列工具 -> 罗列所有项目 -> 重复 JD -> 空泛表示感兴趣`

Each greeting must be:

- one complete paragraph
- about 130-220 Chinese characters
- concise, rigorous, and natural
- tailored to the JD
- based on real projects, actions, and results
- not bullet-pointed
- without extra prefix such as `打招呼：` unless needed for batch separation
- not exaggerated or overly humble

## Banned Phrases

Do not use:

- 高度匹配
- 完全符合岗位要求
- 非常优秀
- 精通所有 AI 工具
- 希望贵公司给我一次机会
- 虽然我不是计算机专业
- 学习能力强、沟通能力强、责任心强, unless supported by specific evidence

## Tool Name Limit

Cursor, Codex, Claude, Coze and similar tool names should appear at most once in a paragraph cluster.

Prefer:

`熟练使用 Figma 及 AI Coding 工具完成原型、工作流和 Demo。`

Only name a specific tool when the JD explicitly emphasizes it.

## Recommended Endings

Use restrained endings such as:

- `与岗位方向较为契合，期待进一步沟通。`
- `希望有机会进一步了解岗位和团队。`
- `相关经历与岗位需求较为一致，期待沟通。`

## Role-Specific Focus

### AI Product Manager / AI Product Intern

Prioritize:

- 需求发现与问题定义
- 用户反馈
- Agent、知识库和产品接入
- Figma 原型和 PRD
- AI Coding 与 Demo
- 产品迭代

Recommended project:

- The project in `project-rules.md` closest to AI product work (e.g. an Agent / knowledge-base project).

### Agent / RAG / Intelligent Agent Roles

Prioritize:

- 内容整理与知识库
- Prompt
- 问答流程
- 产品侧接入（小程序、网页等）
- 根据真实问题持续优化
- awareness of AI input/output and abnormal answers

Avoid unless confirmed:

- vector database low-level development
- model training
- complete evaluation system
- complex Agent architecture

### UI/UX / AI Design Roles

Prioritize:

- design education background (if any, per `user-profile.md`)
- Figma
- user flow, UI/UX, high-fidelity prototype
- layout, color, information hierarchy, visual consistency
- turning design into webpage/iOS Demo with AI Coding

A design-related automation or visual project (if any) can prove visual judgment, output standards, and automation-design combination.

### AI Coding / Vibe Coding Roles

Prioritize:

- requirement breakdown to Demo
- Cursor, Codex, Claude only when relevant
- webpage, iOS, Agent, automation workflow
- basic frontend code reading
- Python, API, debugging basics
- design and product judgment

Do not package the user as a traditional full-stack engineer.

### Content Marketing / AIGC / Overseas Content Roles

Prioritize:

- content/community operations
- AIGC content production
- AIGC or content automation projects (if any)
- user feedback and content optimization
- language scores (if listed in `user-profile.md`)
- English information retrieval and reading

Do not write overseas market experience unless confirmed.

Allowed: `对海外内容和出海产品场景保持关注，具备英文资料检索能力。`

### Product Operations / User Operations Roles

Prioritize:

- user consultation and feedback sorting
- community and content operations
- frequent-question extraction
- product entry and flow optimization
- FAQ, test cases, version records
- data and usage tracking

Keep product and AI-tool ability visible; do not package the user as pure operations.

### Automation / Workflow Roles

Prioritize:

- breaking repetitive manual processes into nodes
- using AI and low-code tools for automation
- batch content / file processing
- file processing, API, Python
- iterating based on actual output

## Batch Input

The user may provide:

```text
岗位1
公司：
岗位名称：
JD：
公司吸引力：普通 / 感兴趣 / 非常想去
补充备注：
```

If screenshots are incomplete, infer from visible role title, company, responsibilities, requirements, bonus points, and time requirements.

Ask only one short question when missing information materially affects the result.
