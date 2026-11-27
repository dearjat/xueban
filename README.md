<div align="center">

# 📚 学伴 XueBan

**有长期记忆的 AI 学习陪伴 Skill**

为 **DeepSeek Harness** 打造 · 兼容所有支持 [Agent Skills](https://agentskills.io) 标准的 AI 工具

记得你是谁、想考到哪、哪里薄弱——陪你学、给你出题、帮你批改、替你记录每一步进步。

![License](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![Deps](https://img.shields.io/badge/dependencies-0-brightgreen)
![Skill](https://img.shields.io/badge/Agent%20Skills-compatible-purple)

[功能一览](#-它能做什么) · [安装](#-安装) · [效果预览](#-用起来是什么样) · [记忆与隐私](#-记忆边界与隐私) · [完整功能清单（230+）](docs/FEATURES.md) · [对话示例](docs/EXAMPLES.md) · [English](README.en.md)

</div>

---

## ✨ 它能做什么

| 模块 | 能力 |
|---|---|
| 🧠 **长期记忆** | 记住你主动告知的背景、目标、考试时间、待学清单、薄弱点、计划；**绝不编造**；随时查看、修改、删除单条、撤销、暂停记录、导出、彻底删除 |
| 🎯 **出题测验** | 24 种测验模式（专项突破、闪电战、模拟考、Boss 战、费曼检验、苏格拉底追问、找茬、生存挑战……）、20 种题型、5 级难度自适应、提示阶梯、自信度校准 |
| ✍️ **批改诊断** | 步骤分、采分点、作文/英文写作/翻译/代码分维度批改，10 类错因诊断，再配一道同类题举一反三 |
| ❌ **错题本** | 自动收录错题，间隔复习（SM-2 / 艾宾浩斯可选），变式题重做，连对 3 次「斩杀」🗡️，再错「复活」🧟 |
| 🃏 **记忆卡片** | 背单词模式、听写、批量导入、一键导出 **Anki** |
| 🗺️ **目标计划** | SMART 目标、倒推排期、阶段路线图（甘特图）、周计划、计划救火、考前清单、考后复盘、导出 **.ics 日历** |
| 💬 **讲解方法** | 三层讲解 + 18 种学习方法（费曼、类比、例题渐隐、思维导图、记忆宫殿……）、笔记整理成卡片 |
| 🤝 **陪伴专注** | 10 种人设（暖心学伴 / 严师教练 / 毒舌损友 / 古风夫子……）、番茄钟、签到、晚间复盘、拖延急救、情绪支持 |
| 📊 **报告成就** | 仪表盘、周报月报、GitHub 风格热力图、掌握度地图、XP 等级、学习之树 🌱→🍎、36 个成就、金币兑换自定义奖励 |
| 📚 **学科攻略** | 语数英、理化生、史政地、编程，以及中高考、考研、考公、四六级、雅思托福、职业资格等备考策略 |

> 背后是一个**零依赖的 Python 档案引擎**（50+ 条命令），负责可靠地保存记忆、安排复习、统计数据；AI 负责教学、出题和陪伴。

## 🚀 安装

### DeepSeek Harness（推荐）

DeepSeek Harness 会自动扫描 `~/.dsh/skills/` 和 `~/.agents/skills/`，**放进去就能用，不用重启**。它还自带 Python，不需要额外安装任何东西。

**方式一：git clone（方便以后更新）**

Windows（PowerShell）：
```powershell
git clone https://github.com/zhangzimocao/xueban.git "$HOME\.dsh\skills\xueban"
```
macOS / Linux：
```bash
git clone https://github.com/zhangzimocao/xueban.git ~/.dsh/skills/xueban
```

**方式二：安装脚本**（只复制 skill 运行需要的文件）
```powershell
.\install.ps1              # Windows，默认装到 ~/.dsh/skills/xueban
```
```bash
sh install.sh              # macOS / Linux
```

**方式三：手动**：下载 ZIP，解压后把整个文件夹改名为 `xueban`，放到 `~/.dsh/skills/` 下。

装好后，在 DeepSeek Harness 里打开一个**专门用来学习的文件夹**作为工作区，然后：
- 直接说「考考我」「帮我做个复习计划」「今天学什么」，学伴会自动启用；
- 或输入 `/xueban` 直接召唤。

### 其他 AI 工具

学伴遵循开放的 Agent Skills 格式（`SKILL.md` + `scripts/` + `references/`），把 `xueban` 文件夹放进对应的 skills 目录即可：

| 工具 | 目录 | 安装脚本参数 |
|---|---|---|
| DeepSeek Harness | `~/.dsh/skills/xueban`，或项目内 `.dsh/skills/xueban` | `-Target dsh`（默认） |
| 通用目录（DeepSeek Harness 等会扫描） | `~/.agents/skills/xueban`，或项目内 `.agents/skills/xueban` | `-Target agents` |
| Claude Code | `~/.claude/skills/xueban` | `-Target claude` |
| Codex CLI | `~/.codex/skills/xueban` | `-Target codex` |
| 其他 | 该工具的 skills 目录 | `-Target <路径>` |

> 非 DeepSeek Harness 环境需要系统里有 Python 3.8+。没有 Python 时，学伴会自动降级为 Markdown 档案模式。

### 更新
```bash
cd ~/.dsh/skills/xueban && git pull
```
你的学习档案存放在学习文件夹里，不在 skill 目录中，更新不会影响档案。

## 🎬 用起来是什么样

**开场：学伴记得你**
```
你：早！
学伴：早呀小林 ☀️ 期末还有 25 天，进入冲刺阶段啦。今天有 3 件事：
     🔁 到期复习 4 项（约 8 分钟）
     📌 T12 导数大题专项（今天截止）
     🎯 你的薄弱点「含参分类讨论」可以再练一组
     先清复习，还是直接上专项？
```

**出题 → 批改 → 自动入档**
```
📝 批改结果：4/5 题 · 得分 17/20（85%）
1 ✅  2 ✅  3 ❌ 错因：审题错误——题目问的是「不正确的是」
…
🔍 诊断：单调性已经稳了；含参讨论还不稳（错在 a=0 的情况）
📌 已记录：Q8 · 新错题 M12（明天复习）· ⭐ +32 XP · 📈 含参讨论 33% → 52%
🏆 新成就解锁：十连对！
➡️ 接下来：A. 再来 3 道含参讨论  B. 讲讲分类讨论的思路  C. 休息一下
```

**看看自己的进步**
```
🗓️ 近 12 周学习热力图            🌳 Lv.6 学霸预备 · 学习之树：参天大树
周一  ·░▒▓▓█▒▓█▓▓█             ██████████░░░░░░ 1720/2100 XP
周二  ░▒▓▒██▓▒▓██▓             🏆 成就 14/36 · 🔥 连续学习 23 天
…
```

更多场景见 [docs/EXAMPLES.md](docs/EXAMPLES.md)。

## 🧠 记忆边界与隐私

| 会记 | 不会记 |
|---|---|
| 你**主动告诉**它的个人信息、背景、目标、考试时间、待学清单、薄弱点、计划 | 它自己的猜测（「你好像是视觉型学习者」） |
| 你**确认过**的推断（如数据显示某知识点很弱，问过你、你同意了） | 密码、证件号、银行卡、手机号、住址（引擎直接拦截） |
| 会话中**真实发生**的学习记录：测验、错题、时长、复习 | 你说「别记这个」的内容 |

- **绝不编造**：档案里没有的信息，它会说「还没记录」，然后问你。
- **每次写入都有回执**：`📝 已记下 T12 导数专项（周五截止）`。
- **你说了算**：「我的档案」「改一下」「删掉 T12」「撤销」「先别记了」「导出」「全部清空」——随时可以。
- **数据只在本机**：档案就是学习文件夹里的 `.xueban/` 目录，不联网、不上传。

> ⚠️ `.xueban/` 里是你的个人档案。如果你的学习文件夹也是 Git 仓库，请把 `.xueban/` 加进 `.gitignore`。

## 🗂️ 数据放在哪

```
你的学习文件夹/
└── .xueban/
    ├── profiles/default/data.json     ← 档案主数据（JSON，人也能读）
    ├── profiles/default/backups/      ← 每次写入前自动备份（撤销用）
    ├── profiles/default/changelog.jsonl
    └── exports/                       ← 周报、日历、Anki 等导出文件
```
- 在子文件夹里使用，也会自动向上找到这份档案。
- 一台电脑多人用：`--profile 妹妹`，互不干扰。
- 换电脑：「导出档案」或「生成记忆胶囊」，在新环境里导入即可。

## 🧩 项目结构

```
xueban/
├── SKILL.md                  ← 主指令：角色、铁律、开场流程、功能路由
├── scripts/xueban.py         ← 档案引擎（Python 标准库，50+ 命令）
├── references/               ← 按需加载的功能模块说明
│   ├── onboarding.md            建档向导
│   ├── memory-protocol.md       记忆协议与隐私
│   ├── quiz-engine.md           出题、批改、24 种测验模式
│   ├── review-system.md         错题本与间隔复习
│   ├── planning.md              目标与计划
│   ├── teaching-methods.md      讲解与学习方法
│   ├── companion.md             人设、陪伴、情绪支持
│   ├── reports-gamification.md  报告与游戏化
│   ├── subject-playbooks.md     学科与考试攻略
│   └── cli.md                   命令全集与 JSON 格式
├── assets/                   ← 降级档案模板、试卷模板、JSON 示例
├── tests/                    ← 单元测试
├── docs/                     ← 功能清单、对话示例
└── install.ps1 / install.sh
```

## 🛠️ 档案引擎也能直接用

引擎是一个普通的命令行工具，你也可以自己在终端里用：

```bash
python scripts/xueban.py help                         # 全部命令
python scripts/xueban.py set 称呼 小林
python scripts/xueban.py add exams 期末考试 --date 12-12
python scripts/xueban.py add tasks "导数专项" --due 周五 -p 高
python scripts/xueban.py brief                        # 今日简报
python scripts/xueban.py heatmap                      # 学习热力图
python scripts/xueban.py report --week --out 周报.md
```
完整说明见 [references/cli.md](references/cli.md)。

## 🧪 开发与测试

```bash
python -m unittest discover -s tests -v
```
- 只用标准库，兼容 Python 3.8+；GitHub Actions 在 Windows、macOS、Linux 上自动测试。
- 测试覆盖：日期与时长解析、复习算法、档案增删改与撤销、敏感信息拦截、测验与错题斩杀、隐私暂停、报告、导入导出、记忆胶囊、日历与 Anki 导出、多档案、路径解析，以及 skill 包结构校验。

## ❓ 常见问题

<details>
<summary><b>需要装 Python 吗？</b></summary>

DeepSeek Harness 自带 Python，学伴会通过 `load_workspace_dependencies` 自动找到它，不需要安装。其他工具需要系统里有 Python 3.8+（不需要安装任何第三方包）。
</details>

<details>
<summary><b>提示「无法写入档案目录」？</b></summary>

有些环境的沙箱只允许写当前工作区。学伴会自动改用 `--home ./.xueban`；你也可以设置环境变量 `XUEBAN_HOME` 指定档案位置。
</details>

<details>
<summary><b>输出是乱码？</b></summary>

设置环境变量 `XUEBAN_ENCODING=gbk`，或在 PowerShell 中先执行 `[Console]::OutputEncoding=[Text.Encoding]::UTF8`。
</details>

<details>
<summary><b>它会不会乱记、乱猜我的信息？</b></summary>

不会。只记你主动说的、你确认过的，以及真实发生的学习记录；推断出来的「疑似薄弱」一定先问你。引擎还会拦截密码、证件号、手机号等敏感信息。
</details>

<details>
<summary><b>想换个说话风格？</b></summary>

说「换成严师教练」「用古风说话」「毒舌一点」就行，一共 10 种人设，也可以描述你想要的风格。
</details>

<details>
<summary><b>可以导出到 Anki / 手机日历吗？</b></summary>

可以。「导出到 Anki」会生成 Anki 可直接导入的文件（含错题）；「导出日历」会生成 `.ics` 文件，里面有考试、截止日期和每天的复习提醒。
</details>

## 🤝 参与贡献

欢迎提 Issue 和 PR：新的测验模式、学科攻略、人设、成就……提交前请运行测试。

## 📄 License

[MIT](LICENSE)
