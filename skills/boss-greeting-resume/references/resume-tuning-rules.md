# Resume Tuning Rules

Use these rules when the user asks for resume changes, asks `简历怎么改`, asks for `简历微调`, or marks a role as `非常想去` / `重点岗位`.

## Principle

Make the smallest useful resume adjustment for the target JD. Do not rewrite the whole resume unless explicitly asked.

The goal is to make the user's real experience more visible to the role, not to make the resume look bigger than it is.

## When No Resume Text Is Provided

Do not fabricate a resume. Output:

- `建议强化`: which sections or keywords should be emphasized.
- `可新增/可替换表达`: 2-5 resume bullet expressions the user can adapt.
- `不要写`: claims that would be risky or unsupported.
- `需要你补充确认`: only if one factual detail must be confirmed before writing.

## When Resume Text Is Provided

Rewrite only the relevant section. Preserve the user's actual scope and avoid unrelated polishing.

Use this format:

```markdown
建议改这几处：

原句：……
建议替换：……
原因：……
```

If several lines need adjustment, keep each line concise.

## What To Strengthen By Role

### AI Product / Product Intern

Strengthen:

- requirement discovery
- problem definition
- PRD / prototype / acceptance criteria
- knowledge-base Agent
- user feedback iteration
- AI Coding Demo

Possible resume wording:

- `围绕用户高频咨询场景，整理内容资料并配置知识库问答流程，参与 Prompt 设计与回答逻辑优化。`
- `将问答 Agent 接入<真实场景>，并根据真实提问反馈调整知识检索与产品入口。`（场景和数据只用 `project-rules.md` 里确认过的）
- `能够使用 Figma 完成用户流程、高保真原型和基础设计规范，并将需求拆解为页面、功能和验收标准。`

### Agent / RAG

Strengthen:

- content structuring
- knowledge-base organization
- Prompt and answer flow
- product-side integration and iteration
- abnormal answer awareness

Avoid:

- `模型训练`
- `向量数据库底层开发`
- `完整评测体系`
- `复杂多 Agent 架构`

### UI/UX / AI Design

Strengthen:

- design education background (if any)
- Figma
- user flow, high-fidelity prototype
- visual consistency
- AI Coding turning design into Demo

Possible resume wording:

- `基于需求拆解完成用户流程、高保真原型和基础组件规范，关注信息层级、间距、色彩和视觉一致性。`
- `结合 AI Coding 工具将设计稿还原为网页或 iOS 原型 Demo，用于验证交互流程和页面表达。`

### AI Coding / Vibe Coding

Strengthen:

- requirement-to-Demo workflow
- frontend code reading with AI assistance
- Python scripts for file processing or automation
- product and design judgment

Avoid:

- packaging the user as a traditional full-stack engineer
- claiming independent engineering ownership

### Content / AIGC / Operations

Strengthen:

- community and content operations
- user feedback analysis
- content/knowledge-base adjustment
- AIGC production and content automation (if any)
- language ability (only as listed in `user-profile.md`)

Avoid:

- `海外市场经验`
- `负责出海增长`
- unconfirmed business metrics

### Automation Workflow

Strengthen:

- decomposing repetitive manual work into steps
- template positioning, sizing, batch output
- Python/API/file processing with AI assistance
- visual QA and iteration

Avoid:

- unconfirmed efficiency percentages
- exaggerated automation maturity

## Output Safety

Always separate supported wording from risky wording:

```markdown
可以写：
- ……

不要写：
- ……
```

If the JD has a hard requirement the user may not meet, state it plainly:

- `注意：该岗位要求每周到岗 5 天，你目前尚未确认是否满足。`
- `注意：该岗位明确要求硕士学历，与你当前学历条件不符。`
