---
name: boss-greeting-resume
description: 批量生成岗位定制 BOSS 直聘打招呼话术，并在用户明确要求、标注“非常想去/重点岗位”、或询问简历怎么改时，给出基于岗位 JD 的简历微调建议。Use when the user provides one or more job descriptions, BOSS job screenshots/text, asks for “打招呼/开场白/投递话术/岗位定制话术”, or asks to adjust/tailor a resume for AI 产品、产品经理、UI/UX、AI Coding、内容运营、智能体、自动化、产品运营、用户运营等岗位.
---

# BOSS 打招呼与简历微调

## Core Rules

Generate practical job-application output for BOSS-style outreach. Keep the default response lightweight:

1. If the user provides ordinary JD(s), output only customized greeting messages.
2. If the user marks a role as `非常想去`, `重点岗位`, or asks for resume changes, add resume micro-tuning suggestions.
3. Do not ask the user to repeat their resume background; use the fixed profile and project rules in references.
4. Do not automate sending, clicking, login, or BOSS platform actions in this skill.
5. Do not invent achievements, metrics, project status, overseas experience, full-stack ability, or team ownership.

Before writing, read these references:

- `references/user-profile.md` for fixed candidate background.
- `references/project-rules.md` for usable projects and truth constraints.
- `references/greeting-rules.md` for greeting structure, tone, banned phrases, and output format.
- `references/resume-tuning-rules.md` only when resume micro-tuning is requested or the role is marked important.

## Workflow

### Batch Greetings

For each JD:

1. Identify company, role name, and the 2-3 most important requirements.
2. Choose only the most relevant 1-2 candidate strengths or projects.
3. Write one complete paragraph, about 130-220 Chinese characters.
4. Keep wording natural, specific, and restrained.
5. Add a short risk note only when there is an obvious hard mismatch such as degree, days onsite, location, or internship duration.

Do not output long JD analysis for normal roles.

### Important Roles

When the user marks a role as `非常想去` or `重点岗位`, output:

1. `核心看重`: the role's real priorities.
2. `最强匹配点`: the candidate's strongest matching evidence.
3. `短板/风险`: concrete risks without exaggerating.
4. `简历是否要微调`: yes/no and why.
5. `简历微调建议`: only the resume bullets or sections worth changing.
6. `打招呼`: one more precise greeting paragraph.

Keep this concise. Do not turn every role into a full consulting report.

### Resume Micro-Tuning

Use this only when requested or important-role mode is active.

Prefer minimal edits:

- Add or reorder keywords from the JD only when they are supported by the user's real experience.
- Suggest 2-5 replaceable resume bullet points, not a full resume rewrite unless the user explicitly asks.
- If the user provides an existing resume section, rewrite only the relevant lines and label them as replacements.
- If no resume text is provided, give “可新增/可强化的简历表达”, not a fake edited resume.
- Separate `可以写` from `不要写`.

Never claim the user independently owned full development, built a mature commercial product, created a complete AI evaluation system, had overseas market experience, coordinated a formal engineering team, or produced unverified metrics.

## Input Handling

The user may provide text, screenshots, or mixed notes. Extract from whatever is available:

- company
- role title
- responsibilities
- requirements
- bonus points
- internship time/location constraints
- user notes such as `普通`, `感兴趣`, `非常想去`, `重点岗位`

Ask one short question only when missing information would materially change the output.

## Output Formats

For ordinary batch roles:

```markdown
### 1. 公司名｜岗位名称
一段定制打招呼……

### 2. 公司名｜岗位名称
一段定制打招呼……
```

For important roles:

```markdown
### 公司名｜岗位名称
核心看重：……
最强匹配点：……
短板/风险：……
简历是否要微调：……
简历微调建议：
- ……
- ……
打招呼：
一段更精准的定制打招呼……
```

If the user asks only for resume micro-tuning:

```markdown
### 简历微调建议
建议强化：……
可替换表达：
- ……
- ……
不要写：
- ……
```

## Final Self-Check

Before responding, verify:

- The greeting is tailored to the JD, not generic.
- Only 1-2 strongest matching experiences are used.
- Scene-level data (e.g. total users of a product) is not misattributed to a single feature or Agent.
- No unfinished or unconfirmed project is used as completed evidence.
- No fake metrics, fake ownership, or fake overseas experience appear.
- Tool names are not over-stacked.
- The response does not default to resume changes for ordinary roles.

## 第一次使用前（开源版说明）

`references/user-profile.md` 和 `references/project-rules.md` 是空模板。先把它们改成你自己的真实背景和项目，否则技能没有素材可用。本技能只生成文字，不会登录、点击或发送任何东西。
