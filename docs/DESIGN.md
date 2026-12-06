# DESIGN.md

> 把复杂的岗位投递变成一张可以快速判断、明确勾选、放心执行的工作台。

## 1. Visual Theme & Atmosphere

**Style**: Calm Operations Desk
**Keywords**: 清晰、克制、信息密度、纸张白、墨色、信号色、可审计、专注
**Tone**: 专业但不冷漠 — NOT 炫技、花哨、营销 SaaS
**Feel**: 像一张整理好的求职工作台，而不是一个让人学习半天的后台系统。

**Interaction Tier**: L1 精致静态
**Dependencies**: CSS only + 原生 JavaScript

## 2. Color Palette & Roles

```css
:root {
  --bg: #f4f1eb;
  --surface: #fffdf8;
  --surface-alt: #eeeae2;
  --surface-hover: #f8f2e8;
  --border: #d9d2c7;
  --border-hover: #a99d8d;
  --text: #272522;
  --text-secondary: #6c665d;
  --text-tertiary: #948b7e;
  --accent: #1f6f68;
  --accent-hover: #165750;
  --bg-rgb: 244, 241, 235;
  --accent-rgb: 31, 111, 104;
  --success: #2f7d58;
  --error: #b7473f;
  --warning: #a86e1f;
  --info: #416e9c;
}
```

**Color Rules:**

- 所有颜色必须使用 CSS 变量，组件内禁止硬编码颜色。
- 绿色只代表可投、已确认或成功，不作为装饰色滥用。
- 红色只代表阻断、失败或危险，不用来制造视觉焦虑。
- 任职要求风险使用浅黄色背景和深色文字，保证可读性。

## 3. Typography Rules

**Font Stack:**

```css
@import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=Noto+Sans+SC:wght@400;500;600;700&display=swap');
```

| Role | Font | Size | Weight | Line Height | Letter Spacing |
|---|---|---:|---:|---:|---:|
| Page title | Noto Sans SC | 24px | 700 | 1.35 | 0.02em |
| Section title | Noto Sans SC | 18px | 700 | 1.45 | 0.02em |
| Table body | Noto Sans SC | 14px | 400 | 1.7 | 0.02em |
| Requirement body | Noto Sans SC | 15px | 400 | 1.8 | 0.02em |
| Label | Noto Sans SC | 12px | 600 | 1.5 | 0.04em |
| Status / IDs | DM Mono | 12px | 500 | 1.5 | 0 |

**Typography Rules:**

- 长 JD 任职要求字号不低于 15px，行高不低于 1.8。
- 表头使用 12px 大写感标签，正文保持 14-15px。
- **NEVER use**：纯英文系统字体作为中文主字体、超细字重、渐变文字、装饰性手写字体。

**Text Decoration:**

- 页面标题不使用渐变和投影。
- 状态标签使用颜色和边框表达，不依靠大字号或阴影。

## 4. Component Stylings

### Buttons

```css
.button {
  min-height: 40px;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0 16px;
  background: var(--surface);
  color: var(--text);
  cursor: pointer;
  transition: border-color .16s ease, background .16s ease, transform .16s ease;
}
.button:hover { border-color: var(--border-hover); background: var(--surface-hover); }
.button:active { transform: translateY(1px); }
.button:focus-visible { outline: 3px solid rgba(var(--accent-rgb), .25); outline-offset: 2px; }
.button:disabled { cursor: not-allowed; opacity: .45; }
.button--primary { border-color: var(--accent); background: var(--accent); color: var(--surface); }
.button--primary:hover { border-color: var(--accent-hover); background: var(--accent-hover); }
```

### Cards

```css
.panel {
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--surface);
  box-shadow: 0 8px 24px rgba(39, 37, 34, .05);
}
.panel:hover { border-color: var(--border-hover); }
```

### Table rows

```css
.job-row { border-top: 1px solid var(--border); background: var(--surface); }
.job-row:hover { background: var(--surface-hover); }
.job-row:has(input:checked) { background: rgba(var(--accent-rgb), .06); }
.job-row.is-blocked { opacity: .62; }
```

### Tags / Badges

```css
.badge { border: 1px solid currentColor; border-radius: 999px; padding: 3px 8px; font-size: 12px; }
.badge--apply { color: var(--success); }
.badge--caution { color: var(--warning); }
.badge--blocked { color: var(--error); }
.badge--contacted { color: var(--text-tertiary); }
```

### Requirement block

任职要求不做摘要，表格中直接展示原始结构化文本，支持展开、收起和复制。

- 展示前清理「微信扫码分享」、「举报」等 BOSS 页面控件文字，它们不属于 JD。
- 「职位描述」、「岗位职责」、「任职要求」、「加分项」等标题单独换行。
- 数字编号条目按条换行，保留原文、原顺序和原编号，不改写内容。
- 兼容旧扫描数据：即使原始数据库中已带噪声，前端展示层仍需二次清理和排版。

## 5. Layout Principles

**Container:**

- Max width: 1480px
- Padding: 24px desktop / 16px mobile
- Narrow variant: 860px for JD detail drawer

**Spacing Scale:**

- Page gap: 24px
- Panel gap: 16px
- Cell padding: 12px 14px
- Requirement line gap: 8px

**Grid:**

```css
.app-shell { max-width: 1480px; margin: 0 auto; padding: 24px; }
.toolbar { display: grid; grid-template-columns: 1fr auto auto; gap: 12px; align-items: end; }
.job-table { overflow: hidden; }
.job-grid { display: grid; grid-template-columns: 44px 92px minmax(220px, 1.2fr) 100px minmax(360px, 2fr) 140px 110px; }
```

## 6. Depth & Elevation

| Level | Treatment | Use |
|---|---|---|
| Flat | 无阴影 | 表格主体 |
| Subtle | `0 8px 24px rgba(39,37,34,.05)` | 页面面板 |
| Elevated | `0 18px 48px rgba(39,37,34,.12)` | JD 抽屉、确认弹层 |

## 7. Animation & Interaction

**Motion Philosophy**: 只用短时 opacity 和 transform，帮助确认状态，不装饰操作流程。
**Tier**: L1

### Entrance Animation

```css
@keyframes fade-in-up {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: translateY(0); }
}
.app-shell { animation: fade-in-up .28s ease both; }
```

### Hover & Focus States

- 所有按钮和复选框有 hover、focus-visible、disabled 状态。
- JD 展开使用高度和 opacity 过渡，不能影响其他行点击。
- 投递进度使用静态状态变化，不使用无限旋转动画。

### Reduced Motion

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: .01ms !important; transition-duration: .01ms !important; }
}
```

## 8. Do's and Don'ts

### Do

- 直接把任职要求放在表格中，优先于岗位职责。
- 把可投、谨慎、已沟通、失败区分清楚。
- 始终显示当前选中数量和今日发送额度。
- 在真实投递前显示材料预览。
- 使用固定表头，保证长列表阅读。
- 允许展开单行 JD，不跳转丢失上下文。
- 对不确定岗位使用谨慎状态，而不是强行判断。
- 让失败原因可复制、可追溯。

### Don't

- ❌ 不把完整 JD 压成一段小字摘要。
- ❌ 不使用行号作为岗位唯一标识。
- ❌ 不把已沟通岗位伪装成可投岗位。
- ❌ 不在用户看不到材料时自动发送。
- ❌ 不用弹窗覆盖整张表格来显示普通 JD。
- ❌ 不使用大面积渐变、玻璃拟态或高饱和装饰。
- ❌ 不在没有成功证据时显示“已发送”。
- ❌ 不隐藏今日发送数量和本地上限。

## 9. Responsive Behavior

| Name | Width | Key Changes |
|---|---:|---|
| Desktop | > 1100px | 完整表格，任职要求直接展开 |
| Tablet | 700-1100px | 压缩公司/地点列，JD 使用右侧抽屉 |
| Mobile | < 700px | 表格转为岗位卡片，任职要求保持完整展开 |

**Touch Targets:** minimum 44px
**Collapsing Strategy:** 移动端保留选择、状态、公司/岗位、任职要求；薪资等次要字段折叠。

```css
@media (max-width: 700px) {
  .app-shell { padding: 16px; }
  .toolbar { grid-template-columns: 1fr; }
  .job-grid { display: block; padding: 14px; }
  .job-row > * { display: block; margin-bottom: 8px; }
  .button { width: 100%; min-height: 44px; }
}
```
