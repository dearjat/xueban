# 档案引擎 `xueban.py` 命令全集

> 只在需要不常用参数或 JSON 格式时读本文件。日常用法见 SKILL.md 第 2 节。

## 目录
1. 调用方式与全局参数
2. 档案位置
3. 分区与 ID
4. 记录类命令（set / add / update / delete …）
5. 任务与进度
6. 测验、复习、卡片
7. 计时、签到、奖励
8. 报告与游戏化
9. 导入导出
10. 设置与维护
11. JSON 格式：测验记录与批量添加
12. 退出码与输出约定

---

## 1. 调用方式与全局参数

```
<python> <skill目录>/scripts/xueban.py [--home 目录] [--profile 档案名] [--json] <命令> [参数]
```

| 全局参数 | 作用 |
|---|---|
| `--home DIR` | 指定档案目录（优先级最高），沙箱只允许写工作区时用 `--home ./.xueban` |
| `--profile NAME` | 临时使用某个档案（一台电脑多人共用时） |
| `--json` | 输出 JSON：`{"ok": true, ...数据, "message": "文字版"}`；出错时为 `{"ok": false, "error": "..."}` |

全局参数可以放在命令前后任意位置。

| 环境变量 | 作用 |
|---|---|
| `XUEBAN_HOME` | 同 `--home` |
| `XUEBAN_ENCODING` | 输出编码，默认 `utf-8`；出现乱码时可试 `gbk` |
| `XUEBAN_NOW` | 伪造当前时间（ISO 格式），仅用于测试和演示 |

## 2. 档案位置

查找顺序：`--home` → `XUEBAN_HOME` → 从当前目录逐级向上，找到第一个含 `config.json` 的 `.xueban/` → 都没有时在当前目录新建 `./.xueban/`。

```
.xueban/
├── config.json                 当前默认档案名等
├── README.txt                  隐私提示
├── profiles/<档案名>/
│   ├── data.json               主数据
│   ├── changelog.jsonl         变更日志（history 查看）
│   └── backups/                每次写入前的自动备份，保留最近 30 份（undo 使用）
├── exports/                    导出的报告、日历、Anki 文件
└── tmp/                        建议存放临时 JSON（如 quiz.json）
```

如果当前目录位于 skill 安装目录内，引擎会拒绝建档，避免个人数据混进 skill 仓库。

## 3. 分区与 ID

| 分区（英文 / 中文别名） | ID 前缀 | 内容 | 默认状态 |
|---|---|---|---|
| `facts` 背景 | F | 用户告知的其他背景信息 | – |
| `goals` 目标 | G | 学习目标，带 `progress` 0～100 | active |
| `exams` 考试 | E | 考试名称与 `date` | upcoming |
| `tasks` 待办 / 待学 | T | 待学清单 | todo → doing → done |
| `weak` 薄弱点 | W | 薄弱知识点，`level` 表示严重度 1～5 | active → improving → mastered |
| `plans` 计划 | P | 计划正文 `content`，`period` 为 日/周/月/阶段/备考 | active |
| `mistakes` 错题 | M | 错题，带复习计划 `srs` | active → mastered（「斩杀」） |
| `cards` 卡片 / 单词 | C | 记忆卡片 `text` → `back` | active |
| `quizzes` 测验 | Q | 测验记录（只能由 `quiz log` 生成） | – |
| `sessions` 时段 | S | 学习时长（由 `start/stop`、`log-time`、`done --minutes` 生成） | – |
| `journal` 日志 / 签到 | J | 学习日志、签到 | – |
| `resources` 资料 | L | 书、网课等，`current`/`total` 加单位 | active |
| `rewards` 奖励 | R | 用户自定义奖励，`cost` 为所需金币 | – |
| `notes` 备忘 | N | 其他备忘 | – |

- ID 不区分大小写（`t12` 等于 `T12`），删除后不会复用。
- 每条记录都带 `source`：`user` 用户告知、`confirmed` 用户确认过的推断、`session` 会话中真实发生的学习记录、`import` 导入。

## 4. 记录类命令

### set / unset：个人信息字段
```
xb set <字段> <值…> [--confirmed] [--force]
xb unset <字段> [字段…]
```
内置字段（中英文都行）：`称呼 name`、`身份 identity`、`年级 grade`、`学校/专业 school`、`地区 region`、`科目 subjects`、`当前水平 level`、`每日可用时间 daily_time`、`可学习时段 schedule`、`学习偏好 style`、`总目标 target`、`座右铭 motto`。其他字段名原样保存，例如 `xb set 目标院校 浙江大学`。

### add：新增记录
```
xb add <分区> <内容…> [选项]
xb add <分区> --file items.json        # 批量（JSON 数组或对象）
```
常用选项：

| 选项 | 说明 |
|---|---|
| `--subject/-s`、`--topic` | 科目、知识点 |
| `--due` | 截止日期（任务、目标） |
| `--date` | 日期（考试、日志） |
| `--start` / `--end` | 起止日期（计划） |
| `--priority/-p` | 高 / 中 / 低（high/mid/low） |
| `--est` | 预计用时，如 `40`、`1h` |
| `--level` | 薄弱严重度 1～5 |
| `--goal G1` | 任务所属目标 |
| `--target` | 考试目标分、目标院校等 |
| `--content "…"` / `--content-file plan.md` | 长正文（计划、笔记） |
| `--back` | 卡片背面 |
| `--question --answer --user-answer --error-type --explanation --type --difficulty` | 错题字段 |
| `--total --current --unit` | 学习资料进度 |
| `--cost` | 奖励所需金币 |
| `--period` | 计划周期：日 / 周 / 月 / 阶段 / 备考 |
| `--tags a,b` | 标签 |
| `--source confirmed --evidence Q3,Q5` | 标记为用户确认过的推断，并附证据 |
| `--set key=value` | 任意附加字段，可重复 |
| `--force` | 用户坚持记录被拦截的非密码类信息时使用（慎用） |

示例：
```
xb add exams "高考" --date 2027-06-07 --target 600
xb add weak "完形填空逻辑题" --subject 英语 --level 3
xb add cards "abandon" --back "v. 放弃；抛弃" --subject 英语 --deck 四级
xb add resources "高数同济七版" --total 12 --unit 章
xb add rewards "看一集剧" --cost 100
xb add mistakes "求 f(x)=… 的极值" --answer "…" --error-type 计算 --subject 数学 --topic 极值
```

### update：修改单条
```
xb update <ID> [--text 新内容] [任意 add 选项] [--unset 字段1,字段2]
```
- 错题和卡片的 `--due` 会改写下次复习日期。
- 输出列出每个字段的「旧值 → 新值」，可以直接转述给用户。

### delete / restore / trash / clear / wipe / purge
```
xb delete <ID> [ID…]          # 移入回收站（保留最近 100 条）
xb restore <ID>               # 从回收站恢复
xb trash                      # 查看回收站
xb clear <分区> --yes          # 整个分区移入回收站；--only-done 只清已完成
xb clear profile --yes        # 清空个人信息字段
xb wipe --yes                 # 清空当前档案全部内容（自动备份，可 undo）
xb purge --yes                # 永久删除当前档案的备份、变更日志和回收站（不可撤销）
```
不加 `--yes` 时只返回提示，不会执行。必须先在对话里得到用户确认，再加 `--yes`。

### show / search / history / undo
```
xb show                        # 档案总览
xb show profile                # 个人信息与背景
xb show <分区> [--all] [--status done] [--subject 数学] [--limit 20]
xb show <ID>                   # 单条详情（错题含参考答案；出题时注意别泄露给用户）
xb show done                   # 已完成任务
xb search <关键词>
xb history [--limit 20]        # 最近的档案变更
xb undo                        # 撤销上一次写操作（可连续撤销）
```

## 5. 任务与进度
```
xb done <ID…> [--minutes N] [--score 分] [--note 备注]
```
- 任务 → 已完成（带 `--minutes` 时会同时记一段学习时长）
- 目标 → 达成（进度 100%）
- 考试 → 已考完（`--score` 记分数，之后应做考后复盘）
- 计划 → 完成；薄弱点、错题 → 已掌握；学习资料 → 学完

```
xb reopen <ID>                         # 撤回完成状态
xb progress <G/P-ID> <0-100>           # 目标、计划进度
xb progress <L-ID> 5  或  5/12         # 学习资料进度
xb postpone <T/G-ID> [--to 日期 | --days N]   # 延期，并累计延期次数
xb today                               # 今日安排
xb suggest                             # 现在最该做的 3～6 件事（规则建议）
xb countdown                           # 考试倒计时 + 阶段策略
xb brief                               # 会话开场简报
```

## 6. 测验、复习、卡片
```
xb quiz plan [--subject S] [--count N]     # 出题建议
xb quiz log --file quiz.json [--no-mistakes]
xb quiz log --q "题干" --answer "答案" --user-answer "用户答案" (--correct|--wrong|--partial|--score 3 --max 5)
            [--subject --topic --type --difficulty --error-type --explanation --confidence --hints --mistake-id M3 --mode]
xb quiz stats [--subject S] [--topic T] [--days N]
xb mastery [--subject S]

xb review [--subject S] [--type mistakes|cards] [--ahead N] [--limit N]
xb grade <ID> <评分> [<ID> <评分> …]
     评分：again/0/忘了 · hard/1/模糊 · good/2/记得 · easy/3/秒答

xb card add <正面> <背面> [--subject --topic --deck --tags]
xb card import <file.tsv|csv> [--subject --topic --deck]     # 每行：正面<Tab 或逗号>背面[<分隔>标签]
xb card export [--out 路径] [--include-mistakes] [--subject S]  # Anki 可导入的 txt
```
- 错题在 `streak` 达到 `master_streak`（默认 3）次连续答对后自动「斩杀」；已斩杀的题再答错会「复活」。
- `quiz log` 中不完全正确的客观题会自动进错题本；主观题（简答、论述、作文、翻译、证明等）得分率低于 60% 才进。

## 7. 计时、签到、奖励
```
xb start [--subject S] [--task T3] [--minutes 计划分钟] [--note] [--force]
xb pomodoro [--subject S]        # 按 config pomodoro 的时长计时
xb timer                         # 已专注多久、还剩多久
xb stop [--focus 1-5] [--note]
xb log-time <时长> [--subject S] [--date 昨天] [--task T] [--note] [--focus]
xb checkin [--mood 1-5] [--energy 1-5] [文字]
xb redeem <R-ID>                 # 用金币兑换奖励
```

## 8. 报告与游戏化
```
xb stats [--days 7]              # 仪表盘：时长、科目分布、正确率、任务、错题、打卡
xb report [--week|--month|--days N] [--out report.md]
xb heatmap [--weeks 12]          # GitHub 风格学习热力图
xb streak                        # 连续打卡与里程碑
xb xp                            # 等级、学习之树、XP 来源、金币
xb achievements [--all]          # 成就墙
```

## 9. 导入导出
```
xb export [--format json|md] [--out 路径]
xb import <文件.json|胶囊.txt> [--mode merge|replace --yes]
xb capsule [--out 路径]                     # 生成「记忆胶囊」（XB1: 开头的压缩文本）
xb capsule --restore <胶囊文本|文件> [--mode merge|replace --yes]
xb ics [--out 路径] [--days 30]             # 日历文件：考试、截止、目标、复习提醒
```

## 10. 设置与维护
```
xb config                         # 查看全部设置
xb config <键> <值>
xb profiles / xb use <档案名>
xb pause / xb resume              # 隐私暂停 / 恢复
xb doctor                         # 档案体检：过期考试、长期逾期、重复、待核实的薄弱点、疑似薄弱……
xb path / xb init / xb version / xb help
```

| 设置键（中文别名） | 取值 | 默认 |
|---|---|---|
| `persona`（人设） | 任意文本，推荐值见 companion.md | 暖心学伴 |
| `quiz_count`（题量） | 1～50 | 5 |
| `difficulty`（难度） | 1～5 | 3 |
| `auto_log`（记录模式） | auto / ask / off | auto |
| `proactive`（主动程度） | off / light / normal / active | normal |
| `srs`（复习算法） | sm2 / ebbinghaus | sm2 |
| `daily_goal`（每日目标） | 分钟数 | 60 |
| `pomodoro` / `break` | 分钟数 | 25 / 5 |
| `master_streak`（斩杀） | 1～10 | 3 |
| `emoji`（表情） | on / off | on |

## 11. JSON 格式

### 测验记录（`quiz log --file`）
```json
{
  "subject": "数学",
  "topic": "导数",
  "mode": "drill",
  "title": "导数专项 5 题",
  "minutes": 15,
  "date": "今天",
  "questions": [
    {
      "q": "讨论 f(x)=ax-ln x 的单调性",
      "type": "解答",
      "topic": "含参讨论",
      "difficulty": 4,
      "answer": "a≤0 时在 (0,+∞) 递减；a>0 时 …",
      "user_answer": "只讨论了 a>0",
      "score": 4, "max_score": 12,
      "error_type": "方法不会",
      "explanation": "先看 a 的符号决定 f'(x) 的正负",
      "confidence": 4,
      "hints": 1
    },
    {"q": "…", "topic": "切线", "mistake_id": "M3", "correct": true}
  ]
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `q` | 是 | 题干（最多保存 2000 字） |
| `correct` / `score` / `result` | 三选一 | `result` 取 `correct`、`partial`、`wrong`；给了 `score` 时按 `score/max_score` 判定 |
| `max_score` | 否 | 满分，默认 1 |
| `type` | 否 | 单选、多选、判断、填空、简答、计算、解答、证明、作文、翻译、编程…… |
| `topic` / `subject` | 否 | 不填就用外层的值 |
| `difficulty` | 否 | 1～5，默认取设置值 |
| `answer` / `user_answer` / `explanation` | 否 | 进错题本时一并保存 |
| `error_type` | 否 | 概念不清 / 方法不会 / 计算失误 / 审题错误 / 记忆遗忘 / 粗心大意 / 表达不规范 / 时间不够 / 知识盲区 / 其他，也可以自定义 |
| `confidence` | 否 | 用户作答前自评的把握程度 1～5，用于自信度校准 |
| `hints` | 否 | 用了几次提示 |
| `mistake_id` | 否 | 这是在重做某道错题：更新该错题的复习计划，不会新建错题 |
| `mistake` | 否 | `true` / `false`，强制或禁止进错题本 |

`mode` 可选：practice 日常练习、quick 快速检测、daily 每日一练、drill 专项突破、speed 闪电战、exam 模拟考试、redo 错题重做、mixed 交错练习、boss Boss 战、feynman 费曼检验、socratic 苏格拉底追问、spot 找茬、reverse 反向出题、recite 背诵默写、scenario 情景应用、multi 一题多解、survival 生存挑战、warmup 考前热身、match 概念连连看、pretest 课前预测、exit 出门小测、review 复习检测、dictation 听写、oral 口语陪练。中文名同样可用。

### 批量添加（`add <分区> --file`）
```json
[
  {"text": "导数专项 40min", "subject": "数学", "due": "周一", "priority": "高", "est": 40, "goal": "G1"},
  {"text": "完形 2 篇", "subject": "英语", "due": "周二", "est": "30分钟"}
]
```
字段名与 `add` 的选项同名（连字符换成下划线，如 `user_answer`、`error_type`）。命令行上给的选项会作为每一项的默认值。

## 12. 退出码与输出约定
- `0` 成功；`1` 参数或业务错误（输出中文提示与修正建议）；`2` 命令格式错误；`3` 无法写入档案目录。
- 写操作的输出第一行就是回执，可以直接转述；出现「🏆 新成就解锁」时记得替用户庆祝。
- 需要拿结构化数据（如 `brief`、`quiz plan`、`review`）时加 `--json`。
