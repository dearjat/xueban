<div align="center">

# 📚 XueBan (学伴) — Study Companion Skill

**An AI study companion with long-term memory.**
Built for **DeepSeek Harness**; works with any tool that supports the open [Agent Skills](https://agentskills.io) format.

[中文说明](README.md) · [Feature list (230+)](docs/FEATURES.md) · [Example conversations](docs/EXAMPLES.md)

</div>

XueBan remembers who you are, what you are aiming for and where you are weak. It studies with you, quizzes you, grades your answers and keeps a record of your progress. The interface and instructions are in Chinese.

## Highlights
- **Persistent memory with strict boundaries.** It stores only what you tell it (background, goals, exam dates, to-dos, weak points, plans), inferences you confirm, and real study events. It never invents facts about you. You can view, edit, delete single records, undo, pause recording, export, or wipe everything.
- **Quiz engine.** 24 quiz modes (drill, speed round, mock exam, boss fight, Feynman check, Socratic questioning, spot-the-error, survival…), 20 question types, 5 adaptive difficulty levels, a hint ladder and confidence calibration.
- **Grading and diagnosis.** Step marks, rubric-based essay, translation and code review, 10 error categories, and a follow-up practice question.
- **Mistake book and spaced repetition.** Mistakes are collected automatically and scheduled with SM-2 or Ebbinghaus intervals. Variant questions are used for redo. A mistake is "slain" after 3 correct answers in a row and comes back if you miss it again. Flashcards export to **Anki**.
- **Planning.** SMART goals, backward planning from the exam date, Gantt roadmaps, weekly plans, a recovery routine for when you fall behind, pre- and post-exam checklists, and **.ics calendar** export.
- **Companionship.** 10 personas (warm buddy, strict coach, sarcastic friend, classical-Chinese scholar…), Pomodoro timer, daily check-in, procrastination first aid and emotional support with a crisis protocol.
- **Reports and gamification.** Dashboard, weekly and monthly reports, a GitHub-style heatmap, a mastery map, XP levels, a growing "study tree", 36 achievements, and coins you can spend on rewards you define yourself.

Under the hood is a **zero-dependency Python engine** (`scripts/xueban.py`, 50+ commands, Python 3.8+) that stores everything locally in `<your study folder>/.xueban/`.

## Install
```bash
# DeepSeek Harness (it scans ~/.dsh/skills and ~/.agents/skills and reloads automatically)
git clone https://github.com/zhangzimocao/xueban.git ~/.dsh/skills/xueban
# or run the install script: sh install.sh  (Windows: .\install.ps1)
```
Other tools: copy the folder into `~/.claude/skills/xueban` (Claude Code), `~/.codex/skills/xueban` (Codex CLI), `~/.agents/skills/xueban`, or the equivalent directory for your tool.

Open a dedicated study folder as your workspace, then say "考考我" (quiz me) or invoke `/xueban`.

## Test
```bash
python -m unittest discover -s tests -v
```

## License
MIT
