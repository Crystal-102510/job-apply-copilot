# job-apply-copilot：求职岗位筛选工作台

一个在自己电脑上运行的求职小工具，帮你在 BOSS 直聘上**看岗位、挑岗位、准备打招呼话术**。

它不是海投机器人。机器负责「看」和「整理」，要不要投、发什么，都由你自己决定。

> 使用前请先读完文末的「免责声明与合规提示」。使用本工具产生的账号风险由使用者自己承担。

![工作台截图（演示模式，全部为虚构数据）](docs/screenshots/workbench.png)

> 截图来自演示模式 `--demo`，公司、岗位和个人信息都是虚构的。

**在线介绍**：[作品集项目页](https://jiangyunjia.pages.dev/projects/boss/)（工具本身只在本机运行，没有在线版）

**30 秒试用**（演示模式：虚构数据，不连浏览器、不发任何消息）：

```bash
git clone https://github.com/Crystal-102510/job-apply-copilot.git
cd job-apply-copilot
python3 -m boss_autopilot.main web --demo --port 8765
# 浏览器打开 http://127.0.0.1:8765
```

正式使用（连接自己的浏览器账号）见下文「安装和运行」。

## 默认只预演（请先读）

- **开源版默认不会真实发送任何消息。** 总开关在 `boss_autopilot/safety.py`：`ENABLE_REAL_SEND = False`。开关关闭时，不管设置里选什么、配置里写什么，所有流程都只做预演：不点「立即沟通」，不发文字，不传图片。
- 如果你了解风险，仍想在自己的账号上低频使用，需要自己把它改成 `True`。改了之后由你本人承担账号被限制或封禁的风险。
- 打开后仍有写死的硬性限制，配置文件只能调低、不能调高：
  - 每次运行最多处理 **5** 个岗位
  - 每天最多真实发送 **20** 个岗位
  - 相邻两个岗位之间随机等待 **30–90 秒**
- 工具不保存、不导出招聘方（HR）的姓名、头像和联系方式，也没有把数据上传到任何远程服务器的功能。

## 能做什么

- **扫描岗位**：打开岗位详情页，读取完整 JD，而不是只看列表里的几行摘要
- **筛选和标记**：按你设置的规则判断岗位是否匹配，标出已经沟通过的岗位，避免重复
- **勾选后再处理**：你在网页控制台里勾选想投的岗位
- **话术确认**：每条打招呼话术都要你看过、确认过
- **预演模式（默认）**：完整走一遍流程但不发送任何消息，先检查顺序和内容
- **演示模式**：`--demo` 用虚构岗位数据体验整套界面，不连接浏览器、不访问招聘网站
- **断点继续**：中途出错可以接着跑，不会给同一个岗位重复发消息
- **本地记录**：每次运行和处理结果都存在你自己电脑的 `data/` 目录里，不上传到任何地方

另外附带一个 AI 技能 `skills/boss-greeting-resume`：把 JD 发给 AI 助手，它按你自己的真实背景写定制的打招呼话术，重点岗位还会给简历微调建议。这个技能只生成文字，不碰 BOSS 网页。

## 它做不到什么

- 不能保证投递效果，也不能保证不被平台限制
- 不会帮你编经历；话术只根据你自己填写的背景生成
- 只在你的电脑上运行，没有云端服务、没有账号体系

## 目录说明

```
boss_autopilot/            工作台主体（Python），含网页控制台 web/
skills/boss-greeting-resume/  打招呼与简历微调技能（给 Codex / Claude 等 AI 助手用）
examples/                  虚构人物的示例背景，演示模板怎么填
scripts/privacy_scan.py    提交代码前的隐私自查脚本
start_mac.command          Mac 一键启动
start_windows.bat          Windows 一键启动
docs/                      使用说明、设计说明、截图
```

## 安装和运行

### 准备

- Python 3.10 及以上（只用标准库，不需要 `pip install`）
- Google Chrome
- 一个你自己的 BOSS 直聘账号（登录由你本人在浏览器里手动完成，工具不保存密码）

### Mac

1. 下载或 `git clone` 本仓库
2. 复制配置模板：`cp boss_autopilot/local_config.example.py boss_autopilot/local_config.py`，按注释填写求职方向、城市、关键词等
3. 双击 `start_mac.command`（第一次可能要在「系统设置 → 隐私与安全性」里允许运行）
4. 浏览器会打开本地网页控制台，按页面提示操作；第一次建议只用**预演模式**

`start_mac.command` 做的事很简单：检查有没有 `python3`，然后运行 `python3 -m boss_autopilot.main web --port 8765`，控制台地址是 `http://127.0.0.1:8765`（只监听本机）。

### 先用演示模式看看

```bash
python3 -m boss_autopilot.main web --demo --port 8765
```

用虚构的岗位走一遍「获取 JD → 勾选 → 生成话术 → 确认 → 开始投递」，结果都只是预演记录，数据写在系统临时目录，不影响正式数据。

### Windows

1. 下载本仓库并解压
2. 把 `boss_autopilot\local_config.example.py` 复制一份，改名为 `local_config.py`，按注释填写
3. 双击 `start_windows.bat`
4. 按网页控制台提示操作；第一次建议只用**预演模式**

更详细的步骤见 `docs/使用说明_Mac.md` 和 `docs/使用说明_Windows.md`。

### 运行测试

在仓库根目录运行：

```bash
python3 -m unittest discover -s boss_autopilot/tests -t .
```

## 打招呼技能怎么用

1. 把 `skills/boss-greeting-resume/` 整个文件夹复制到你的 AI 助手的技能目录（例如 Codex 的 `~/.codex/skills/`，Claude Code 的 `~/.claude/skills/`）
2. **先改两个模板**，否则技能没有素材：
   - `references/user-profile.md`：你的学校、专业、届别、技能
   - `references/project-rules.md`：你的项目，写清哪些能说、哪些数据是什么口径、哪些不能说
   - 不知道怎么填，可以看 `examples/示例背景_林小舟.md`
3. 对 AI 说：「用 boss-greeting-resume 帮我给下面几个岗位写打招呼」，然后贴 JD
4. 想重点投的岗位标一句「非常想去」，它会多给一份简历微调建议

技能的规则里写死了：不编数据、不夸大职责、不替你自动发送。

## 隐私

- 你的配置（`local_config.py`）、浏览器登录状态和所有运行数据都只存在本地，并且已写进 `.gitignore`
- 如果你 fork 后要提交代码，先跑一遍：`python3 scripts/privacy_scan.py .`

## 免责声明与合规提示

- 本项目仅供个人学习和研究浏览器自动化、求职流程设计使用，**与 BOSS 直聘（北京华品博睿网络技术有限公司）没有任何关系**，也未获得其授权。
- BOSS 直聘的用户协议对使用插件、脚本等非官方方式访问或操作平台有限制。用自动化工具访问平台，可能导致账号被限制或封禁。使用前请自己阅读平台最新的用户协议，并自行判断和承担风险。
- 请不要用本项目批量发送消息、骚扰招聘方、抓取和传播他人信息（包括招聘方姓名、公司内部信息等），或用于任何商业用途。
- 本项目默认关闭真实发送。如果你自己打开了它，请只在自己的账号上低频使用，每条消息都亲自确认，后果由你自己承担。
- 本软件按「现状」提供，作者不对使用后果承担任何责任，详见 [LICENSE](LICENSE)。

## License

MIT © Crystal-102510
