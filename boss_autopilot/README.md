# BOSS Autopilot

本目录是 BOSS 直聘批量沟通的半自动工具。默认只做 dry run，不会真实发送。

专用 Chrome 默认通过 macOS 后台方式启动，不会移动系统鼠标，也不会抢占你正在使用的软件。运行期间不要手动操作这个专用 Chrome 窗口；普通 Chrome 和其他软件可以照常使用。

## 每日推荐用法（每日最多 20 个真实发送岗位）

当前版本优先使用“扫描—选择—确认—分批发送”流程：

固定步骤为：获取完整 JD → 人工勾选 → 保存选择 → 确认投递 → 发送按 JD 微调的打招呼 → 发送完整作品集句子。作品集句子固定为“您好，我的作品集中有更完整的项目思路、产品分析和落地过程，烦请查阅：<作品集链接>”。

```bash
python3 -m boss_autopilot.main prepare
python3 -m boss_autopilot.main daily-review
python3 -m boss_autopilot.main daily-apply
```

说明：

- `daily-review` 最多扫描当前 BOSS 筛选结果中的 100 个岗位，读取 JD 和聊天历史，输出岗位表格并保存选择结果。
- `daily-apply` 默认每批最多发送 5 个岗位，每日最多真实发送 20 个岗位。
- 真实发送前需要输入 `CONFIRM`；也可以使用 `--yes` 跳过交互确认，但仍会执行每日配额和材料检查。
- 当前默认只启用地点限制、岗位方向判断和聊天去重；工作时间和实习条件不参与筛选。
- 发送顺序为：打招呼语 → 作品集链接 → 简历图片。

先做 dry run：

```bash
python3 -m boss_autopilot.main daily-apply
```

开源版真实发送总开关默认关闭，配置中的 `dry_run=False` 或 `send_mode="live"` 都不能绕过。仅在自己的账号低频使用时，手动将 `boss_autopilot/safety.py` 中 `ENABLE_REAL_SEND` 改为 `True`，风险自负。真实发送还受单次最多 5 个岗位、每日最多 20 个岗位限制，相邻岗位之间使用 `random.uniform` 随机等待；配置的下限至少 30 秒、上限至少 90 秒（只能调长）。

```bash
python3 -m boss_autopilot.main daily-apply
```

如果需要直接选择指定编号，可以使用：

```bash
python3 -m boss_autopilot.main daily-review --select 1,3,5
```

如果 BOSS 页面出现验证码、安全验证、访问频繁或页面结构异常，程序会停止当前批次并保存诊断日志。

## 网页控制台

启动本地控制台：

```bash
python3 -m boss_autopilot.main web --port 8765
```

演示虚构数据、不连接 Chrome 且不会发送：`python3 -m boss_autopilot.main web --demo --port 8765`。

然后浏览器打开：

```text
http://127.0.0.1:8765
```

网页控制台支持：

- 直接查看完整任职要求，不再输入岗位编号。
- 复选框批量选择岗位。
- 自动排除已沟通岗位。
- 查看当前打招呼、作品集链接和简历图片。
- 保存选择并开始投递。
- 查看逐岗位投递结果。
- 点击停止任务。

网页控制台只监听本机 `127.0.0.1`，不会把简历或 BOSS 登录状态暴露到公网。

## 开源版安全默认

默认只预演；网页显示真实发送开关状态。开启方式：编辑 `boss_autopilot/safety.py` 将 `ENABLE_REAL_SEND = False` 改为 `True`。该操作可能导致账号被限制，仅在自己的账号低频使用。硬上限为单次 5 个岗位、每日 20 个岗位；真实发送相邻岗位随机等待至少 30–90 秒，配置只能调低数量或调高间隔。

## 边界

- 不绕过验证码、安全验证或平台风控。
- 不自动改筛选条件；岗位筛选由你在浏览器里手动完成。
- 默认只预演；真实发送需手动开启 `safety.py` 总开关并显式确认。
- 去重账本保存在 `boss_autopilot/data/state.json`。

## 配置

复制一份本地配置：

```bash
cp boss_autopilot/local_config.example.py boss_autopilot/local_config.py
```

然后编辑 `boss_autopilot/local_config.py`：

- `greeting_text`: 打招呼用语
- `portfolio_url`: 作品集链接
- `resume_image_path`: 简历图片路径，真实发送简历图片前必须填对
- `send_resume_image`: 是否发送简历图片
- `max_jobs_per_run`: 单次最多处理数量
- `dry_run`: 先保持 `True`

## 演示模式

运行 `python3 -m boss_autopilot.main web --demo --port 8765`，使用 `demo_data/demo_jobs.json` 中的虚构岗位完成选择、话术生成、确认和 dry-run 记录。数据放在独立临时目录。此模式不连接 Chrome、不访问招聘网站。

## 流程

先打开独立 Chrome：

```bash
python3 -m boss_autopilot.main prepare
```

在弹出的 Chrome 里登录 BOSS，手动筛选岗位。

先只读扫描你已经沟通过的岗位：

```bash
python3 -m boss_autopilot.main scan-history
```

扫描当前筛选页岗位和 JD，并判断可投/谨慎/跳过：

```bash
python3 -m boss_autopilot.main scan-jobs --limit 20
```

它会同时写出：

- `data/raw_jobs.jsonl`：每个岗位的原始 JD 和页面文本
- `data/normalized_jobs.jsonl`：结构化后的公司、岗位、薪资、学历、到岗、双休等字段
- `data/job_decisions.json`：可投 / 谨慎 / 跳过的决策结果
- `data/diagnostics.json`：页面状态、卡片样本、详情区域样本；失败时优先看这里

扫描逻辑优先走卡片里的岗位详情链接，直接打开详情页读取 JD；只有没有详情链接时才回退到点击列表卡片。

生成定制打招呼预览：

```bash
python3 -m boss_autopilot.main preview-greetings
```

默认真实发送只处理 `apply` 岗位。`caution` 岗位只进入预览，不会自动发送；如果确实要发送谨慎岗位，必须在 `local_config.py` 里显式设置 `send_caution_jobs=True`。

确认预览后，先用安全模式预演计划：

```bash
python3 -m boss_autopilot.main run-plan --limit 3
```

真实发送前需开启 `boss_autopilot/safety.py` 的总开关，并显式确认：

```bash
python3 -m boss_autopilot.main run-plan --yes
```

探测当前页面：

```bash
python3 -m boss_autopilot.main probe
```

记录一次手动成功投递的页面结构和操作步骤：

```bash
python3 -m boss_autopilot.main record-flow
```

在独立 Chrome 里手动投递完成后，按 `Ctrl+C` 停止并保存到
`data/manual_flow_recording.json`。录制不保存输入文字、URL 查询参数或密码。

先跑 dry run。安全模式只探测职位卡片，不要求先填作品集和简历图片：

```bash
python3 -m boss_autopilot.main run
```

确认没问题后，开启 `boss_autopilot/safety.py` 的总开关，再真实发送：

```bash
python3 -m boss_autopilot.main run --yes
```

## 发送内容

真实发送时按顺序处理：

1. 点击职位卡片。
2. 点击立即沟通/继续沟通。
3. 发送打招呼用语。
4. 发送作品集链接。
5. 上传并发送简历图片。

如果页面出现验证码、安全验证或访问频繁提示，脚本会停止，需要你手动处理后再继续。

## 当前硬性筛选规则

- 每周 5 天到岗可以。
- 不接受 6 天到岗。
- 不接受单休、单双休、大小周、排班制、轮休。
- 必须双休；如果 JD 只写 5 天但没写双休，会标记为风险，先给你确认。
- 暂时不投纯 UIUX / 纯平面 / 纯视觉设计岗；Figma 只作为 AI 产品相关岗位的辅助能力。
