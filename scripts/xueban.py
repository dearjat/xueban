#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
学伴 XueBan —— 有长期记忆的学习陪伴：档案与进度引擎
=====================================================

* 只依赖 Python 3.8+ 标准库，无需安装任何包。
* 数据保存为本地 JSON，默认放在「当前学习文件夹/.xueban/」；
  也可以用 --home <目录> 或环境变量 XUEBAN_HOME 指定。不联网、不上传。
* 每次写入前自动备份（`undo` 撤销）；删除的记录进回收站（`restore` 恢复）。

常用：
    python xueban.py brief                          会话开场简报
    python xueban.py set 称呼 小林                   记住用户告知的信息
    python xueban.py add tasks "导数专项" --due 周五 --subject 数学
    python xueban.py show                           查看完整档案
    python xueban.py delete T3                      删除单条记录
    python xueban.py help                           全部命令
"""
from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import json
import os
import re
import shutil
import sys
import zlib
from collections import Counter, OrderedDict, defaultdict
from pathlib import Path

VERSION = "1.0.0"
SCHEMA_VERSION = 1
DATA_DIR_NAME = ".xueban"
MAX_BACKUPS = 30
MAX_TRASH = 100
SKILL_DIR = Path(__file__).resolve().parent.parent


class XError(Exception):
    """面向用户的错误：打印友好提示并以非零码退出。"""

    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


def setup_io():
    """统一输出编码：默认 UTF-8（多数 Agent 宿主按 UTF-8 读取子进程输出），可用 XUEBAN_ENCODING 覆盖。"""
    want = os.environ.get("XUEBAN_ENCODING") or "utf-8"
    norm = lambda s: (s or "").lower().replace("-", "").replace("_", "")
    for stream in (sys.stdout, sys.stderr):
        try:
            if os.name == "nt" and stream.isatty() and not os.environ.get("XUEBAN_ENCODING"):
                continue  # Windows 交互式控制台走 Unicode API，无需处理
            if norm(getattr(stream, "encoding", "")) != norm(want):
                stream.reconfigure(encoding=want, errors="replace")
        except Exception:
            pass


# ═════════════════════════════ 词表与常量 ═════════════════════════════

SECTIONS = OrderedDict([
    ("facts", ("F", "背景信息", "👤")),
    ("goals", ("G", "学习目标", "🎯")),
    ("exams", ("E", "考试安排", "📅")),
    ("tasks", ("T", "待学清单", "✅")),
    ("weak", ("W", "薄弱知识点", "⚠️")),
    ("plans", ("P", "学习计划", "🗺️")),
    ("mistakes", ("M", "错题本", "❌")),
    ("cards", ("C", "记忆卡片", "🃏")),
    ("quizzes", ("Q", "测验记录", "📝")),
    ("sessions", ("S", "学习时段", "⏱️")),
    ("journal", ("J", "学习日志", "📔")),
    ("resources", ("L", "学习资料", "📚")),
    ("rewards", ("R", "奖励清单", "🎁")),
    ("notes", ("N", "备忘", "📌")),
])
PREFIX_TO_SECTION = {v[0]: k for k, v in SECTIONS.items()}

SECTION_ALIASES = {
    "fact": "facts", "background": "facts", "背景": "facts", "背景信息": "facts", "个人背景": "facts",
    "goal": "goals", "目标": "goals", "学习目标": "goals",
    "exam": "exams", "考试": "exams", "考试安排": "exams", "考试时间": "exams",
    "task": "tasks", "todo": "tasks", "todos": "tasks", "任务": "tasks", "待办": "tasks",
    "待学": "tasks", "待学清单": "tasks", "清单": "tasks",
    "weakness": "weak", "weak_points": "weak", "薄弱": "weak", "薄弱点": "weak",
    "薄弱知识点": "weak", "弱项": "weak",
    "plan": "plans", "计划": "plans", "学习计划": "plans", "规划": "plans",
    "mistake": "mistakes", "错题": "mistakes", "错题本": "mistakes",
    "card": "cards", "flashcards": "cards", "卡片": "cards", "记忆卡片": "cards", "闪卡": "cards",
    "单词": "cards", "单词本": "cards",
    "quiz": "quizzes", "测验": "quizzes", "测验记录": "quizzes", "做题记录": "quizzes",
    "session": "sessions", "时段": "sessions", "学习时段": "sessions", "计时": "sessions",
    "日志": "journal", "学习日志": "journal", "日记": "journal", "签到": "journal",
    "resource": "resources", "资料": "resources", "学习资料": "resources", "书": "resources",
    "课程": "resources", "教材": "resources",
    "reward": "rewards", "奖励": "rewards", "奖励清单": "rewards",
    "note": "notes", "备忘": "notes", "笔记": "notes",
}

PROFILE_FIELDS = OrderedDict([
    ("name", "称呼"), ("identity", "身份"), ("grade", "年级/阶段"), ("school", "学校/专业"),
    ("region", "地区"), ("subjects", "在学科目"), ("level", "当前水平"),
    ("daily_time", "每日可用时间"), ("schedule", "可学习时段"), ("style", "学习偏好"),
    ("target", "总目标"), ("motto", "座右铭"),
])
PROFILE_ALIASES = {
    "称呼": "name", "名字": "name", "昵称": "name", "nickname": "name",
    "身份": "identity", "职业": "identity", "role": "identity",
    "年级": "grade", "阶段": "grade", "年级/阶段": "grade",
    "学校": "school", "专业": "school", "学校/专业": "school", "major": "school",
    "地区": "region", "省份": "region", "城市": "region",
    "科目": "subjects", "在学科目": "subjects", "学科": "subjects",
    "水平": "level", "当前水平": "level", "基础": "level",
    "每日时间": "daily_time", "每日可用时间": "daily_time", "每天时间": "daily_time",
    "学习时间": "daily_time",
    "时段": "schedule", "可学习时段": "schedule", "作息": "schedule",
    "偏好": "style", "学习偏好": "style", "学习风格": "style", "learning_style": "style",
    "总目标": "target", "目标": "target",
    "座右铭": "motto", "格言": "motto",
}

DEFAULT_SETTINGS = OrderedDict([
    ("persona", "暖心学伴"), ("quiz_count", 5), ("difficulty", 3), ("auto_log", "auto"),
    ("proactive", "normal"), ("srs", "sm2"), ("daily_goal", 60), ("pomodoro", 25),
    ("break", 5), ("master_streak", 3), ("emoji", "on"), ("paused", False),
])
SETTING_RULES = {
    "persona": ("str", None), "quiz_count": ("int", (1, 50)), "difficulty": ("int", (1, 5)),
    "auto_log": ("choice", ("auto", "ask", "off")),
    "proactive": ("choice", ("off", "light", "normal", "active")),
    "srs": ("choice", ("sm2", "ebbinghaus")), "daily_goal": ("int", (5, 1440)),
    "pomodoro": ("int", (5, 180)), "break": ("int", (1, 60)), "master_streak": ("int", (1, 10)),
    "emoji": ("choice", ("on", "off")), "paused": ("bool", None),
}
SETTING_LABELS = {
    "persona": "陪伴人设", "quiz_count": "默认出题数", "difficulty": "默认难度(1-5)",
    "auto_log": "学习记录模式 auto/ask/off", "proactive": "主动程度 off/light/normal/active",
    "srs": "复习算法 sm2/ebbinghaus", "daily_goal": "每日学习目标(分钟)",
    "pomodoro": "番茄钟(分钟)", "break": "休息(分钟)", "master_streak": "错题斩杀所需连对次数",
    "emoji": "表情符号 on/off", "paused": "隐私暂停",
}
SETTING_ALIASES = {
    "人设": "persona", "风格": "persona", "语气": "persona", "出题数": "quiz_count",
    "题量": "quiz_count", "难度": "difficulty", "记录模式": "auto_log", "主动": "proactive",
    "主动程度": "proactive", "复习算法": "srs", "每日目标": "daily_goal", "番茄钟": "pomodoro",
    "休息": "break", "斩杀": "master_streak", "表情": "emoji",
}

STATUS_LABELS = {
    "todo": "待办", "doing": "进行中", "done": "已完成", "dropped": "已放弃", "active": "进行中",
    "mastered": "已掌握", "upcoming": "待考", "archived": "已归档", "paused": "暂停",
    "improving": "改善中",
}
STATUS_ALIASES = {
    "todo": "todo", "待办": "todo", "未完成": "todo", "未开始": "todo",
    "doing": "doing", "在做": "doing", "进行中": "active", "active": "active",
    "done": "done", "完成": "done", "已完成": "done", "finished": "done", "考完": "done",
    "dropped": "dropped", "放弃": "dropped", "已放弃": "dropped", "取消": "dropped",
    "mastered": "mastered", "掌握": "mastered", "已掌握": "mastered", "斩杀": "mastered",
    "upcoming": "upcoming", "待考": "upcoming", "paused": "paused", "暂停": "paused",
    "搁置": "paused", "improving": "improving", "改善中": "improving", "好转": "improving",
    "archived": "archived", "归档": "archived", "已归档": "archived",
}
SOURCE_LABELS = {"user": "用户告知", "confirmed": "用户确认", "session": "学习记录", "import": "导入"}
PRIORITY_LABELS = {"high": "高", "mid": "中", "low": "低"}
PRIORITY_ALIASES = {
    "high": "high", "h": "high", "高": "high", "紧急": "high", "重要": "high", "1": "high",
    "p1": "high", "urgent": "high", "mid": "mid", "medium": "mid", "m": "mid", "中": "mid",
    "普通": "mid", "一般": "mid", "2": "mid", "p2": "mid", "normal": "mid", "low": "low",
    "l": "low", "低": "low", "不急": "low", "3": "low", "p3": "low",
}
PERIOD_LABELS = {"daily": "日计划", "weekly": "周计划", "monthly": "月计划", "phase": "阶段计划",
                 "exam": "备考计划", "custom": "计划"}
PERIOD_ALIASES = {"日": "daily", "每日": "daily", "日计划": "daily", "day": "daily",
                  "周": "weekly", "每周": "weekly", "周计划": "weekly", "week": "weekly",
                  "月": "monthly", "月计划": "monthly", "month": "monthly",
                  "阶段": "phase", "阶段计划": "phase", "备考": "exam", "备考计划": "exam"}

ERROR_TYPES = ["概念不清", "方法不会", "计算失误", "审题错误", "记忆遗忘", "粗心大意",
               "表达不规范", "时间不够", "知识盲区", "其他"]
ERROR_ALIASES = {
    "概念": "概念不清", "concept": "概念不清", "理解": "概念不清", "混淆": "概念不清",
    "方法": "方法不会", "思路": "方法不会", "method": "方法不会", "不会做": "方法不会",
    "计算": "计算失误", "算错": "计算失误", "calculation": "计算失误", "calc": "计算失误",
    "审题": "审题错误", "看错": "审题错误", "读题": "审题错误", "misread": "审题错误",
    "记忆": "记忆遗忘", "遗忘": "记忆遗忘", "忘了": "记忆遗忘", "忘记": "记忆遗忘",
    "memory": "记忆遗忘", "粗心": "粗心大意", "马虎": "粗心大意", "careless": "粗心大意",
    "表达": "表达不规范", "规范": "表达不规范", "步骤": "表达不规范", "格式": "表达不规范",
    "时间": "时间不够", "超时": "时间不够", "time": "时间不够",
    "盲区": "知识盲区", "没学过": "知识盲区", "没学": "知识盲区", "未学": "知识盲区",
    "gap": "知识盲区", "其他": "其他", "other": "其他",
}
SUBJECTIVE_TYPES = {"简答", "论述", "作文", "写作", "翻译", "案例", "案例分析", "材料分析", "口语",
                    "证明", "实验设计", "开放题", "费曼讲解", "讲解", "辨析"}

MODES = OrderedDict([
    ("practice", "日常练习"), ("quick", "快速检测"), ("daily", "每日一练"), ("drill", "专项突破"),
    ("speed", "闪电战"), ("exam", "模拟考试"), ("redo", "错题重做"), ("mixed", "交错练习"),
    ("boss", "Boss战"), ("feynman", "费曼检验"), ("socratic", "苏格拉底追问"), ("spot", "找茬"),
    ("reverse", "反向出题"), ("recite", "背诵默写"), ("scenario", "情景应用"), ("multi", "一题多解"),
    ("survival", "生存挑战"), ("warmup", "考前热身"), ("match", "概念连连看"),
    ("pretest", "课前预测"), ("exit", "出门小测"), ("review", "复习检测"),
    ("dictation", "听写"), ("oral", "口语陪练"),
])
MODE_ALIASES = {v: k for k, v in MODES.items()}
MODE_ALIASES.update({
    "练习": "practice", "快速": "quick", "检测": "quick", "每日": "daily", "专项": "drill",
    "闪电": "speed", "模考": "exam", "模拟考": "exam", "mock": "exam", "错题": "redo",
    "重做": "redo", "交错": "mixed", "混合": "mixed", "费曼": "feynman", "苏格拉底": "socratic",
    "找错": "spot", "反向": "reverse", "默写": "recite", "背诵": "recite", "情景": "scenario",
    "生存": "survival", "热身": "warmup", "连连看": "match", "配对": "match", "预测": "pretest",
    "前测": "pretest", "出门": "exit", "复习": "review", "口语": "oral",
})

GRADE_ALIASES = {
    "again": 0, "0": 0, "忘了": 0, "忘记": 0, "不会": 0, "错": 0, "错了": 0, "wrong": 0,
    "fail": 0, "x": 0, "×": 0, "hard": 1, "1": 1, "模糊": 1, "勉强": 1, "难": 1, "半对": 1,
    "partial": 1, "good": 2, "2": 2, "会": 2, "对": 2, "记得": 2, "正确": 2, "correct": 2,
    "ok": 2, "√": 2, "✓": 2, "easy": 3, "3": 3, "简单": 3, "秒答": 3, "熟练": 3, "太简单": 3,
}
GRADE_LABELS = ["忘了", "模糊", "记得", "秒答"]
GRADE_ICONS = ["❌", "🤔", "✅", "⚡"]
EBBINGHAUS_STEPS = [1, 2, 4, 7, 15, 30, 60, 120]

LEVEL_TITLES = ["学习萌新", "求知学徒", "勤学书生", "进阶学者", "解题能手", "学霸预备",
                "知识猎人", "学霸", "学神候选", "学神"]
TREE_STAGES = [(1, "🌱", "种子发芽"), (2, "🌿", "破土小苗"), (4, "🪴", "茁壮小树"),
               (6, "🌳", "参天大树"), (8, "🌸", "繁花盛开"), (10, "🍎", "硕果累累")]
PHASE_TIPS = {
    "基础阶段": "全面过知识点，建立错题本，概念打牢比刷难题重要",
    "强化阶段": "专题突破 + 真题训练，集中攻克薄弱点",
    "冲刺阶段": "套卷限时模拟，错题回炉，查漏补缺",
    "考前调整": "回归基础与错题，保持手感，调整作息，不再硬啃难题",
    "考试日": "相信积累，先易后难，合理分配时间，加油！",
    "已结束": "考完了？记录分数并做一次考后复盘",
}

FIELD_LABELS = {
    "text": "内容", "question": "题目", "back": "背面", "subject": "科目", "topic": "知识点",
    "type": "题型", "difficulty": "难度", "user_answer": "当时的答案", "answer": "参考答案",
    "error_type": "错因", "explanation": "解析", "priority": "优先级", "status": "状态",
    "due": "截止日期", "date": "日期", "start": "开始", "end": "结束", "est": "预计用时(分)",
    "minutes": "时长(分)", "progress": "进度(%)", "total": "总量", "current": "当前进度",
    "unit": "单位", "level": "严重度(1-5)", "goal": "所属目标", "task": "关联任务",
    "quiz_id": "来源测验", "evidence": "证据", "period": "周期", "content": "正文",
    "mood": "心情(1-5)", "energy": "精力(1-5)", "focus": "专注度(1-5)", "kind": "类型",
    "cost": "所需金币", "redeemed": "兑换记录", "score": "得分", "max_score": "满分",
    "target": "目标", "postponed": "延期次数", "tags": "标签", "note": "备注", "source": "来源",
    "created_at": "创建时间", "updated_at": "更新时间", "done_at": "完成时间",
    "mastered_at": "掌握时间", "deck": "牌组", "mode": "模式", "planned": "计划时长(分)",
    "count": "题数", "correct": "答对", "title": "标题",
}
DETAIL_ORDER = ["text", "question", "back", "title", "subject", "topic", "type", "difficulty",
                "mode", "user_answer", "answer", "error_type", "explanation", "priority", "status",
                "due", "date", "start", "end", "est", "minutes", "planned", "progress", "total",
                "current", "unit", "level", "goal", "task", "quiz_id", "evidence", "period",
                "content", "mood", "energy", "focus", "kind", "cost", "redeemed", "score",
                "max_score", "count", "correct", "target", "postponed", "deck", "tags", "note",
                "source", "created_at", "updated_at", "done_at", "mastered_at"]

CMD_LABELS = {
    "add": "新增记录", "set": "记录个人信息", "unset": "删除个人信息", "update": "修改记录",
    "delete": "删除记录", "restore": "恢复记录", "clear": "清空分区", "wipe": "清空档案",
    "done": "标记完成", "reopen": "重新打开", "progress": "更新进度", "postpone": "延期",
    "quiz-log": "记录测验", "grade": "复习评分", "card-add": "添加卡片", "card-import": "导入卡片",
    "start": "开始计时", "stop": "结束计时", "log-time": "记录学习时长", "checkin": "签到",
    "redeem": "兑换奖励", "import": "导入档案", "config": "修改设置", "pause": "暂停记录",
    "resume": "恢复记录", "init": "初始化", "purge": "彻底清除", "undo": "撤销",
}
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

HOME_README = """学伴 XueBan 学习档案目录
========================
这里保存着你的个人学习档案（背景信息、目标、计划、错题、学习记录等）。

* 数据只保存在本机，学伴不会上传。
* 请不要把本目录提交到公开的 Git 仓库或发给他人（可在 .gitignore 中加入 .xueban/）。
* profiles/<档案名>/data.json 是主数据；backups/ 是自动备份；changelog.jsonl 是变更日志。
* 想彻底删除：对学伴说「清空全部档案并彻底删除」，或直接删除整个 .xueban 目录。
"""


# ═════════════════════════════ 时间与解析 ═════════════════════════════

def now():
    fake = os.environ.get("XUEBAN_NOW", "").strip()
    if fake:
        try:
            t = dt.datetime.fromisoformat(fake.replace("Z", "+00:00"))
        except ValueError:
            raise XError(f"XUEBAN_NOW 格式无效：{fake}")
        return t if t.tzinfo else t.astimezone()
    return dt.datetime.now().astimezone()


def today():
    return now().date()


def now_iso():
    return now().replace(microsecond=0).isoformat()


def parse_dt(value):
    if not value:
        return None
    try:
        t = dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.astimezone()


def to_date(value):
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def month_end(d):
    nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return nxt - dt.timedelta(days=1)


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    first = dt.date(d.year + y, m + 1, 1)
    return first.replace(day=min(d.day, month_end(first).day))


def safe_date(y, m, d, raw):
    try:
        return dt.date(y, m, d)
    except ValueError:
        raise XError(f"日期不存在：{raw}")


CN_WEEKDAY = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7, "天": 7, "七": 7}
EN_WEEKDAY = {"mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6, "sun": 7}
REL_DAYS = {"today": 0, "今天": 0, "今日": 0, "tomorrow": 1, "明天": 1, "明日": 1, "后天": 2,
            "大后天": 3, "yesterday": -1, "昨天": -1, "昨日": -1, "前天": -2}


def parse_date(value, prefer_future=True, base=None):
    """解析日期：2026-12-20 / 12-20 / 12月20日 / 今天 / 明天 / 周五 / 下周一 / +3 / 3天后 / 月底。"""
    if value is None:
        return None
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        return value
    s = str(value).strip().lower().replace(" ", "")
    if not s or s in ("none", "null", "无", "-", "不限"):
        return None
    base = base or today()
    if s in REL_DAYS:
        return base + dt.timedelta(days=REL_DAYS[s])
    m = re.fullmatch(r"\+(\d+)(?:d|天|日)?", s) or re.fullmatch(r"(\d+)(?:天|日)(?:后|以后|之后)", s)
    if m:
        return base + dt.timedelta(days=int(m.group(1)))
    m = re.fullmatch(r"\+(\d+)(?:w|周|星期)", s) or re.fullmatch(r"(\d+)(?:周|个星期|星期)(?:后|以后|之后)", s)
    if m:
        return base + dt.timedelta(weeks=int(m.group(1)))
    m = re.fullmatch(r"(\d+)个?月(?:后|以后|之后)", s)
    if m:
        return add_months(base, int(m.group(1)))
    m = re.fullmatch(r"(下下|下个|下|本|这个|这)?(?:周|星期|礼拜)([一二三四五六日天七])", s)
    if m:
        which, wd = m.group(1), CN_WEEKDAY[m.group(2)]
        monday = base - dt.timedelta(days=base.isoweekday() - 1)
        if which in ("下", "下个"):
            return monday + dt.timedelta(days=7 + wd - 1)
        if which == "下下":
            return monday + dt.timedelta(days=14 + wd - 1)
        if which in ("本", "这", "这个"):
            return monday + dt.timedelta(days=wd - 1)
        return base + dt.timedelta(days=(wd - base.isoweekday()) % 7)
    m = re.fullmatch(r"(next)?(mon|tue|wed|thu|fri|sat|sun)[a-z]*", s)
    if m:
        wd = EN_WEEKDAY[m.group(2)]
        if m.group(1):
            monday = base - dt.timedelta(days=base.isoweekday() - 1)
            return monday + dt.timedelta(days=7 + wd - 1)
        return base + dt.timedelta(days=(wd - base.isoweekday()) % 7)
    if s in ("月底", "本月底", "这个月底", "eom"):
        return month_end(base)
    if s in ("下月底", "下个月底"):
        return month_end(add_months(base, 1))
    if s in ("年底", "今年底", "eoy"):
        return dt.date(base.year, 12, 31)
    m = re.fullmatch(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})[日号]?", s)
    if m:
        return safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)), value)
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s)
    if m:
        return safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)), value)
    m = re.fullmatch(r"(\d{1,2})[-/.月](\d{1,2})[日号]?", s)
    if m:
        mo, d = int(m.group(1)), int(m.group(2))
        cand = safe_date(base.year, mo, d, value)
        if prefer_future and cand < base:
            cand = safe_date(base.year + 1, mo, d, value)
        elif not prefer_future and cand > base:
            cand = safe_date(base.year - 1, mo, d, value)
        return cand
    m = re.fullmatch(r"(\d{1,2})[日号]", s)
    if m:
        day_n = int(m.group(1))
        cand_month = base if (day_n >= base.day or not prefer_future) else add_months(base.replace(day=1), 1)
        return safe_date(cand_month.year, cand_month.month, day_n, value)
    t = parse_dt(value)
    if t:
        return t.date()
    raise XError(f"无法识别的日期：{value}（支持 2026-12-20、12-20、12月20日、今天/明天/后天、"
                 f"周五/下周一、+3、3天后、月底）")


def parse_minutes(value):
    """解析时长（分钟）：45 / 1h30m / 1.5小时 / 90分钟 / 半小时 / 1个半小时。"""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise XError("时长格式无效")
    if isinstance(value, (int, float)):
        return max(0, int(round(value)))
    s = str(value).strip().lower().replace(" ", "")
    s = s.replace("个半小时", ".5h").replace("半个小时", "0.5h").replace("半小时", "0.5h")
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return int(round(float(s)))
    total, hit = 0.0, False
    hour_units = ("小时", "个小时", "hours", "hour", "hrs", "hr", "h", "时")
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)(小时|个小时|hours|hour|hrs|hr|h|时|分钟|minutes|minute|mins|min|m|分)", s):
        hit = True
        total += float(num) * (60 if unit in hour_units else 1)
    if not hit:
        raise XError(f"无法识别的时长：{value}（示例：45、1h30m、1.5小时、90分钟）")
    return int(round(total))


def parse_clock(value, day=None):
    """解析时刻：20:10 / 2026-11-17T20:10。"""
    if not value:
        return None
    s = str(value).strip()
    m = re.fullmatch(r"(\d{1,2})[:：](\d{2})", s)
    if m:
        d = day or today()
        return dt.datetime(d.year, d.month, d.day, int(m.group(1)), int(m.group(2))).astimezone()
    t = parse_dt(s)
    if not t:
        raise XError(f"无法识别的时间：{value}（示例：20:10 或 2026-11-17T20:10）")
    return t


def clamp_int(value, lo, hi, name="数值"):
    try:
        n = int(round(float(str(value).strip().rstrip("%"))))
    except (TypeError, ValueError):
        raise XError(f"{name} 需要是数字：{value}")
    return max(lo, min(hi, n))


def to_number(value, name="数值"):
    if value is None or value == "":
        return None
    try:
        f = float(str(value).strip())
    except ValueError:
        raise XError(f"{name} 需要是数字：{value}")
    return int(f) if f.is_integer() else round(f, 2)


def parse_tags(value):
    if value is None:
        return []
    items = value if isinstance(value, (list, tuple)) else re.split(r"[,，、;；\s]+", str(value))
    return [str(x).strip().lstrip("#") for x in items if str(x).strip()]


def parse_priority(value):
    if value is None:
        return None
    key = str(value).strip().lower()
    if key not in PRIORITY_ALIASES:
        raise XError(f"优先级只能是 高/中/低（high/mid/low）：{value}")
    return PRIORITY_ALIASES[key]


def norm_status(value, sec=None):
    key = str(value).strip().lower()
    st = STATUS_ALIASES.get(key)
    if not st:
        raise XError(f"未知状态：{value}（可用：{'、'.join(sorted(set(STATUS_LABELS.values())))}）")
    if sec == "tasks" and st == "active":
        st = "doing"
    return st


def norm_error(value):
    if not value:
        return None
    s = str(value).strip()
    if s in ERROR_TYPES:
        return s
    low = s.lower()
    if low in ERROR_ALIASES:
        return ERROR_ALIASES[low]
    for key, canon in ERROR_ALIASES.items():
        if not key.isascii() and key in s:
            return canon
    return s


def norm_mode(value):
    if not value:
        return "practice"
    s = str(value).strip()
    low = s.lower()
    if low in MODES:
        return low
    return MODE_ALIASES.get(s) or MODE_ALIASES.get(low) or s


def parse_grade(value):
    key = str(value).strip().lower()
    if key in GRADE_ALIASES:
        return GRADE_ALIASES[key]
    raise XError(f"无法识别的复习评分：{value}（again/hard/good/easy 或 忘了/模糊/记得/秒答）")


def norm_section(name):
    if name is None:
        return None
    s = str(name).strip()
    low = s.lower()
    if low in SECTIONS:
        return low
    return SECTION_ALIASES.get(low) or SECTION_ALIASES.get(s)


def norm_profile_key(key):
    s = str(key).strip()
    low = s.lower()
    if low in PROFILE_FIELDS:
        return low
    return PROFILE_ALIASES.get(s) or PROFILE_ALIASES.get(low) or s


def norm_id(value):
    if value is None:
        return None
    s = str(value).strip().lstrip("#").upper()
    return s or None


def id_num(rid):
    m = re.fullmatch(r"[A-Z](\d+)", str(rid or ""))
    return int(m.group(1)) if m else 0


def auto_value(v):
    s = str(v).strip()
    if s.lower() in ("true", "yes", "on"):
        return True
    if s.lower() in ("false", "no", "off"):
        return False
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return s


SENSITIVE_PATTERNS = [
    (r"(密码|口令|password|passwd|pwd)\s*(是|为|:|：|=)\s*\S+", "密码"),
    (r"(身份证|护照|银行卡|卡号|社保|cvv|验证码|api[\s_-]?key)\s*(号|号码)?\s*(是|为|:|：|=)?\s*[0-9A-Za-z]{4,}", "证件/卡号/密钥"),
    (r"(?<!\d)\d{17}[\dXx](?!\d)", "疑似身份证号"),
    (r"(?<!\d)\d{16,19}(?!\d)", "疑似银行卡号"),
    (r"(?<!\d)1[3-9]\d{9}(?!\d)", "疑似手机号"),
]


def sensitive_hits(*texts):
    joined = " ".join(str(t) for t in texts if t)
    hits = []
    for pat, label in SENSITIVE_PATTERNS:
        if re.search(pat, joined, flags=re.IGNORECASE) and label not in hits:
            hits.append(label)
    return hits


def guard_sensitive(force, *texts):
    hits = sensitive_hits(*texts)
    if not hits:
        return
    if "密码" in hits or not force:
        raise XError(f"⚠️ 检测到敏感信息（{'、'.join(hits)}）。学伴不保存密码、证件号、银行卡、"
                     f"手机号等与学习无关的隐私信息。" + ("" if "密码" in hits else
                     "若用户坚持且确属学习需要，可加 --force。"))


# ═════════════════════════════ 显示工具 ═════════════════════════════

def short(text, n=36):
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    return s if len(s) <= n else s[: max(1, n - 1)] + "…"


def clip(text, n):
    s = str(text or "").strip()
    return s if len(s) <= n else s[:n] + "…"


def fmt_date(d, weekday=False):
    d = to_date(d)
    if d is None:
        return "-"
    s = d.strftime("%m-%d") if d.year == today().year else d.isoformat()
    return s + (" " + WEEKDAYS[d.weekday()] if weekday else "")


def rel_days(d):
    d = to_date(d)
    n = (d - today()).days
    return {0: "今天", 1: "明天", 2: "后天", -1: "昨天", -2: "前天"}.get(n, f"{n}天后" if n > 0 else f"{-n}天前")


def due_tag(d):
    d = to_date(d)
    n = (d - today()).days
    return f"逾期{-n}天" if n < 0 else rel_days(d)


def fmt_min(m):
    m = int(round(m or 0))
    h, mm = divmod(m, 60)
    if h and mm:
        return f"{h}h{mm:02d}m"
    return f"{h}h" if h else f"{mm}m"


def bar(ratio, width=10):
    ratio = max(0.0, min(1.0, float(ratio or 0)))
    full = int(round(ratio * width))
    return "█" * full + "░" * (width - full)


def spark(values):
    blocks = "▁▂▃▄▅▆▇█"
    if not values:
        return ""
    mx = max(values)
    if mx <= 0:
        return "·" * len(values)
    return "".join("·" if v <= 0 else blocks[max(0, min(7, int(round(v / mx * 7))))] for v in values)


def stars(ratio):
    if ratio is None:
        return "☆☆☆☆☆"
    n = 1 if ratio < 0.4 else 2 if ratio < 0.6 else 3 if ratio < 0.75 else 4 if ratio < 0.9 else 5
    return "★" * n + "☆" * (5 - n)


def pct(x):
    return "--" if x is None else f"{round(x * 100)}%"


def arrow(delta, unit="%"):
    if delta is None:
        return ""
    if abs(delta) < 1e-9:
        return "→ 持平"
    sign = "↑" if delta > 0 else "↓"
    val = f"{round(abs(delta) * 100)}%" if unit == "%" else unit(abs(delta))
    return f"{sign}{val}"


EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2300-\u23FF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]+ ?")


def strip_emoji(text):
    return EMOJI_RE.sub("", text)


def pval(profile, key):
    v = profile.get(key)
    return v.get("value") if isinstance(v, dict) else v


# ═════════════════════════════ 存储 ═════════════════════════════

def empty_data():
    t = now_iso()
    return OrderedDict([
        ("schema", SCHEMA_VERSION), ("app", "xueban"), ("created_at", t), ("updated_at", t),
        ("profile", OrderedDict()), ("settings", OrderedDict(DEFAULT_SETTINGS)),
        ("records", OrderedDict((k, []) for k in SECTIONS)), ("counters", {}), ("trash", []),
        ("achievements", OrderedDict()), ("active_session", None),
    ])


def migrate(raw):
    if not isinstance(raw, dict):
        raise XError("档案格式无效（不是 JSON 对象）")
    base = empty_data()
    for k in ("created_at", "updated_at", "trash", "active_session"):
        if raw.get(k) is not None:
            base[k] = raw[k]
    base["counters"] = dict(raw.get("counters") or {})
    base["achievements"] = OrderedDict(raw.get("achievements") or {})
    for k, v in (raw.get("profile") or {}).items():
        if isinstance(v, dict) and "value" in v:
            base["profile"][k] = v
        elif v not in (None, ""):
            base["profile"][k] = {"value": str(v), "updated_at": base["updated_at"], "source": "import"}
    for k, v in (raw.get("settings") or {}).items():
        base["settings"][k] = v
    recs = raw.get("records") or {}
    for sec in SECTIONS:
        base["records"][sec] = [r for r in (recs.get(sec) or []) if isinstance(r, dict)]
    if not isinstance(base["trash"], list):
        base["trash"] = []
    fix_counters(base)
    return base


def fix_counters(data):
    for sec, (prefix, _, _) in SECTIONS.items():
        mx = int(data["counters"].get(prefix, 0) or 0)
        pool = data["records"][sec] + [t.get("record", {}) for t in data["trash"] if t.get("section") == sec]
        for r in pool:
            mx = max(mx, id_num(r.get("id")))
        data["counters"][prefix] = mx


def write_json_atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(str(tmp), str(path))


def is_within(child, parent):
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def resolve_home(cli_home=None):
    if cli_home:
        return Path(cli_home).expanduser().resolve()
    env = os.environ.get("XUEBAN_HOME", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    cwd = Path.cwd().resolve()
    for d in [cwd] + list(cwd.parents):
        cand = d / DATA_DIR_NAME
        if (cand / "config.json").is_file():
            return cand
    if is_within(cwd, SKILL_DIR):
        raise XError(f"当前目录位于 skill 安装目录内（{SKILL_DIR}）。请在用户的学习文件夹里运行，"
                     f"或用 --home 指定档案目录——档案含个人信息，不能放进 skill 目录。")
    return cwd / DATA_DIR_NAME


def sanitize_profile(name):
    s = re.sub(r"[^\w\-\u4e00-\u9fff]+", "_", str(name or "default").strip())[:40]
    return s or "default"


class Store:
    def __init__(self, home, profile=None):
        self.home = Path(home)
        self.config = self._read_config()
        self.profile = sanitize_profile(profile or self.config.get("current_profile") or "default")
        self.pdir = self.home / "profiles" / self.profile
        self.path = self.pdir / "data.json"
        self.data = self._load()

    def _read_config(self):
        p = self.home / "config.json"
        if p.is_file():
            try:
                return json.loads(p.read_text("utf-8"))
            except (ValueError, OSError):
                return {}
        return {}

    def _load(self):
        if self.path.is_file():
            try:
                raw = json.loads(self.path.read_text("utf-8"))
            except ValueError as e:
                raise XError(f"档案文件损坏：{self.path}（{e}）。可运行 undo，或从 backups/ 手动恢复。")
            return migrate(raw)
        return empty_data()

    def exists(self):
        return self.path.is_file()

    def ensure_dirs(self):
        self.pdir.mkdir(parents=True, exist_ok=True)
        (self.home / "tmp").mkdir(exist_ok=True)
        cfg = self.home / "config.json"
        if not cfg.exists():
            write_json_atomic(cfg, {"app": "xueban", "version": VERSION, "current_profile": self.profile,
                                    "created_at": now_iso()})
        readme = self.home / "README.txt"
        if not readme.exists():
            readme.write_text(HOME_README, encoding="utf-8")

    def write_config(self, **kv):
        self.ensure_dirs()
        cfg = self._read_config()
        cfg.update(kv)
        write_json_atomic(self.home / "config.json", cfg)

    def _backup(self, cmd):
        bdir = self.pdir / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        existing = sorted(bdir.glob("*.json"))
        seq = 1
        if existing:
            m = re.match(r"(\d+)_", existing[-1].name)
            seq = (int(m.group(1)) + 1) if m else len(existing) + 1
        safe = re.sub(r"[^0-9A-Za-z_-]+", "-", cmd)
        shutil.copy2(str(self.path), str(bdir / f"{seq:06d}_{now().strftime('%Y%m%d-%H%M%S')}_{safe}.json"))
        for old in sorted(bdir.glob("*.json"))[:-MAX_BACKUPS]:
            try:
                old.unlink()
            except OSError:
                pass

    def log(self, cmd, msg):
        try:
            self.pdir.mkdir(parents=True, exist_ok=True)
            with open(self.pdir / "changelog.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": now_iso(), "cmd": cmd, "msg": msg}, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def save(self, cmd, msg):
        try:
            self.ensure_dirs()
            if self.path.exists():
                self._backup(cmd)
            self.data["updated_at"] = now_iso()
            write_json_atomic(self.path, self.data)
        except OSError as e:
            raise XError(f"无法写入档案目录 {self.home}：{e}\n提示：当前环境可能只允许写入工作区。"
                         f"请改用 --home <工作区内的目录>（如 --home ./.xueban）或设置环境变量 XUEBAN_HOME。",
                         code=3)
        self.log(cmd, msg)


# ═════════════════════════════ 记录操作 ═════════════════════════════

DEFAULT_STATUS = {"tasks": "todo", "exams": "upcoming", "goals": "active", "weak": "active",
                  "plans": "active", "mistakes": "active", "cards": "active", "resources": "active"}
OPEN_STATUS = {"tasks": ("todo", "doing"), "goals": ("active", "paused"), "exams": ("upcoming",),
               "weak": ("active", "improving"), "plans": ("active", "paused"), "mistakes": ("active",),
               "cards": ("active",), "resources": ("active", "paused")}


def is_open(sec, r):
    allowed = OPEN_STATUS.get(sec)
    return True if allowed is None else r.get("status", DEFAULT_STATUS.get(sec)) in allowed


def next_id(data, sec):
    prefix = SECTIONS[sec][0]
    n = int(data["counters"].get(prefix, 0) or 0) + 1
    data["counters"][prefix] = n
    return f"{prefix}{n}"


RESERVED_KEYS = {"id", "text", "created_at", "updated_at", "history"}


def new_record(data, sec, text, fields=None, source="user", rid=None):
    t = now_iso()
    rec = OrderedDict([("id", rid or next_id(data, sec)), ("text", str(text).strip())])
    for k, v in (fields or {}).items():
        if k not in RESERVED_KEYS and v is not None and v != "" and v != []:
            rec[k] = v
    if sec in DEFAULT_STATUS:
        rec.setdefault("status", DEFAULT_STATUS[sec])
    rec["source"] = source
    rec["created_at"] = t
    rec["updated_at"] = t
    data["records"][sec].append(rec)
    return rec


def find_record(data, rid):
    rid = norm_id(rid)
    if not rid or not re.fullmatch(r"[A-Z]\d+", rid):
        return None
    sec = PREFIX_TO_SECTION.get(rid[0])
    if not sec:
        return None
    for i, r in enumerate(data["records"][sec]):
        if r.get("id") == rid:
            return sec, i, r
    return None


def require_record(data, rid):
    found = find_record(data, rid)
    if not found:
        raise XError(f"找不到记录 {rid}（ID 形如 T12、W3、M5；可用 show <分区> 查看，或 trash 查看回收站）")
    return found


def normalize_fields(sec, item):
    out = OrderedDict()
    for k, v in item.items():
        if v is None:
            continue
        k = str(k).replace("-", "_")
        k = {"user": "user_answer", "reference": "answer", "q": "question", "max": "max_score",
             "front": "text", "error": "error_type"}.get(k, k)
        if sec == "sessions" and k in ("start", "end"):
            out[k] = parse_clock(v).replace(microsecond=0).isoformat()
        elif k in ("due", "end", "start", "date", "done_date"):
            future = k in ("due", "end") or (sec in ("exams", "goals", "plans") and k in ("date", "start"))
            d = parse_date(v, prefer_future=future)
            out[k] = d.isoformat() if d else None
        elif k == "priority":
            out[k] = parse_priority(v)
        elif k in ("est", "minutes", "planned"):
            out[k] = parse_minutes(v)
        elif k in ("level", "mood", "energy", "focus", "difficulty", "confidence"):
            out[k] = clamp_int(v, 1, 5, FIELD_LABELS.get(k, k))
        elif k == "progress":
            out[k] = clamp_int(v, 0, 100, "进度")
        elif k in ("tags", "evidence"):
            out[k] = parse_tags(v)
        elif k == "error_type":
            out[k] = norm_error(v)
        elif k in ("total", "current", "cost", "score", "max_score", "postponed"):
            out[k] = to_number(v, FIELD_LABELS.get(k, k))
        elif k == "status":
            out[k] = norm_status(v, sec)
        elif k == "period":
            out[k] = PERIOD_ALIASES.get(str(v).strip(), str(v).strip().lower())
        elif k in ("goal", "task", "quiz_id"):
            out[k] = norm_id(v)
        elif k == "source":
            out[k] = v if v in SOURCE_LABELS else "user"
        else:
            out[k] = v
    return out


def create_record(data, sec, item, force=False):
    item = dict(item)
    text = str(item.pop("text", "") or "").strip()
    front = str(item.pop("front", "") or "").strip()
    text = text or front
    source = item.pop("source", None) or "user"
    if source not in SOURCE_LABELS:
        source = "user"
    for k in list(item):
        if k in RESERVED_KEYS or k == "srs":
            item.pop(k)
    fields = normalize_fields(sec, item)
    if sec == "mistakes":
        text = text or str(fields.get("question") or "").strip()
        fields.setdefault("question", text)
        fields.setdefault("srs", srs_new(today() + dt.timedelta(days=1)))
    if not text:
        raise XError("内容不能为空")
    if sec in ("facts", "notes", "journal", "goals", "weak", "tasks"):
        guard_sensitive(force, text, fields.get("note"), fields.get("content"))
    if sec == "cards":
        if not fields.get("back"):
            raise XError("记忆卡片需要背面内容：--back \"…\"")
        fields.setdefault("srs", srs_new(today()))
    if sec == "goals":
        fields.setdefault("progress", 0)
    if sec == "weak":
        fields.setdefault("level", 3)
    if sec == "journal":
        fields.setdefault("date", today().isoformat())
    if sec == "resources":
        fields.setdefault("current", 0)
        fields.setdefault("unit", "章")
    if sec == "rewards":
        fields.setdefault("cost", 100)
        fields.setdefault("redeemed", [])
    return new_record(data, sec, text, fields, source=source)


# ═════════════════════════════ 间隔复习 SRS ═════════════════════════════

def srs_new(due):
    return OrderedDict([("due", due.isoformat()), ("interval", 0), ("ease", 2.5), ("reps", 0),
                        ("lapses", 0), ("streak", 0), ("box", -1), ("history", [])])


def srs_apply(srs, grade, algo="sm2", day=None):
    """按评分更新复习计划。grade: 0 忘了 / 1 模糊 / 2 记得 / 3 秒答。"""
    day = day or today()
    s = OrderedDict(srs or srs_new(day))
    ease = float(s.get("ease", 2.5) or 2.5)
    interval = int(s.get("interval", 0) or 0)
    reps = int(s.get("reps", 0) or 0)
    if algo == "ebbinghaus":
        box = int(s.get("box", -1))
        box = {0: 0, 1: max(box, 0), 2: box + 1, 3: box + 2}[grade]
        box = max(0, min(box, len(EBBINGHAUS_STEPS) - 1))
        interval = EBBINGHAUS_STEPS[box]
        s["box"] = box
    else:
        if grade == 0:
            interval, ease = 1, max(1.3, ease - 0.2)
        elif grade == 1:
            interval = 1 if reps == 0 else max(1, int(round(interval * 1.2)))
            ease = max(1.3, ease - 0.15)
        elif grade == 2:
            interval = 1 if reps == 0 else 3 if reps == 1 else max(interval + 1, int(round(interval * ease)))
        else:
            interval = 3 if reps == 0 else 6 if reps == 1 else max(interval + 2, int(round(interval * ease * 1.3)))
            ease += 0.15
        interval = min(interval, 365)
    if grade == 0:
        s["reps"], s["lapses"], s["streak"] = 0, int(s.get("lapses", 0) or 0) + 1, 0
    else:
        s["reps"] = reps + 1
        if grade >= 2:
            s["streak"] = int(s.get("streak", 0) or 0) + 1
    s["ease"] = round(ease, 2)
    s["interval"] = interval
    s["due"] = (day + dt.timedelta(days=interval)).isoformat()
    s["last"] = day.isoformat()
    hist = list(s.get("history") or [])
    hist.append([day.isoformat(), grade])
    s["history"] = hist[-40:]
    return s


def maybe_master(m, need):
    if m.get("status") == "active" and int((m.get("srs") or {}).get("streak", 0)) >= need:
        m["status"] = "mastered"
        m["mastered_at"] = now_iso()
        return True
    return False


def apply_review(sec, r, grade, algo, need, day=None):
    """更新错题/卡片的复习计划。返回 'mastered'（斩杀）/ 'revived'（已掌握的错题又错了）/ None。"""
    r["srs"] = srs_apply(r.get("srs"), grade, algo, day)
    r["updated_at"] = now_iso()
    if sec != "mistakes":
        return None
    if r.get("status") == "mastered" and grade == 0:
        r["status"] = "active"
        r.pop("mastered_at", None)
        return "revived"
    return "mastered" if maybe_master(r, need) else None


def due_items(data, ahead=0, subject=None, kind=None):
    limit = today() + dt.timedelta(days=ahead)
    out = []
    for sec in ("mistakes", "cards"):
        if kind and kind != sec:
            continue
        for r in data["records"][sec]:
            if r.get("status", "active") != "active":
                continue
            if subject and r.get("subject") != subject:
                continue
            due = to_date((r.get("srs") or {}).get("due")) or today()
            if due <= limit:
                out.append((sec, r, due))
    out.sort(key=lambda x: (x[2], 0 if x[0] == "mistakes" else 1, id_num(x[1]["id"])))
    return out


# ═════════════════════════════ 统计与分析 ═════════════════════════════

def iter_attempts(data):
    for qz in data["records"]["quizzes"]:
        d = qz.get("date") or str(qz.get("created_at", ""))[:10]
        for i, q in enumerate(qz.get("questions") or []):
            ratio = q.get("ratio")
            if ratio is None:
                ratio = 1.0 if q.get("correct") else 0.0
            yield {
                "date": d, "quiz": qz.get("id"), "idx": i,
                "subject": q.get("subject") or qz.get("subject") or "未分类",
                "topic": q.get("topic") or qz.get("topic") or "综合",
                "ratio": float(ratio), "result": q.get("result") or ("correct" if q.get("correct") else "wrong"),
                "difficulty": int(q.get("difficulty", 3) or 3), "confidence": q.get("confidence"),
                "error_type": q.get("error_type"), "mode": qz.get("mode"),
            }


def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def topic_table(data, subject=None, since=None):
    groups = OrderedDict()
    for a in iter_attempts(data):
        if subject and a["subject"] != subject:
            continue
        if since and a["date"] < since.isoformat():
            continue
        groups.setdefault((a["subject"], a["topic"]), []).append(a)
    rows = []
    for (subj, topic), atts in groups.items():
        atts.sort(key=lambda a: (a["date"], id_num(a["quiz"]), a["idx"]))
        wsum = vsum = 0.0
        for rank, a in enumerate(reversed(atts[-20:])):
            w = (0.85 ** rank) * (0.6 + 0.2 * max(1, min(5, a["difficulty"])))
            wsum += w
            vsum += w * a["ratio"]
        last5, prev5 = atts[-5:], atts[-10:-5]
        trend = None
        if len(last5) >= 3 and len(prev5) >= 3:
            trend = _mean(a["ratio"] for a in last5) - _mean(a["ratio"] for a in prev5)
        rows.append({
            "subject": subj, "topic": topic, "n": len(atts),
            "accuracy": _mean(a["ratio"] for a in atts), "mastery": vsum / wsum if wsum else None,
            "last_date": atts[-1]["date"], "trend": trend,
            "recent_acc": _mean(a["ratio"] for a in last5),
            "recent_diff": _mean(a["difficulty"] for a in last5),
        })
    return rows


def activity_map(data):
    act = defaultdict(Counter)
    for s in data["records"]["sessions"]:
        d = str(s.get("start") or s.get("date") or s.get("created_at", ""))[:10]
        act[d]["minutes"] += int(s.get("minutes", 0) or 0)
        act[d]["sessions"] += 1
    for qz in data["records"]["quizzes"]:
        d = qz.get("date") or str(qz.get("created_at", ""))[:10]
        qs = qz.get("questions") or []
        act[d]["quizzes"] += 1
        act[d]["questions"] += len(qs)
        act[d]["correct"] += sum(1 for q in qs if q.get("correct"))
    for t in data["records"]["tasks"]:
        if t.get("status") == "done" and t.get("done_at"):
            act[str(t["done_at"])[:10]]["tasks"] += 1
    for sec in ("mistakes", "cards"):
        for r in data["records"][sec]:
            for h in (r.get("srs") or {}).get("history") or []:
                act[str(h[0])[:10]]["reviews"] += 1
    for j in data["records"]["journal"]:
        act[str(j.get("date") or j.get("created_at", ""))[:10]]["journal"] += 1
    return act


def streaks(act):
    t = today()
    days = sorted({to_date(d) for d, c in act.items() if d and sum(c.values()) > 0} - {None})
    days = [d for d in days if d <= t]
    longest = run = 0
    prev = None
    for d in days:
        run = run + 1 if prev and (d - prev).days == 1 else 1
        longest = max(longest, run)
        prev = d
    s = set(days)
    start = t if t in s else (t - dt.timedelta(days=1) if (t - dt.timedelta(days=1)) in s else None)
    cur = 0
    d = start
    while d and d in s:
        cur += 1
        d -= dt.timedelta(days=1)
    return cur, longest, t in s


def xp_events(data):
    """(日期, XP, 类别)。XP 由记录实时推导，删除记录会同步扣除，无法刷分。"""
    ev = []
    R = data["records"]
    for t in R["tasks"]:
        if t.get("status") == "done" and to_date(t.get("done_at")):
            ev.append((to_date(t["done_at"]), 15 if t.get("priority") == "high" else 10, "完成任务"))
    for g in R["goals"]:
        if g.get("status") == "done" and to_date(g.get("done_at")):
            ev.append((to_date(g["done_at"]), 50, "达成目标"))
    for e in R["exams"]:
        if e.get("status") == "done" and to_date(e.get("done_at")):
            ev.append((to_date(e["done_at"]), 30, "完成考试"))
    for qz in R["quizzes"]:
        d = to_date(qz.get("date") or qz.get("created_at"))
        for q in qz.get("questions") or []:
            res = q.get("result") or ("correct" if q.get("correct") else "wrong")
            ev.append((d, 2 + (3 if res == "correct" else 1 if res == "partial" else 0), "答题"))
    for m in R["mistakes"]:
        if m.get("status") == "mastered" and to_date(m.get("mastered_at")):
            ev.append((to_date(m["mastered_at"]), 20, "斩杀错题"))
    for sec in ("mistakes", "cards"):
        for r in R[sec]:
            for h in (r.get("srs") or {}).get("history") or []:
                if to_date(h[0]):
                    ev.append((to_date(h[0]), 1, "复习"))
    for s in R["sessions"]:
        d = to_date(s.get("start") or s.get("date") or s.get("created_at"))
        mins = min(int(s.get("minutes", 0) or 0), 240)
        if d and mins >= 5:
            ev.append((d, mins // 5, "专注学习"))
    for d in sorted({to_date(j.get("date") or j.get("created_at")) for j in R["journal"]} - {None}):
        ev.append((d, 5, "学习日志"))
    for key, d in (data.get("achievements") or {}).items():
        if to_date(d):
            ev.append((to_date(d), 20, "成就"))
    return [e for e in ev if e[0] is not None]


def total_xp(data):
    return sum(x for _, x, _ in xp_events(data))


def coins(data):
    spent = sum(int(r.get("cost", 0) or 0) * len(r.get("redeemed") or []) for r in data["records"]["rewards"])
    return max(0, total_xp(data) - spent)


def level_info(xp):
    lv = 1
    while 50 * lv * (lv + 1) <= xp:
        lv += 1
    floor, nxt = 50 * (lv - 1) * lv, 50 * lv * (lv + 1)
    title = LEVEL_TITLES[lv - 1] if lv <= len(LEVEL_TITLES) else f"学神·{lv}"
    icon, stage = TREE_STAGES[0][1], TREE_STAGES[0][2]
    for need, ic, st in TREE_STAGES:
        if lv >= need:
            icon, stage = ic, st
    return {"level": lv, "title": title, "xp": xp, "floor": floor, "next": nxt, "tree": icon, "stage": stage}


def phase_of(days):
    if days < 0:
        return "已结束"
    if days == 0:
        return "考试日"
    if days <= 7:
        return "考前调整"
    if days <= 30:
        return "冲刺阶段"
    if days <= 90:
        return "强化阶段"
    return "基础阶段"


def exam_countdowns(data):
    rows = []
    for e in data["records"]["exams"]:
        if e.get("status") == "done" or not to_date(e.get("date")):
            continue
        n = (to_date(e["date"]) - today()).days
        rows.append((e, n, phase_of(n)))
    rows.sort(key=lambda x: (x[1] < 0, abs(x[1])))
    return rows


def today_tasks(data):
    t0 = today()
    out = []
    for t in data["records"]["tasks"]:
        if t.get("status") not in ("todo", "doing"):
            continue
        due = to_date(t.get("due"))
        if due and due < t0:
            out.append((0, (due - t0).days, t, f"逾期{(t0 - due).days}天"))
        elif due == t0:
            out.append((1, 0, t, "今天截止"))
        elif t.get("status") == "doing":
            out.append((2, 0, t, "进行中"))
        elif t.get("priority") == "high":
            out.append((3, 0, t, "高优先"))
        elif due and (due - t0).days <= 2:
            out.append((4, (due - t0).days, t, f"{rel_days(due)}截止"))
    out.sort(key=lambda x: (x[0], x[1], id_num(x[2]["id"])))
    return [(t, tag) for _, _, t, tag in out]


def weak_matches(w, row):
    topic = row["topic"]
    if w.get("subject") and row["subject"] != "未分类" and w.get("subject") != row["subject"]:
        return False
    wt = (w.get("topic") or "") + " " + (w.get("text") or "")
    return bool(topic) and topic != "综合" and (topic in wt or (w.get("topic") and w["topic"] in topic))


def period_summary(data, start, end):
    act = activity_map(data)
    days = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]
    R = data["records"]

    def inrange(v):
        d = to_date(v)
        return d is not None and start <= d <= end

    by_subject = Counter()
    for s in R["sessions"]:
        if inrange(s.get("start") or s.get("date") or s.get("created_at")):
            by_subject[s.get("subject") or "未分类"] += int(s.get("minutes", 0) or 0)
    attempts = [a for a in iter_attempts(data) if inrange(a["date"])]
    err = Counter(a["error_type"] for a in attempts if a["result"] != "correct" and a["error_type"])
    return {
        "start": start, "end": end, "days": days,
        "minutes_by_day": [act.get(d.isoformat(), Counter())["minutes"] for d in days],
        "minutes": sum(act.get(d.isoformat(), Counter())["minutes"] for d in days),
        "by_subject": by_subject,
        "active_days": sum(1 for d in days if sum(act.get(d.isoformat(), Counter()).values()) > 0),
        "quizzes": len({a["quiz"] for a in attempts}), "questions": len(attempts),
        "accuracy": _mean(a["ratio"] for a in attempts), "errors": err,
        "tasks_done": sum(1 for t in R["tasks"] if t.get("status") == "done" and inrange(t.get("done_at"))),
        "tasks_new": sum(1 for t in R["tasks"] if inrange(t.get("created_at"))),
        "mistakes_new": sum(1 for m in R["mistakes"] if inrange(m.get("created_at"))),
        "mistakes_mastered": sum(1 for m in R["mistakes"] if inrange(m.get("mastered_at"))),
        "reviews": sum(act.get(d.isoformat(), Counter())["reviews"] for d in days),
        "xp": sum(x for d, x, _ in xp_events(data) if start <= d <= end),
        "attempts": attempts,
    }


def last_activity_line(data, act):
    t = today()
    past = sorted(d for d, c in act.items() if d and d < t.isoformat() and sum(c.values()) > 0)
    if not past:
        return None
    d = past[-1]
    c = act[d]
    bits = []
    if c["minutes"]:
        bits.append(f"学习 {fmt_min(c['minutes'])}")
    if c["questions"]:
        bits.append(f"做题 {c['questions']} 道（对 {c['correct']}）")
    if c["reviews"]:
        bits.append(f"复习 {c['reviews']} 次")
    if c["tasks"]:
        bits.append(f"完成任务 {c['tasks']} 个")
    return f"🕒 上次学习：{rel_days(d)}（{fmt_date(d)}）· " + " · ".join(bits or ["有学习记录"])


# ═════════════════════════════ 成就 ═════════════════════════════

def _ctx(data):
    R = data["records"]
    act = activity_map(data)
    cur, longest, _ = streaks(act)
    atts = sorted(iter_attempts(data), key=lambda a: (a["date"], id_num(a["quiz"]), a["idx"]))
    combo = best = 0
    for a in atts:
        combo = combo + 1 if a["result"] == "correct" else 0
        best = max(best, combo)
    days = sorted({to_date(d) for d, c in act.items() if sum(c.values()) > 0} - {None})
    gap = max([(b - a).days for a, b in zip(days, days[1:])] or [0])
    timed = [s for s in R["sessions"] if s.get("start")]
    hours = [parse_dt(s["start"]).hour for s in timed if parse_dt(s["start"])]
    ends = [parse_dt(s["end"]).hour for s in timed if s.get("end") and parse_dt(s["end"])]
    hi_conf = [a for a in atts if (a["confidence"] or 0) >= 4]
    quiz_acc = []
    for q in R["quizzes"]:
        qs = q.get("questions") or []
        if qs:
            quiz_acc.append((q.get("mode"), len(qs), sum(1 for x in qs if x.get("correct")) / len(qs)))
    return {
        "has_any": bool(data["profile"]) or any(R[s] for s in SECTIONS),
        "goals": len(R["goals"]), "quizzes": len(R["quizzes"]), "questions": len(atts),
        "combo": best, "perfect": any(n >= 5 and acc >= 0.999 for _, n, acc in quiz_acc),
        "boss": any(m == "boss" and acc >= 0.8 for m, _, acc in quiz_acc),
        "mock": sum(1 for m, _, _ in quiz_acc if m == "exam"),
        "feynman": sum(1 for m, _, _ in quiz_acc if m == "feynman"),
        "mastered": sum(1 for m in R["mistakes"] if m.get("status") == "mastered"),
        "longest": longest, "minutes": sum(int(s.get("minutes", 0) or 0) for s in R["sessions"]),
        "tasks_done": sum(1 for t in R["tasks"] if t.get("status") == "done"),
        "cards": len(R["cards"]), "reviews": sum(c["reviews"] for c in act.values()),
        "early": any(4 <= h < 7 for h in hours), "night": any(h >= 23 or h < 4 for h in ends),
        "comeback": gap >= 8, "plans": len(R["plans"]),
        "goal_done": any(g.get("status") == "done" for g in R["goals"]),
        "journal": len(R["journal"]),
        "subjects": len({a["subject"] for a in atts if a["subject"] != "未分类"}),
        "calibrated": len(hi_conf) >= 20 and _mean(a["ratio"] for a in hi_conf) >= 0.9,
        "deep": any(int(s.get("minutes", 0) or 0) >= 90 for s in timed),
        "pomodoros": sum(1 for s in R["sessions"] if int(s.get("minutes", 0) or 0) >= 20),
        "redeemed": any(r.get("redeemed") for r in R["rewards"]),
    }


ACHIEVEMENTS = [
    ("hello", "初来乍到", "建立学习档案", lambda c: c["has_any"]),
    ("first_goal", "立下目标", "记录第一个学习目标", lambda c: c["goals"] >= 1),
    ("first_quiz", "初试锋芒", "完成第一次测验", lambda c: c["quizzes"] >= 1),
    ("perfect", "满分达人", "单次测验（≥5 题）全部答对", lambda c: c["perfect"]),
    ("combo10", "十连对", "连续答对 10 道题", lambda c: c["combo"] >= 10),
    ("combo30", "势如破竹", "连续答对 30 道题", lambda c: c["combo"] >= 30),
    ("q100", "百题斩", "累计答题 100 道", lambda c: c["questions"] >= 100),
    ("q500", "题海泳将", "累计答题 500 道", lambda c: c["questions"] >= 500),
    ("q2000", "刷题宗师", "累计答题 2000 道", lambda c: c["questions"] >= 2000),
    ("slayer1", "初次斩杀", "第一次把错题彻底拿下", lambda c: c["mastered"] >= 1),
    ("slayer10", "错题终结者", "斩杀 10 道错题", lambda c: c["mastered"] >= 10),
    ("slayer50", "错题粉碎机", "斩杀 50 道错题", lambda c: c["mastered"] >= 50),
    ("streak3", "三日不辍", "连续学习 3 天", lambda c: c["longest"] >= 3),
    ("streak7", "一周全勤", "连续学习 7 天", lambda c: c["longest"] >= 7),
    ("streak21", "习惯养成", "连续学习 21 天", lambda c: c["longest"] >= 21),
    ("streak100", "百日筑基", "连续学习 100 天", lambda c: c["longest"] >= 100),
    ("hour10", "十小时修炼", "累计专注学习 10 小时", lambda c: c["minutes"] >= 600),
    ("hour100", "百小时匠人", "累计专注学习 100 小时", lambda c: c["minutes"] >= 6000),
    ("task10", "说到做到", "完成 10 个学习任务", lambda c: c["tasks_done"] >= 10),
    ("task100", "执行力MAX", "完成 100 个学习任务", lambda c: c["tasks_done"] >= 100),
    ("cards50", "卡片收藏家", "创建 50 张记忆卡片", lambda c: c["cards"] >= 50),
    ("review100", "复习狂魔", "完成 100 次复习", lambda c: c["reviews"] >= 100),
    ("early", "早起鸟", "清晨 7 点前开始学习", lambda c: c["early"]),
    ("night", "夜猫子", "23 点后还在学习（记得早点睡）", lambda c: c["night"]),
    ("comeback", "王者归来", "中断一周以上后重新开始学习", lambda c: c["comeback"]),
    ("boss", "Boss 终结者", "Boss 战正确率 ≥ 80%", lambda c: c["boss"]),
    ("mock3", "模考实战家", "完成 3 次模拟考试", lambda c: c["mock"] >= 3),
    ("feynman", "费曼传人", "完成一次费曼讲解检验", lambda c: c["feynman"] >= 1),
    ("planner", "规划大师", "制定 3 份学习计划", lambda c: c["plans"] >= 3),
    ("goal_done", "梦想成真", "达成一个学习目标", lambda c: c["goal_done"]),
    ("journal7", "反思者", "写下 7 篇学习日志/签到", lambda c: c["journal"] >= 7),
    ("all_round", "全面发展", "3 个以上科目都有测验记录", lambda c: c["subjects"] >= 3),
    ("calibrated", "自知之明", "有把握的题（≥20 道）正确率 ≥ 90%", lambda c: c["calibrated"]),
    ("deep", "心流时刻", "单次专注 ≥ 90 分钟", lambda c: c["deep"]),
    ("pomodoro10", "番茄大户", "完成 10 个 ≥20 分钟的专注时段", lambda c: c["pomodoros"] >= 10),
    ("reward", "犒赏自己", "兑换一次奖励", lambda c: c["redeemed"]),
]


def check_achievements(data):
    ctx = _ctx(data)
    unlocked = data.setdefault("achievements", OrderedDict())
    new = []
    for key, name, desc, fn in ACHIEVEMENTS:
        if key in unlocked:
            continue
        try:
            ok = fn(ctx)
        except Exception:
            ok = False
        if ok:
            unlocked[key] = today().isoformat()
            new.append((key, name, desc))
    return new


def commit(store, cmd, msg):
    new = check_achievements(store.data)
    store.save(cmd, msg)
    return [f"🏆 新成就解锁：{name} —— {desc}（+20 XP）" for _, name, desc in new]


# ═════════════════════════════ 格式化记录 ═════════════════════════════

def tag_of(r):
    parts = [x for x in (r.get("subject"), r.get("topic")) if x]
    return f"[{'/'.join(parts)}] " if parts else ""


def fmt_line(sec, r):
    rid, st = r.get("id", "?"), r.get("status")
    tag, text = tag_of(r), short(r.get("text"), 40)
    if sec == "tasks":
        pr = r.get("priority")
        mark = {"done": "✅", "dropped": "🚫"}.get(st) or ("🔴" if pr == "high" else "🟡" if pr == "mid" else "⚪")
        parts = [f"{mark} {rid} {tag}{text}"]
        if st == "doing":
            parts.append("进行中")
        if r.get("due") and st not in ("done", "dropped"):
            parts.append(f"截止 {fmt_date(r['due'])}（{due_tag(r['due'])}）")
        if r.get("est"):
            parts.append(f"预计 {fmt_min(r['est'])}")
        if st == "done" and r.get("done_at"):
            parts.append(f"完成于 {fmt_date(r['done_at'])}")
        if r.get("postponed"):
            parts.append(f"已延期 {r['postponed']} 次")
        if r.get("goal"):
            parts.append(f"→ {r['goal']}")
        return " · ".join(parts)
    if sec == "goals":
        p = int(r.get("progress", 0) or 0)
        s = f"{rid} {tag}{text} · {bar(p / 100)} {p}%"
        if r.get("due"):
            s += f" · 目标日 {fmt_date(r['due'])}"
        if st != "active":
            s += f" · {STATUS_LABELS.get(st, st)}"
        return s
    if sec == "exams":
        s = f"{rid} {tag}{text}"
        d = to_date(r.get("date"))
        if d:
            n = (d - today()).days
            s += f" · {d.isoformat()}"
            if st == "done":
                s += " · 已考完" + (f"（{r['score']} 分）" if r.get("score") is not None else "")
            elif n >= 0:
                s += f" · 还有 {n} 天（{phase_of(n)}）"
            else:
                s += f" · 已过 {-n} 天（待复盘）"
        else:
            s += " · 日期未定"
        if r.get("target"):
            s += f" · 目标 {r['target']}"
        return s
    if sec == "weak":
        lv = int(r.get("level", 3) or 3)
        s = f"{rid} {tag}{text} · 严重度 {'●' * lv}{'○' * (5 - lv)}"
        if st not in (None, "active"):
            s += f" · {STATUS_LABELS.get(st, st)}"
        return s + f" · {SOURCE_LABELS.get(r.get('source'), '')} {fmt_date(r.get('created_at'))}"
    if sec == "plans":
        per = r.get("period")
        s = f"{rid} {'[' + PERIOD_LABELS.get(per, per) + '] ' if per else ''}{text}"
        if r.get("start") or r.get("end"):
            s += f" · {fmt_date(r.get('start')) if r.get('start') else '?'} ~ {fmt_date(r.get('end')) if r.get('end') else '?'}"
        if r.get("progress") is not None:
            s += f" · {r['progress']}%"
        return s + f" · {STATUS_LABELS.get(st, st)}"
    if sec == "mistakes":
        srs = r.get("srs") or {}
        s = f"{rid} {tag}{short(r.get('question') or r.get('text'), 36)}"
        if r.get("error_type"):
            s += f" · 错因：{r['error_type']}"
        if st == "mastered":
            return s + " · 🗡️ 已斩杀"
        if srs.get("due"):
            s += f" · 复习 {fmt_date(srs['due'])}（{due_tag(srs['due'])}）· 连对 {srs.get('streak', 0)}"
        return s
    if sec == "cards":
        srs = r.get("srs") or {}
        s = f"{rid} {tag}{short(r.get('text'), 24)} → {short(r.get('back'), 24)}"
        return s + (f" · 下次 {fmt_date(srs['due'])}" if srs.get("due") and st == "active" else f" · {STATUS_LABELS.get(st, st)}")
    if sec == "quizzes":
        cnt = r.get("count") or len(r.get("questions") or [])
        acc = (r.get("score", 0) / r["max_score"]) if r.get("max_score") else None
        s = f"{rid} {fmt_date(r.get('date'))} {tag}{MODES.get(r.get('mode'), r.get('mode') or '')} · 对 {r.get('correct', 0)}/{cnt} · 得分率 {pct(acc)}"
        return s + (f" · {fmt_min(r['minutes'])}" if r.get("minutes") else "")
    if sec == "sessions":
        st_dt, en_dt = parse_dt(r.get("start")), parse_dt(r.get("end"))
        when = f"{fmt_date(st_dt)} {st_dt:%H:%M}-{en_dt:%H:%M}" if st_dt and en_dt else fmt_date(r.get("date") or r.get("created_at"))
        s = f"{rid} {when} {r.get('subject') or ''} {fmt_min(r.get('minutes'))}"
        if r.get("focus"):
            s += f" · 专注 {r['focus']}/5"
        if r.get("task"):
            s += f" · {r['task']}"
        return s + (f" · {short(r['note'], 20)}" if r.get("note") else "")
    if sec == "journal":
        s = f"{rid} {fmt_date(r.get('date'))}" + (" 签到" if r.get("kind") == "checkin" else "")
        if r.get("mood"):
            s += f" · 心情 {r['mood']}/5"
        if r.get("energy"):
            s += f" · 精力 {r['energy']}/5"
        return s + f" · {short(r.get('text'), 30)}"
    if sec == "resources":
        tot, cur, unit = r.get("total"), r.get("current", 0) or 0, r.get("unit", "")
        s = f"{rid} {tag}{text}"
        if tot:
            s += f" · {cur}/{tot} {unit} {bar(cur / tot)} {pct(cur / tot)}"
        elif cur:
            s += f" · 已学 {cur} {unit}"
        return s + ("" if st == "active" else f" · {STATUS_LABELS.get(st, st)}")
    if sec == "rewards":
        n = len(r.get("redeemed") or [])
        return f"{rid} {text} · {r.get('cost', 0)} 金币" + (f" · 已兑换 {n} 次" if n else "")
    if sec == "facts":
        return f"{rid} {text} · {SOURCE_LABELS.get(r.get('source'), '')} {fmt_date(r.get('created_at'))}"
    return f"{rid} {tag}{text}"


def fmt_detail(sec, r):
    lines = [f"{SECTIONS[sec][2]} {r['id']} · {SECTIONS[sec][1]}"]
    keys = [k for k in DETAIL_ORDER if k in r] + [k for k in r if k not in DETAIL_ORDER and k not in ("id", "srs", "questions")]
    if sec == "mistakes" and r.get("question"):
        keys = [k for k in keys if k != "text"]
    for k in keys:
        v = r.get(k)
        if v in (None, "", []):
            continue
        if k == "status":
            v = STATUS_LABELS.get(v, v)
        elif k == "source":
            v = SOURCE_LABELS.get(v, v)
        elif k == "priority":
            v = PRIORITY_LABELS.get(v, v)
        elif k in ("tags", "evidence"):
            v = "、".join(str(x) for x in v)
        elif k == "redeemed":
            v = f"{len(v)} 次（最近 {v[-1]}）"
        elif k in ("created_at", "updated_at", "done_at", "mastered_at", "start", "end") and "T" in str(v):
            v = str(v).replace("T", " ")[:16]
        elif k == "mode":
            v = MODES.get(v, v)
        elif k == "period":
            v = PERIOD_LABELS.get(v, v)
        label = FIELD_LABELS.get(k, k)
        if isinstance(v, str) and "\n" in v:
            lines.append(f"  {label}：")
            lines += ["    " + ln for ln in v.splitlines()]
        else:
            lines.append(f"  {label}：{v}")
    srs = r.get("srs")
    if srs:
        hist = srs.get("history") or []
        lines.append(f"  复习计划：下次 {srs.get('due')}（{due_tag(srs.get('due'))}）· 间隔 {srs.get('interval', 0)} 天 · "
                     f"连对 {srs.get('streak', 0)} · 遗忘 {srs.get('lapses', 0)} 次 · 已复习 {len(hist)} 次")
    if sec == "quizzes":
        for i, q in enumerate(r.get("questions") or [], 1):
            icon = {"correct": "✅", "partial": "🟡"}.get(q.get("result"), "❌")
            s = f"  {i}. {icon} [{q.get('topic', '')}·L{q.get('difficulty', 3)}] {short(q.get('q'), 50)} · {q.get('score')}/{q.get('max_score')}"
            if q.get("error_type"):
                s += f" · {q['error_type']}"
            if q.get("mistake_id"):
                s += f" → {q['mistake_id']}"
            lines.append(s)
    return "\n".join(lines)


# ═════════════════════════════ 命令：档案 ═════════════════════════════

def load_payload(data_arg, file_arg):
    if data_arg:
        try:
            return json.loads(data_arg)
        except ValueError as e:
            raise XError(f"--data 不是合法 JSON：{e}（复杂内容建议先写入 UTF-8 文件，再用 --file 传入）")
    if file_arg:
        p = Path(file_arg).expanduser()
        if not p.is_file():
            raise XError(f"找不到文件：{p}")
        try:
            return json.loads(p.read_text("utf-8-sig"))
        except ValueError as e:
            raise XError(f"{p} 不是合法 JSON：{e}")
    return None


RECORD_FLAGS = ["subject", "topic", "tags", "due", "date", "start", "end", "priority", "est", "goal",
                "task", "level", "status", "note", "source", "content", "question", "answer",
                "user_answer", "error_type", "explanation", "type", "difficulty", "back", "deck",
                "total", "current", "unit", "cost", "period", "mood", "energy", "focus", "minutes",
                "score", "target", "evidence", "kind", "progress"]


def flag_fields(args):
    out = OrderedDict()
    for k in RECORD_FLAGS:
        v = getattr(args, k, None)
        if v is not None:
            out[k] = v
    cf = getattr(args, "content_file", None)
    if cf:
        p = Path(cf).expanduser()
        if not p.is_file():
            raise XError(f"找不到文件：{p}")
        out["content"] = p.read_text("utf-8-sig")
    for kv in getattr(args, "set", None) or []:
        if "=" not in kv:
            raise XError(f"--set 需要 key=value 形式：{kv}")
        k, v = kv.split("=", 1)
        out[k.strip()] = auto_value(v)
    return out


def cmd_init(store, args):
    if store.exists():
        return f"✅ 档案已存在：{store.path}", {"path": str(store.path), "created": False}
    store.save("init", "初始化档案")
    return (f"🎉 已创建学习档案：{store.path}\n（档案只在本机；请勿提交到公开仓库）",
            {"path": str(store.path), "created": True})


def cmd_set(store, args):
    key = norm_profile_key(args.key)
    value = " ".join(args.value).strip()
    if not value:
        raise XError("值不能为空；要删除请用 unset")
    guard_sensitive(args.force, f"{key}：{value}")
    if re.search(r"(手机|电话|住址|家庭地址|门牌|qq号|微信号)", key, flags=re.IGNORECASE) and not args.force:
        raise XError(f"⚠️「{key}」属于联系方式/住址类隐私，与学习无关，学伴默认不保存。若用户坚持，可加 --force。")
    old = pval(store.data["profile"], key)
    store.data["profile"][key] = OrderedDict([("value", value), ("updated_at", now_iso()),
                                              ("source", "confirmed" if args.confirmed else "user")])
    label = PROFILE_FIELDS.get(key, key)
    msg = f"📝 已记住 {label}：{value}" if old is None else f"✏️ 已更新 {label}：{old} → {value}"
    return "\n".join([msg] + commit(store, "set", f"{label}={value}")), {"key": key, "value": value, "old": old}


def cmd_unset(store, args):
    keys = [norm_profile_key(k) for k in args.keys]
    removed = []
    for k in keys:
        if k in store.data["profile"]:
            removed.append((k, pval(store.data["profile"], k)))
            del store.data["profile"][k]
    if not removed:
        raise XError(f"档案里没有这些字段：{'、'.join(args.keys)}")
    commit(store, "unset", "、".join(k for k, _ in removed))
    return "🗑️ 已删除个人信息：" + "；".join(f"{PROFILE_FIELDS.get(k, k)}（原为 {v}）" for k, v in removed), {"removed": [k for k, _ in removed]}


def cmd_add(store, args):
    sec = norm_section(args.section)
    if not sec:
        raise XError(f"未知分区：{args.section}。可用：{'、'.join(f'{k}({v[1]})' for k, v in SECTIONS.items())}")
    if sec in ("quizzes", "sessions"):
        raise XError("测验请用 `quiz log`；学习时长请用 `log-time` 或 `start`/`stop`。")
    payload = load_payload(args.data, args.file)
    if payload is not None:
        items = payload if isinstance(payload, list) else [payload]
        common = flag_fields(args)
        items = [dict(list(common.items()) + list(it.items())) if isinstance(it, dict) else dict(common, text=str(it)) for it in items]
    else:
        items = [dict(flag_fields(args), text=" ".join(args.text or []).strip() or (args.text_opt or ""))]
    created = [create_record(store.data, sec, it, force=args.force) for it in items]
    if sec == "exams" and any(not r.get("date") for r in created):
        warn = ["⚠️ 有考试未设置日期：问用户考试日期后执行 update <ID> --date YYYY-MM-DD"]
    else:
        warn = []
    lines = [f"📝 已记录 {SECTIONS[sec][1]}：{fmt_line(sec, r)}" for r in created[:20]]
    if len(created) > 20:
        lines.append(f"…共 {len(created)} 条")
    lines += warn + commit(store, "add", f"{sec}: " + "、".join(r["id"] for r in created))
    return "\n".join(lines), {"ids": [r["id"] for r in created], "section": sec}


def cmd_update(store, args):
    sec, idx, r = require_record(store.data, args.id)
    fields = flag_fields(args)
    if args.text_opt:
        fields["text"] = args.text_opt
    payload = load_payload(args.data, args.file)
    if isinstance(payload, dict):
        fields.update(payload)
    unset = parse_tags(args.unset) if args.unset else []
    if not fields and not unset:
        raise XError("没有要修改的内容（例如 --text、--due、--status、--set key=value、--unset 字段）")
    if "text" in fields:
        text = str(fields.pop("text")).strip()
        if not text:
            raise XError("内容不能为空")
        if sec in ("facts", "notes", "journal", "goals", "weak", "tasks"):
            guard_sensitive(args.force, text)
        fields_norm = normalize_fields(sec, fields)
        fields_norm["text"] = text
    else:
        fields_norm = normalize_fields(sec, fields)
    if sec in ("mistakes", "cards") and fields_norm.get("due"):
        r["srs"] = OrderedDict(r.get("srs") or srs_new(today()))
        old_due = r["srs"].get("due")
        r["srs"]["due"] = fields_norm.pop("due")
        fields_norm["__srs_due"] = (old_due, r["srs"]["due"])
    changes = []
    if "__srs_due" in fields_norm:
        a, b = fields_norm.pop("__srs_due")
        changes.append(f"下次复习：{a} → {b}")
    for k, v in fields_norm.items():
        if k in ("id", "created_at"):
            continue
        old = r.get(k)
        if old != v:
            r[k] = v
            changes.append(f"{FIELD_LABELS.get(k, k)}：{short(old, 20) if old not in (None, '') else '（空）'} → {short(v, 30)}")
    for k in unset:
        k = k.replace("-", "_")
        if k in r and k not in ("id", "text", "created_at", "source"):
            changes.append(f"{FIELD_LABELS.get(k, k)}：已清除")
            del r[k]
    if sec == "tasks" and r.get("status") == "done" and not r.get("done_at"):
        r["done_at"] = now_iso()
    if not changes:
        return f"（{r['id']} 没有变化）", {"id": r["id"], "changes": []}
    r["updated_at"] = now_iso()
    lines = [f"✏️ 已更新 {r['id']}：" + "；".join(changes)] + commit(store, "update", f"{r['id']}: " + "; ".join(changes))
    return "\n".join(lines), {"id": r["id"], "changes": changes}


def cmd_delete(store, args):
    done_ids = []
    for rid in args.ids:
        sec, idx, r = require_record(store.data, rid)
        store.data["records"][sec].pop(idx)
        store.data["trash"].append({"section": sec, "record": r, "deleted_at": now_iso()})
        done_ids.append((r["id"], sec, r.get("text")))
    store.data["trash"] = store.data["trash"][-MAX_TRASH:]
    commit(store, "delete", "、".join(i for i, _, _ in done_ids))
    lines = [f"🗑️ 已删除 {i}「{short(t, 30)}」（{SECTIONS[s][1]}）" for i, s, t in done_ids]
    lines.append("↩️ 删错了可以说「恢复」：restore <ID> 或 undo")
    return "\n".join(lines), {"deleted": [i for i, _, _ in done_ids]}


def cmd_restore(store, args):
    rid = norm_id(args.id)
    for i in range(len(store.data["trash"]) - 1, -1, -1):
        item = store.data["trash"][i]
        if item.get("record", {}).get("id") == rid:
            sec = item["section"]
            if find_record(store.data, rid):
                raise XError(f"{rid} 已存在，无需恢复")
            store.data["records"][sec].append(item["record"])
            store.data["trash"].pop(i)
            commit(store, "restore", rid)
            return f"♻️ 已恢复 {rid}：{fmt_line(sec, item['record'])}", {"id": rid}
    raise XError(f"回收站里没有 {rid}（回收站保留最近 {MAX_TRASH} 条；也可尝试 undo）")


def cmd_trash(store, args):
    tr = store.data["trash"]
    if not tr:
        return "🗑️ 回收站是空的。", {"trash": []}
    lines = [f"🗑️ 回收站（{len(tr)} 条，最近删除在前）："]
    for item in reversed(tr[-30:]):
        sec, r = item["section"], item["record"]
        lines.append(f"  {r.get('id')} [{SECTIONS[sec][1]}] {short(r.get('text'), 36)} · 删除于 {fmt_date(item.get('deleted_at'))}")
    lines.append("恢复：restore <ID>")
    return "\n".join(lines), {"trash": [i["record"].get("id") for i in tr]}


def cmd_clear(store, args):
    target = args.section
    if target in ("profile", "个人信息", "档案信息"):
        n = len(store.data["profile"])
        if not args.yes:
            raise XError(f"将清空全部个人信息（{n} 项）。请先向用户确认，再加 --yes 执行。")
        store.data["profile"] = OrderedDict()
        commit(store, "clear", "profile")
        return f"🧹 已清空个人信息（{n} 项）。可 undo 撤销。", {"cleared": n}
    sec = norm_section(target)
    if not sec:
        raise XError(f"未知分区：{target}")
    recs = store.data["records"][sec]
    if args.only_done:
        recs_to = [r for r in recs if not is_open(sec, r)]
    else:
        recs_to = list(recs)
    if not recs_to:
        return f"{SECTIONS[sec][1]} 没有可清空的记录。", {"cleared": 0}
    if not args.yes:
        raise XError(f"将把「{SECTIONS[sec][1]}」中的 {len(recs_to)} 条记录移入回收站。请先向用户确认，再加 --yes 执行。")
    ids = {r["id"] for r in recs_to}
    store.data["records"][sec] = [r for r in recs if r["id"] not in ids]
    t = now_iso()
    store.data["trash"].extend({"section": sec, "record": r, "deleted_at": t} for r in recs_to)
    store.data["trash"] = store.data["trash"][-MAX_TRASH:]
    commit(store, "clear", f"{sec} x{len(recs_to)}")
    return f"🧹 已清空「{SECTIONS[sec][1]}」{len(recs_to)} 条（已移入回收站，可 restore/undo）。", {"cleared": len(recs_to)}


def cmd_wipe(store, args):
    if not args.yes:
        raise XError("将清空当前档案的全部内容（个人信息、所有记录、成就、设置）。请先向用户二次确认，再加 --yes 执行。")
    store.data = empty_data()
    store.save("wipe", "清空全部档案")
    return ("🧹 当前档案已全部清空，重新开始。\n"
            "· 本次操作前的数据仍保存在自动备份中（可 undo 撤销）。\n"
            "· 如需彻底删除（含备份、日志、回收站），再执行 purge --yes。"), {"wiped": True}


def cmd_purge(store, args):
    if not args.yes:
        raise XError("purge 会永久删除当前档案的所有备份、变更日志和回收站，且无法撤销。请先向用户确认，再加 --yes 执行。")
    n = 0
    bdir = store.pdir / "backups"
    if bdir.is_dir():
        for p in bdir.glob("*.json"):
            p.unlink()
            n += 1
    log = store.pdir / "changelog.jsonl"
    if log.exists():
        log.unlink()
    store.data["trash"] = []
    if store.exists() or store.data["profile"] or any(store.data["records"].values()):
        store.ensure_dirs()
        store.data["updated_at"] = now_iso()
        write_json_atomic(store.path, store.data)
    return f"🔥 已永久删除 {n} 个备份、变更日志与回收站。当前档案内容保持不变。", {"backups_removed": n}


def cmd_show(store, args):
    target = " ".join(args.target or []).strip()
    d = store.data
    if not target:
        return overview(store), {"profile": {k: pval(d["profile"], k) for k in d["profile"]},
                                 "counts": {s: len(v) for s, v in d["records"].items()}}
    low = target.lower()
    if low in ("profile", "me", "档案", "个人信息", "我", "我的档案", "背景"):
        return profile_view(store), {"profile": {k: pval(d["profile"], k) for k in d["profile"]}}
    if low in ("settings", "config", "设置"):
        return cmd_config(store, argparse.Namespace(key=None, value=None))
    if low in ("done", "completed", "已完成", "完成"):
        recs = [r for r in d["records"]["tasks"] if r.get("status") == "done"]
        recs.sort(key=lambda r: str(r.get("done_at", "")), reverse=True)
        lines = [f"✅ 已完成任务（{len(recs)}）："] + ["  " + fmt_line("tasks", r) for r in recs[: args.limit or 30]]
        return "\n".join(lines if recs else ["还没有已完成的任务。"]), {"records": recs}
    if low in ("trash", "回收站"):
        return cmd_trash(store, args)
    found = find_record(d, target)
    if found:
        sec, _, r = found
        return fmt_detail(sec, r), {"section": sec, "record": r}
    sec = norm_section(target)
    if not sec:
        raise XError(f"不认识「{target}」：可以是分区名（tasks/待办、weak/薄弱点…）、记录 ID（T12）或 profile/settings/done/trash")
    recs = list(d["records"][sec])
    if args.subject:
        recs = [r for r in recs if r.get("subject") == args.subject]
    if args.status:
        st = norm_status(args.status, sec)
        recs = [r for r in recs if r.get("status") == st]
    elif not args.all:
        recs = [r for r in recs if is_open(sec, r)]
    if sec == "tasks":
        recs.sort(key=lambda r: (r.get("status") == "done", str(r.get("due") or "9999"),
                                 {"high": 0, "mid": 1, "low": 2}.get(r.get("priority"), 1), id_num(r["id"])))
    elif sec == "exams":
        recs.sort(key=lambda r: str(r.get("date") or "9999"))
    elif sec in ("quizzes", "sessions", "journal"):
        recs.sort(key=lambda r: id_num(r["id"]), reverse=True)
    elif sec in ("mistakes", "cards"):
        recs.sort(key=lambda r: str((r.get("srs") or {}).get("due") or "9999"))
    limit = args.limit or (10 if sec in ("quizzes", "sessions", "journal") and not args.all else 50)
    total_n = len(d["records"][sec])
    only_open = sec in OPEN_STATUS and not (args.all or args.status)
    head = f"{SECTIONS[sec][2]} {SECTIONS[sec][1]}（显示 {min(limit, len(recs))}/{len(recs)} 条" + ("，仅进行中" if only_open else "") + f"；总计 {total_n}）"
    if not recs:
        return f"{SECTIONS[sec][2]} {SECTIONS[sec][1]}：暂无{'记录' if args.all else '进行中的记录（加 --all 看全部）'}。", {"records": []}
    lines = [head] + ["  " + fmt_line(sec, r) for r in recs[:limit]]
    return "\n".join(lines), {"section": sec, "records": recs[:limit]}


def profile_view(store):
    d = store.data
    lines = ["👤 个人信息（只含用户亲口告知/确认的内容）"]
    if not d["profile"]:
        lines.append("  （未记录）")
    for k, v in d["profile"].items():
        val = v.get("value") if isinstance(v, dict) else v
        src = SOURCE_LABELS.get(v.get("source"), "") if isinstance(v, dict) else ""
        when = fmt_date(v.get("updated_at")) if isinstance(v, dict) else ""
        lines.append(f"  {PROFILE_FIELDS.get(k, k)}：{val}  （{src} {when}）")
    facts = d["records"]["facts"]
    if facts:
        lines.append(f"👤 背景信息（{len(facts)}）")
        lines += ["  " + fmt_line("facts", r) for r in facts]
    return "\n".join(lines)


def overview(store):
    d = store.data
    R = d["records"]
    name = pval(d["profile"], "name")
    lines = [f"📒 学习档案 · {name or '同学'}（档案名：{store.profile}）", "━" * 26]
    if not store.exists():
        lines.append("（档案为空：还没有记录任何信息）")
    prof = [(PROFILE_FIELDS.get(k, k), pval(d["profile"], k)) for k in d["profile"]]
    lines.append("👤 个人信息" + ("" if prof else "：未记录"))
    for label, val in prof:
        lines.append(f"  {label}：{short(val, 50)}")
    empty = []
    for sec in ("facts", "goals", "exams", "tasks", "weak", "plans", "resources", "rewards", "notes"):
        recs = R[sec]
        if not recs:
            if sec in ("goals", "exams", "tasks", "weak", "plans"):
                empty.append(SECTIONS[sec][1])
            continue
        opened = [r for r in recs if is_open(sec, r)]
        if sec == "tasks":
            cnt = f"{len(opened)} 待办 · {sum(1 for r in recs if r.get('status') == 'done')} 已完成"
            urgent = [t for t, _ in today_tasks(d)]
            urgent_ids = {t["id"] for t in urgent}
            opened = urgent + [r for r in opened if r["id"] not in urgent_ids]
        elif sec in OPEN_STATUS:
            cnt = f"{len(opened)} 进行中" + (f" · {len(recs) - len(opened)} 已结束" if len(recs) > len(opened) else "")
        else:
            cnt = f"{len(recs)}"
        lines.append(f"{SECTIONS[sec][2]} {SECTIONS[sec][1]}（{cnt}）")
        show_n = 6 if sec == "tasks" else 4
        for r in opened[:show_n]:
            lines.append("  " + fmt_line(sec, r))
        if len(opened) > show_n:
            lines.append(f"  …还有 {len(opened) - show_n} 项（show {sec}）")
    m_open = [m for m in R["mistakes"] if m.get("status") == "active"]
    m_done = len(R["mistakes"]) - len(m_open)
    due_m = sum(1 for s, _, _ in due_items(d) if s == "mistakes")
    due_c = sum(1 for s, _, _ in due_items(d) if s == "cards")
    if R["mistakes"]:
        lines.append(f"❌ 错题本：{len(m_open)} 道待攻克 · {m_done} 道已斩杀 · 今日到期 {due_m}")
    if R["cards"]:
        lines.append(f"🃏 记忆卡片：{len(R['cards'])} 张 · 今日到期 {due_c}")
    act = activity_map(d)
    cur, longest, _ = streaks(act)
    lv = level_info(total_xp(d))
    tot_min = sum(int(s.get("minutes", 0) or 0) for s in R["sessions"])
    atts = list(iter_attempts(d))
    acc = _mean(a["ratio"] for a in atts)
    lines.append(f"📊 累计：学习 {fmt_min(tot_min)} · 测验 {len(R['quizzes'])} 次/{len(atts)} 题 · 正确率 {pct(acc)} · "
                 f"连续 {cur} 天（最长 {longest}）· Lv.{lv['level']} {lv['title']} {lv['tree']}")
    if empty:
        lines.append("· 尚未记录：" + "、".join(empty))
    lines.append("━" * 26)
    lines.append("管理：show <分区|ID> 查看 · update <ID> 修改 · delete <ID> 删除单条 · undo 撤销 · export 导出")
    return "\n".join(lines)


def cmd_search(store, args):
    kw = " ".join(args.keyword).strip().lower()
    if not kw:
        raise XError("请提供关键词")
    hits = []
    for k, v in store.data["profile"].items():
        if kw in str(pval(store.data["profile"], k)).lower() or kw in k.lower():
            hits.append(f"  个人信息 · {PROFILE_FIELDS.get(k, k)}：{pval(store.data['profile'], k)}")
    for sec, recs in store.data["records"].items():
        for r in recs:
            blob = " ".join(str(r.get(f, "")) for f in ("text", "question", "answer", "back", "note", "content",
                                                        "topic", "subject", "explanation")).lower()
            blob += " " + " ".join(r.get("tags") or []).lower()
            if kw in blob:
                hits.append(f"  [{SECTIONS[sec][1]}] " + fmt_line(sec, r))
    if not hits:
        return f"没有找到包含「{kw}」的记录。", {"hits": 0}
    return f"🔎 找到 {len(hits)} 条：\n" + "\n".join(hits[:60]), {"hits": len(hits)}


def cmd_history(store, args):
    p = store.pdir / "changelog.jsonl"
    if not p.is_file():
        return "还没有变更记录。", {"entries": []}
    rows = []
    for ln in p.read_text("utf-8").splitlines()[-(args.limit or 20):]:
        try:
            rows.append(json.loads(ln))
        except ValueError:
            continue
    lines = ["🧾 最近的档案变更（最新在后）："]
    for e in rows:
        lines.append(f"  {str(e.get('t', ''))[:16].replace('T', ' ')} · {CMD_LABELS.get(e.get('cmd'), e.get('cmd'))} · {short(e.get('msg'), 60)}")
    return "\n".join(lines), {"entries": rows}


def cmd_undo(store, args):
    bdir = store.pdir / "backups"
    backups = sorted(bdir.glob("*.json")) if bdir.is_dir() else []
    if not backups:
        raise XError("没有可撤销的操作（没有更早的备份）。")
    last = backups[-1]
    m = re.match(r"\d+_\d{8}-\d{6}_(.+)\.json$", last.name)
    what = m.group(1) if m else "?"
    shutil.copy2(str(last), str(store.path))
    last.unlink()
    store.log("undo", f"撤销「{CMD_LABELS.get(what, what)}」")
    return f"↩️ 已撤销上一步「{CMD_LABELS.get(what, what)}」，档案已恢复到那之前。", {"undone": what}


def cmd_config(store, args):
    st = store.data["settings"]
    if not args.key:
        lines = ["⚙️ 学伴设置："]
        for k, label in SETTING_LABELS.items():
            lines.append(f"  {k} = {st.get(k, DEFAULT_SETTINGS.get(k))}    # {label}")
        lines.append("修改：config <键> <值>，例如 config persona 严师教练")
        return "\n".join(lines), {"settings": dict(st)}
    key = SETTING_ALIASES.get(args.key, args.key)
    if key not in SETTING_RULES:
        raise XError(f"未知设置：{args.key}（可用：{', '.join(SETTING_RULES)}）")
    if args.value is None or not " ".join(args.value).strip():
        return f"{key} = {st.get(key)}    # {SETTING_LABELS[key]}", {key: st.get(key)}
    raw = " ".join(args.value).strip()
    kind, rule = SETTING_RULES[key]
    if kind == "int":
        val = clamp_int(raw, rule[0], rule[1], key)
    elif kind == "choice":
        val = raw.lower()
        if val not in rule:
            raise XError(f"{key} 只能是：{' / '.join(rule)}")
    elif kind == "bool":
        val = raw.lower() in ("true", "1", "yes", "on", "是", "开")
    else:
        val = raw
    old = st.get(key)
    st[key] = val
    commit(store, "config", f"{key}={val}")
    return f"⚙️ 已设置 {SETTING_LABELS[key]}：{old} → {val}", {key: val}


def cmd_pause(store, args):
    store.data["settings"]["paused"] = True
    store.save("pause", "隐私暂停")
    return "🔒 已进入隐私暂停：之后不会写入任何新的学习记录或个人信息，直到用户说「恢复记录」（resume）。", {"paused": True}


def cmd_resume(store, args):
    store.data["settings"]["paused"] = False
    store.save("resume", "恢复记录")
    return "🔓 已恢复记录。", {"paused": False}


# ═════════════════════════════ 命令：任务 / 目标 / 进度 ═════════════════════════════

def cmd_done(store, args):
    if args.minutes and len(args.ids) > 1:
        raise XError("--minutes 只能配合单个任务使用")
    lines, ids = [], []
    for rid in args.ids:
        sec, _, r = require_record(store.data, rid)
        t = now_iso()
        if sec == "tasks":
            r["status"], r["done_at"] = "done", t
            msg = f"✅ 完成任务 {r['id']}「{short(r['text'], 30)}」"
            if args.minutes:
                mins = parse_minutes(args.minutes)
                srec = new_record(store.data, "sessions", r.get("subject") or "学习",
                                  {"date": today().isoformat(), "minutes": mins, "subject": r.get("subject"),
                                   "task": r["id"], "kind": "manual"}, source="user")
                r["actual_minutes"] = mins
                msg += f" · 用时 {fmt_min(mins)}（{srec['id']}）"
        elif sec == "goals":
            r["status"], r["progress"], r["done_at"] = "done", 100, t
            msg = f"🎉 目标达成 {r['id']}「{short(r['text'], 30)}」！"
        elif sec == "exams":
            r["status"], r["done_at"] = "done", t
            if args.score is not None:
                r["score"] = to_number(args.score, "分数")
            msg = f"📅 已标记考完 {r['id']}「{short(r['text'], 30)}」" + (f" · {r['score']} 分" if r.get("score") is not None else "")
            msg += "\n   → 建议做一次考后复盘（丢分点、原因、下一步计划）"
        elif sec == "plans":
            r["status"], r["done_at"] = "done", t
            msg = f"🗺️ 计划完成 {r['id']}「{short(r['text'], 30)}」"
        elif sec in ("weak", "mistakes"):
            r["status"], r["mastered_at"] = "mastered", t
            msg = f"🗡️ {r['id']} 已标记为「已掌握」"
        elif sec == "resources":
            if r.get("total"):
                r["current"] = r["total"]
            r["status"], r["done_at"] = "done", t
            msg = f"📚 学完了 {r['id']}「{short(r['text'], 30)}」"
        else:
            raise XError(f"{r['id']} 属于「{SECTIONS[sec][1]}」，不支持标记完成")
        if args.note:
            r["note"] = (r.get("note", "") + " " + args.note).strip()
        r["updated_at"] = t
        lines.append(msg)
        ids.append(r["id"])
    lines += commit(store, "done", "、".join(ids))
    return "\n".join(lines), {"ids": ids}


def cmd_reopen(store, args):
    sec, _, r = require_record(store.data, args.id)
    back = {"tasks": "todo", "goals": "active", "exams": "upcoming", "plans": "active", "weak": "active",
            "mistakes": "active", "cards": "active", "resources": "active"}.get(sec)
    if not back:
        raise XError(f"{r['id']} 不支持重新打开")
    r["status"] = back
    for k in ("done_at", "mastered_at"):
        r.pop(k, None)
    if sec == "mistakes":
        r["srs"] = OrderedDict(r.get("srs") or srs_new(today()))
        r["srs"]["streak"], r["srs"]["due"] = 0, today().isoformat()
    r["updated_at"] = now_iso()
    commit(store, "reopen", r["id"])
    return f"🔄 已重新打开 {r['id']}：{fmt_line(sec, r)}", {"id": r["id"]}


def cmd_progress(store, args):
    sec, _, r = require_record(store.data, args.id)
    raw = str(args.value).strip()
    if sec in ("goals", "plans"):
        r["progress"] = clamp_int(raw, 0, 100, "进度")
        if r["progress"] >= 100 and sec == "goals":
            note = "\n   → 进度 100%：问用户是否标记目标达成（done " + r["id"] + "）"
        else:
            note = ""
        msg = f"📈 {r['id']} 进度 {bar(r['progress'] / 100)} {r['progress']}%{note}"
    elif sec == "resources":
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", raw)
        if m:
            r["current"], r["total"] = to_number(m.group(1)), to_number(m.group(2))
        else:
            r["current"] = to_number(raw, "进度")
        msg = "📚 " + fmt_line(sec, r)
    else:
        raise XError(f"{r['id']} 不支持进度（目标/计划用百分比，学习资料用 已学/总量）")
    r["updated_at"] = now_iso()
    lines = [msg] + commit(store, "progress", f"{r['id']}={raw}")
    return "\n".join(lines), {"id": r["id"]}


def cmd_postpone(store, args):
    sec, _, r = require_record(store.data, args.id)
    if sec not in ("tasks", "goals"):
        raise XError("只有任务和目标可以延期")
    old = to_date(r.get("due"))
    if args.to:
        new = parse_date(args.to, prefer_future=True)
    else:
        new = (max(old, today()) if old else today()) + dt.timedelta(days=int(args.days or 1))
    r["due"] = new.isoformat()
    r["postponed"] = int(r.get("postponed", 0) or 0) + 1
    r["updated_at"] = now_iso()
    lines = [f"📆 {r['id']} 截止 {fmt_date(old) if old else '（无）'} → {fmt_date(new)}（{rel_days(new)}）· 已延期 {r['postponed']} 次"]
    if r["postponed"] >= 3:
        lines.append("   💡 已多次延期：可以和用户聊聊卡点，拆成更小的步骤或调整预期")
    lines += commit(store, "postpone", f"{r['id']}→{new}")
    return "\n".join(lines), {"id": r["id"], "due": new.isoformat()}


def cmd_today(store, args):
    d = store.data
    lines = [f"📅 今天 {fmt_date(today(), True)}"]
    for e, n, ph in exam_countdowns(d)[:3]:
        lines.append(f"⏳ {e['text']}：" + (f"还有 {n} 天（{ph}）" if n >= 0 else f"已过 {-n} 天，记得复盘"))
    agenda = today_tasks(d)
    if agenda:
        lines.append(f"📌 今日待办（{len(agenda)}）：")
        for t, tag in agenda[:10]:
            lines.append(f"  {fmt_line('tasks', t)}  ← {tag}")
    else:
        lines.append("📌 今天没有到期或高优先的任务。")
    items = due_items(d)
    if items:
        m = sum(1 for s, _, _ in items if s == "mistakes")
        c = len(items) - m
        lines.append(f"🔁 到期复习：错题 {m} · 卡片 {c}（约 {m * 3 + c} 分钟）→ review")
    act = activity_map(d)
    tm = act.get(today().isoformat(), Counter())["minutes"]
    goal = int(d["settings"].get("daily_goal", 60))
    lines.append(f"⏱️ 今日学习 {fmt_min(tm)} / 目标 {fmt_min(goal)} {bar(tm / goal if goal else 0)}")
    plans = [p for p in d["records"]["plans"] if p.get("status") == "active"
             and (not p.get("start") or to_date(p["start"]) <= today())
             and (not p.get("end") or to_date(p["end"]) >= today())]
    for p in plans[:2]:
        lines.append(f"🗺️ 当前计划：{fmt_line('plans', p)}（show {p['id']} 查看全文）")
    return "\n".join(lines), {"tasks": [t["id"] for t, _ in agenda], "due_reviews": len(items), "minutes_today": tm}


def suggestions(data):
    """基于数据的规则建议（供学伴参考，最终由学伴结合对话判断）。"""
    out = []
    t = now()
    act = activity_map(data)
    if data.get("active_session"):
        out.append("⏱️ 有正在进行的专注计时：继续专注，或说「结束」（stop）")
    items = due_items(data)
    if items:
        m = sum(1 for s, _, _ in items if s == "mistakes")
        out.append(f"🔁 先清复习：{len(items)} 项到期（错题 {m}），约 {m * 3 + len(items) - m} 分钟 → review")
    for task, tag in today_tasks(data)[:2]:
        out.append(f"📌 {task['id']} {short(task['text'], 24)}（{tag}）")
    cds = [x for x in exam_countdowns(data) if x[1] >= 0]
    if cds and cds[0][1] <= 30:
        e, n, ph = cds[0]
        out.append(f"⏳ {e['text']} 还有 {n} 天（{ph}）：{PHASE_TIPS[ph]}")
    rows = topic_table(data)
    weak = [w for w in data["records"]["weak"] if is_open("weak", w)]
    low = sorted([r for r in rows if r["n"] >= 3 and (r["mastery"] or 0) < 0.6], key=lambda r: r["mastery"] or 0)
    if weak:
        w = sorted(weak, key=lambda w: -int(w.get("level", 3) or 3))[0]
        out.append(f"🎯 专项突破薄弱点 {w['id']}「{short(w['text'], 20)}」")
    elif low:
        r = low[0]
        out.append(f"🎯 {r['subject']}/{r['topic']} 掌握度 {pct(r['mastery'])}（{r['n']} 题），适合专项练习")
    stale = sorted([r for r in rows if (today() - to_date(r["last_date"])).days >= 7], key=lambda r: r["last_date"])
    if stale:
        r = stale[0]
        out.append(f"🔀 交错复习：{r['subject']}/{r['topic']} 已 {(today() - to_date(r['last_date'])).days} 天没练")
    tm = act.get(today().isoformat(), Counter())["minutes"]
    goal = int(data["settings"].get("daily_goal", 60))
    if 0 < goal - tm and t.hour < 23:
        out.append(f"⏱️ 距每日目标还差 {fmt_min(goal - tm)}")
    if t.hour >= 23 or t.hour < 5:
        out.append("🌙 已经很晚了：做个 5 分钟复盘就休息吧，睡眠也是学习的一部分")
    if not out:
        out.append("🌱 今天的必做项都清空了：学点新内容、设定一个新目标，或来一组交错练习")
    return out


def cmd_suggest(store, args):
    s = suggestions(store.data)
    return "💡 现在可以做：\n" + "\n".join(f"  {i}. {x}" for i, x in enumerate(s[:6], 1)), {"suggestions": s}


def cmd_countdown(store, args):
    rows = exam_countdowns(store.data)
    if not rows:
        return "📅 还没有记录考试日期（问用户：有什么考试？哪天考？→ add exams \"名称\" --date YYYY-MM-DD）", {"exams": []}
    lines = ["⏳ 考试倒计时："]
    for e, n, ph in rows:
        if n >= 0:
            lines.append(f"  {e['id']} {e['text']} · {e['date']} {WEEKDAYS[to_date(e['date']).weekday()]} · 还有 {n} 天（约 {n // 7} 周）· {ph}")
            lines.append(f"     策略：{PHASE_TIPS[ph]}")
        else:
            lines.append(f"  {e['id']} {e['text']} · {e['date']} · 已过 {-n} 天 → 考完了吗？done {e['id']} --score 分数")
    return "\n".join(lines), {"exams": [{"id": e["id"], "days": n, "phase": ph} for e, n, ph in rows]}


def cmd_brief(store, args):
    d = store.data
    if not store.exists():
        return ("🆕 还没有学习档案（档案将保存在：" + str(store.home) + "）\n"
                "→ 按 references/onboarding.md 轻量建档：只记录用户亲口告知的信息，用户不想说的可以跳过。\n"
                "→ 用户也可以先直接学习，第一次写入时会自动创建档案。"), {"exists": False, "home": str(store.home)}
    p = d["profile"]
    lines = [f"📚 学伴简报 · {fmt_date(today(), True)}" + (f" · {pval(p, 'name')}" if pval(p, "name") else "")]
    ident = " | ".join(x for x in (pval(p, "identity"), pval(p, "grade"), pval(p, "target")) if x)
    if ident:
        lines.append(f"👤 {ident}")
    if d["settings"].get("paused"):
        lines.append("🔒 隐私暂停中：不要写入新记录（用户说「恢复记录」后 resume）")
    cds = exam_countdowns(d)[:3]
    if cds:
        lines.append("⏳ " + " | ".join(f"{e['text']} " + (f"还有 {n} 天（{ph}）" if n >= 0 else f"已过 {-n} 天待复盘") for e, n, ph in cds))
    goals = [g for g in d["records"]["goals"] if g.get("status") == "active"][:2]
    if goals:
        lines.append("🎯 " + " | ".join(f"{g['id']} {short(g['text'], 16)} {g.get('progress', 0)}%" for g in goals))
    agenda = today_tasks(d)
    if agenda:
        lines.append(f"✅ 今日待办（{len(agenda)}）：" + "；".join(f"{t['id']} {short(t['text'], 16)}（{tag}）" for t, tag in agenda[:4]))
    open_tasks = sum(1 for t in d["records"]["tasks"] if t.get("status") in ("todo", "doing"))
    if open_tasks and not agenda:
        lines.append(f"✅ 待学清单共 {open_tasks} 项，今天没有到期的")
    items = due_items(d)
    if items:
        m = sum(1 for s, _, _ in items if s == "mistakes")
        lines.append(f"🔁 到期复习：错题 {m} · 卡片 {len(items) - m}")
    act = activity_map(d)
    cur, longest, done_today = streaks(act)
    lv = level_info(total_xp(d))
    lines.append(f"🔥 连续学习 {cur} 天{'' if done_today else '（今天还没学习记录）'} · 最长 {longest} 天 | "
                 f"Lv.{lv['level']} {lv['title']} {lv['tree']} · {lv['xp']} XP")
    tm = act.get(today().isoformat(), Counter())["minutes"]
    lines.append(f"⏱️ 今日学习 {fmt_min(tm)} / 目标 {fmt_min(int(d['settings'].get('daily_goal', 60)))}")
    weak = sorted([w for w in d["records"]["weak"] if is_open("weak", w)], key=lambda w: -int(w.get("level", 3) or 3))
    if weak:
        lines.append("⚠️ 薄弱点：" + "、".join(f"{w['id']} {short(w['text'], 14)}" for w in weak[:3]))
    last = last_activity_line(d, act)
    if last:
        lines.append(last)
    sess = d.get("active_session")
    if sess and parse_dt(sess.get("start")):
        mins = int((now() - parse_dt(sess["start"])).total_seconds() // 60)
        lines.append(f"⏱️ 正在计时：{sess.get('subject') or '学习'} 已 {mins} 分钟（结束时 stop）")
    sug = suggestions(d)
    if sug:
        lines.append("💡 建议：" + "；".join(sug[:2]))
    issues = doctor_issues(d)
    if issues:
        lines.append(f"🩺 有 {len(issues)} 条档案提醒（doctor 查看）")
    lines.append(f"⚙️ 人设：{d['settings'].get('persona')} · 记录模式：{d['settings'].get('auto_log')}")
    return "\n".join(lines), {
        "exists": True, "name": pval(p, "name"), "streak": cur, "level": lv["level"], "xp": lv["xp"],
        "due_reviews": len(items), "today_tasks": [t["id"] for t, _ in agenda],
        "exams": [{"id": e["id"], "days": n} for e, n, _ in cds], "paused": bool(d["settings"].get("paused")),
        "persona": d["settings"].get("persona"), "auto_log": d["settings"].get("auto_log"),
    }


# ═════════════════════════════ 命令：测验 / 复习 / 卡片 ═════════════════════════════

def normalize_question(raw, subject, topic, settings):
    if isinstance(raw, str):
        raw = {"q": raw}
    raw = {str(k).replace("-", "_"): v for k, v in raw.items()}
    q = OrderedDict()
    q["q"] = clip(raw.get("q") or raw.get("question") or raw.get("text") or "（未记录题干）", 2000)
    q["type"] = str(raw.get("type") or "未注明").strip()
    q["subject"] = str(raw.get("subject") or subject or "未分类").strip()
    q["topic"] = str(raw.get("topic") or topic or "综合").strip()
    q["difficulty"] = clamp_int(raw.get("difficulty", settings.get("difficulty", 3)), 1, 5, "难度")
    max_score = to_number(raw.get("max_score", raw.get("max", 1)), "满分") or 1
    score = raw.get("score")
    correct = raw.get("correct")
    if isinstance(correct, str):
        correct = correct.strip().lower() in ("true", "1", "yes", "对", "正确", "√", "✓", "y")
    result = str(raw.get("result") or "").strip().lower() or None
    result = {"对": "correct", "正确": "correct", "right": "correct", "半对": "partial", "部分": "partial",
              "部分正确": "partial", "错": "wrong", "错误": "wrong", "incorrect": "wrong"}.get(result, result)
    if result not in (None, "correct", "partial", "wrong"):
        raise XError(f"result 只能是 correct/partial/wrong：{result}")
    if score is not None:
        score = max(0, min(to_number(score, "得分"), max_score))
    elif result == "correct" or correct is True:
        score = max_score
    elif result == "partial":
        score = round(max_score * 0.5, 2)
    elif result == "wrong" or correct is False:
        score = 0
    else:
        raise XError(f"题目「{short(q['q'], 20)}」缺少批改结果：请提供 correct / score / result 之一")
    ratio = score / max_score if max_score else 0
    if result is None:
        result = "correct" if ratio >= 0.999 else "partial" if ratio > 0 else "wrong"
    q["score"], q["max_score"], q["ratio"] = score, max_score, round(ratio, 3)
    q["result"], q["correct"] = result, result == "correct"
    ua = raw.get("user_answer") or raw.get("user")
    ans = raw.get("answer") or raw.get("reference")
    if ua:
        q["user_answer"] = clip(ua, 1000)
    if ans:
        q["answer"] = clip(ans, 1000)
    if result != "correct" and raw.get("error_type"):
        q["error_type"] = norm_error(raw["error_type"])
    if raw.get("confidence") not in (None, ""):
        q["confidence"] = clamp_int(raw["confidence"], 1, 5, "置信度")
    if raw.get("hints") not in (None, ""):
        q["hints"] = clamp_int(raw["hints"], 0, 10, "提示次数")
    return q, raw


def should_be_mistake(q, raw):
    if raw.get("mistake") is not None:
        v = raw["mistake"]
        return v if isinstance(v, bool) else str(v).lower() in ("true", "1", "yes", "是")
    if q["result"] == "correct":
        return False
    if q["type"] in SUBJECTIVE_TYPES:
        return q["ratio"] < 0.6
    return True


def record_quiz(data, payload, make_mistakes=True):
    qs_in = payload.get("questions")
    if not isinstance(qs_in, list) or not qs_in:
        raise XError("测验至少需要 1 道题（questions 列表）")
    st = data["settings"]
    subject = str(payload.get("subject") or "").strip() or None
    topic = str(payload.get("topic") or "").strip() or None
    mode = norm_mode(payload.get("mode"))
    qdate = parse_date(payload.get("date"), prefer_future=False) or today()
    algo, need = st.get("srs", "sm2"), int(st.get("master_streak", 3))
    before = {(r["subject"], r["topic"]): r["mastery"] for r in topic_table(data)}
    xp_before = total_xp(data)
    qid = next_id(data, "quizzes")
    pre_existing = {m.get("id") for m in data["records"]["mistakes"]}
    stored, new_m, redo, warnings = [], [], [], []
    for raw_in in qs_in:
        q, raw = normalize_question(raw_in, subject, topic, st)
        mid = norm_id(raw.get("mistake_id") or raw.get("redo"))
        found = find_record(data, mid) if mid else None
        if mid and (not found or found[0] != "mistakes" or found[2].get("id") not in pre_existing):
            warnings.append(f"mistake_id {mid} 不是测验前已有的错题，已按普通题处理")
            found = None
        if found:
            m = found[2]
            grade = {"correct": 2, "partial": 1}.get(q["result"], 0)
            outcome = apply_review("mistakes", m, grade, algo, need, qdate)
            if q["result"] != "correct" and q.get("user_answer"):
                m["user_answer"] = q["user_answer"]
            redo.append((m, q["result"], outcome))
            q["mistake_id"] = m["id"]
        elif make_mistakes and should_be_mistake(q, raw):
            m = new_record(data, "mistakes", short(q["q"], 120), {
                "question": q["q"], "subject": q["subject"] if q["subject"] != "未分类" else None,
                "topic": q["topic"] if q["topic"] != "综合" else None, "type": q["type"],
                "difficulty": q["difficulty"], "user_answer": q.get("user_answer"), "answer": q.get("answer"),
                "error_type": q.get("error_type"),
                "explanation": clip(raw.get("explanation"), 1500) if raw.get("explanation") else None,
                "quiz_id": qid, "srs": srs_new(qdate + dt.timedelta(days=1))}, source="session")
            q["mistake_id"] = m["id"]
            new_m.append(m)
        stored.append(q)
    total = sum(q["score"] for q in stored)
    total_max = sum(q["max_score"] for q in stored)
    n_ok = sum(1 for q in stored if q["correct"])
    title = str(payload.get("title") or "").strip() or "/".join(x for x in (subject, topic) if x) or MODES.get(mode, mode)
    qrec = new_record(data, "quizzes", title, {
        "date": qdate.isoformat(), "subject": subject, "topic": topic, "mode": mode,
        "minutes": parse_minutes(payload.get("minutes")), "count": len(stored), "correct": n_ok,
        "score": round(total, 2), "max_score": round(total_max, 2), "questions": stored},
        source="session", rid=qid)
    after = {(r["subject"], r["topic"]): r["mastery"] for r in topic_table(data)}
    return {"quiz": qrec, "new_mistakes": new_m, "redo": redo, "before": before, "after": after,
            "xp_before": xp_before, "warnings": warnings}


def cmd_quiz_log(store, args):
    payload = load_payload(args.data, args.file)
    if payload is None:
        if not args.q:
            raise XError("请用 --file <测验.json> 或 --data '<json>' 传入整组题；单题可用 --q 题干 并配合 --correct/--wrong/--score")
        q = OrderedDict((k, v) for k, v in [
            ("q", args.q), ("answer", args.answer), ("user_answer", args.user_answer), ("type", args.type),
            ("topic", args.topic), ("difficulty", args.difficulty), ("score", args.score),
            ("max_score", args.max), ("error_type", args.error_type), ("explanation", args.explanation),
            ("confidence", args.confidence), ("hints", args.hints), ("mistake_id", args.mistake_id)] if v is not None)
        if args.correct:
            q["correct"] = True
        elif args.wrong:
            q["correct"] = False
        elif args.partial:
            q["result"] = "partial"
        payload = {"questions": [q]}
    if isinstance(payload, list):
        payload = {"questions": payload}
    if not isinstance(payload, dict):
        raise XError("测验数据需要是 JSON 对象（含 questions 列表）")
    for k in ("subject", "topic", "mode", "title", "minutes", "date"):
        v = getattr(args, k, None)
        if v is not None and payload.get(k) in (None, ""):
            payload[k] = v
    res = record_quiz(store.data, payload, make_mistakes=not args.no_mistakes)
    qz = res["quiz"]
    lines = [f"📝 已记录测验 {qz['id']} · {qz['text']} · {MODES.get(qz['mode'], qz['mode'])} · {fmt_date(qz['date'])}",
             f"   答对 {qz['correct']}/{qz['count']} · 得分 {qz['score']}/{qz['max_score']}（{pct(qz['score'] / qz['max_score'] if qz['max_score'] else 0)}）"
             + (f" · 用时 {fmt_min(qz['minutes'])}" if qz.get("minutes") else "")]
    if res["new_mistakes"]:
        lines.append("   ❌ 新增错题：" + "；".join(f"{m['id']} {short(m['text'], 18)}" for m in res["new_mistakes"]) + "（明天开始复习）")
    for m, result, outcome in res["redo"]:
        if outcome == "mastered":
            lines.append(f"   🗡️ 斩杀 {m['id']}：连续答对，已移入「已掌握」！")
        elif outcome == "revived":
            lines.append(f"   🧟 {m['id']} 复活：已掌握的题又错了，重新加入复习（这很正常，再巩固一轮就好）")
        else:
            icon = {"correct": "✅", "partial": "🟡"}.get(result, "❌")
            lines.append(f"   🔁 错题重做 {m['id']} {icon} · 连对 {m['srs'].get('streak', 0)}/{store.data['settings'].get('master_streak', 3)} · 下次 {fmt_date(m['srs']['due'])}")
    changes = []
    for key, val in res["after"].items():
        old = res["before"].get(key)
        if old is not None and val is not None and abs(val - old) >= 0.01:
            changes.append(f"{key[1]} {pct(old)}→{pct(val)}")
        elif old is None and val is not None and any(q["topic"] == key[1] for q in qz["questions"]):
            changes.append(f"{key[1]} {pct(val)}（新）")
    if changes:
        lines.append("   📈 掌握度：" + "；".join(changes[:6]))
    for w in res["warnings"]:
        lines.append(f"   ⚠️ {w}")
    if store.data["settings"].get("auto_log") == "off":
        lines.append("   ℹ️ 当前记录模式为 off：通常只在用户明确要求时才记录测验")
    extra = commit(store, "quiz-log", f"{qz['id']} {qz['correct']}/{qz['count']}")
    gained = total_xp(store.data) - res["xp_before"]
    lv = level_info(total_xp(store.data))
    lines.append(f"   ⭐ +{gained} XP · Lv.{lv['level']} {lv['title']}（{lv['xp']}/{lv['next']}）")
    lines += ["   " + x for x in extra]
    return "\n".join(lines), {"quiz_id": qz["id"], "correct": qz["correct"], "count": qz["count"],
                              "new_mistakes": [m["id"] for m in res["new_mistakes"]],
                              "redo": [[m["id"], r, ms] for m, r, ms in res["redo"]], "xp_gained": gained}


def cmd_quiz_stats(store, args):
    d = store.data
    since = today() - dt.timedelta(days=args.days - 1) if args.days else None
    atts = [a for a in iter_attempts(d) if (not args.subject or a["subject"] == args.subject)
            and (not args.topic or a["topic"] == args.topic) and (not since or a["date"] >= since.isoformat())]
    if not atts:
        return "还没有符合条件的测验记录。", {"questions": 0}
    scope = (f"近 {args.days} 天" if args.days else "全部") + (f" · {args.subject}" if args.subject else "") + (f"/{args.topic}" if args.topic else "")
    lines = [f"📊 测验统计（{scope}）：{len({a['quiz'] for a in atts})} 次 · {len(atts)} 题 · 平均得分率 {pct(_mean(a['ratio'] for a in atts))}"]
    by_sub = OrderedDict()
    for a in atts:
        by_sub.setdefault(a["subject"], []).append(a["ratio"])
    if len(by_sub) > 1:
        lines.append("📚 按科目：")
        for s, rs in sorted(by_sub.items(), key=lambda x: _mean(x[1])):
            lines.append(f"  {s:<6} {bar(_mean(rs))} {pct(_mean(rs))}（{len(rs)} 题）")
    rows = [r for r in topic_table(d, args.subject, since) if not args.topic or r["topic"] == args.topic]
    rows.sort(key=lambda r: (r["mastery"] if r["mastery"] is not None else 1))
    lines.append("🧩 知识点（掌握度由低到高）：")
    for r in rows[:12]:
        trend = "" if r["trend"] is None else (" ↑" if r["trend"] > 0.05 else " ↓" if r["trend"] < -0.05 else " →")
        flag = "（样本少）" if r["n"] < 3 else ""
        lines.append(f"  {r['subject']}/{r['topic']} {stars(r['mastery'])} {pct(r['mastery'])} · {r['n']} 题{trend}{flag}")
    err = Counter(a["error_type"] for a in atts if a["result"] != "correct" and a["error_type"])
    if err:
        mx = max(err.values())
        lines.append("🩹 错因分布：")
        for e, n in err.most_common(6):
            lines.append(f"  {e:<6} {bar(n / mx, 8)} {n}")
    conf = [a for a in atts if a["confidence"]]
    if len(conf) >= 5:
        buckets = OrderedDict([("没把握(1-2)", [a for a in conf if a["confidence"] <= 2]),
                               ("一般(3)", [a for a in conf if a["confidence"] == 3]),
                               ("有把握(4-5)", [a for a in conf if a["confidence"] >= 4])])
        lines.append("🎯 自信度校准：" + " · ".join(f"{k} 正确率 {pct(_mean(x['ratio'] for x in v))}（{len(v)}）" for k, v in buckets.items() if v))
        blind = Counter(f"{a['subject']}/{a['topic']}" for a in conf if a["confidence"] >= 4 and a["result"] == "wrong")
        if blind:
            lines.append("   ⚠️ 盲区（自以为会却错了）：" + "、".join(f"{k}×{n}" for k, n in blind.most_common(5)))
    weeks = []
    t = today()
    for i in range(7, -1, -1):
        ws, we = t - dt.timedelta(days=t.weekday() + 7 * i), t - dt.timedelta(days=t.weekday() + 7 * i - 6)
        rs = [a["ratio"] for a in atts if ws.isoformat() <= a["date"] <= we.isoformat()]
        weeks.append(_mean(rs) or 0)
    if sum(1 for w in weeks if w) >= 2:
        lines.append(f"📈 近 8 周正确率：{spark(weeks)}（{'、'.join(pct(w) if w else '-' for w in weeks[-4:])}）")
    return "\n".join(lines), {"questions": len(atts), "topics": rows}


def recommend_difficulty(row, default):
    base = int(round(row["recent_diff"] or default))
    if row["recent_acc"] is not None and row["n"] >= 3:
        if row["recent_acc"] >= 0.8:
            base += 1
        elif row["recent_acc"] <= 0.4:
            base -= 1
    return max(1, min(5, base))


def cmd_quiz_plan(store, args):
    d = store.data
    st = d["settings"]
    count = args.count or int(st.get("quiz_count", 5))
    subj = args.subject
    due = [r for s, r, _ in due_items(d, subject=subj) if s == "mistakes"]
    weak = [w for w in d["records"]["weak"] if is_open("weak", w) and (not subj or w.get("subject") in (None, subj))]
    rows = topic_table(d, subj)
    low = sorted([r for r in rows if r["n"] >= 3 and (r["mastery"] or 0) < 0.6], key=lambda r: r["mastery"] or 0)
    stale = sorted([r for r in rows if (today() - to_date(r["last_date"])).days >= 7], key=lambda r: r["last_date"])
    suspected = [r for r in low if not any(weak_matches(w, r) for w in weak)]
    n_redo = min(len(due), max(1, round(count * 0.4))) if due else 0
    n_weak = min(count - n_redo, max(1, round(count * 0.4))) if (weak or low) else 0
    n_mix = count - n_redo - n_weak
    lines = [f"🎯 出题建议（{subj or '全部科目'} · {count} 题）"]
    lines.append(f"  建议配比：错题重做/变式 {n_redo} + 薄弱专项 {n_weak} + 交错/新知 {n_mix}")
    if due:
        lines.append("  ① 到期错题（出原题或同考点变式，别泄露答案）：")
        for m in due[:max(n_redo, 3)]:
            lines.append(f"     {m['id']} [{m.get('subject', '')}/{m.get('topic', '')}] {short(m.get('question'), 40)} · 错因：{m.get('error_type') or '未注明'}")
    if weak:
        lines.append("  ② 用户确认的薄弱点：" + "、".join(f"{w['id']} {short(w['text'], 16)}" for w in weak[:5]))
    if low:
        lines.append("  ③ 低掌握度知识点：" + "、".join(f"{r['subject']}/{r['topic']} {pct(r['mastery'])}（建议 L{recommend_difficulty(r, st.get('difficulty', 3))}）" for r in low[:5]))
    if stale:
        lines.append("  ④ 久未练习（交错复习）：" + "、".join(f"{r['topic']}（{(today() - to_date(r['last_date'])).days} 天）" for r in stale[:5]))
    recent = sorted(rows, key=lambda r: r["last_date"], reverse=True)[:5]
    if recent:
        lines.append("  🎚️ 建议难度：" + "、".join(f"{r['topic']} L{recommend_difficulty(r, st.get('difficulty', 3))}" for r in recent))
    else:
        lines.append(f"  🎚️ 暂无做题数据：从 L{st.get('difficulty', 3)} 起步，按「连对 2 题升一级、连错 2 题降一级」实时调整")
    if suspected:
        lines.append("  🔍 疑似薄弱（数据推断，未经确认不能写入薄弱点）：" + "、".join(f"{r['subject']}/{r['topic']} {pct(r['mastery'])}" for r in suspected[:4]))
    cds = [x for x in exam_countdowns(d) if x[1] >= 0]
    if cds:
        e, n, ph = cds[0]
        mode_tip = {"基础阶段": "专项突破 + 快速检测", "强化阶段": "专项突破 + 交错练习 + 每周一次 Boss 战",
                    "冲刺阶段": "限时模拟考 + 错题重做", "考前调整": "考前热身（中低难度）+ 错题回顾",
                    "考试日": "只做热身，别做新题"}.get(ph, "日常练习")
        lines.append(f"  ⏳ {e['text']} 还有 {n} 天（{ph}）→ 推荐模式：{mode_tip}")
    lines.append("  记录：批改后把整组题写成 JSON，用 quiz log --file 记录（重做错题时在题目里带上 mistake_id）")
    return "\n".join(lines), {
        "count": count, "mix": {"redo": n_redo, "weak": n_weak, "mixed": n_mix},
        "due_mistakes": [m["id"] for m in due], "weak": [w["id"] for w in weak],
        "low_topics": [{"subject": r["subject"], "topic": r["topic"], "mastery": r["mastery"],
                        "difficulty": recommend_difficulty(r, st.get("difficulty", 3))} for r in low],
        "stale_topics": [r["topic"] for r in stale], "suspected_weak": [r["topic"] for r in suspected],
    }


def cmd_review(store, args):
    kind = norm_section(args.type) if args.type else None
    items = due_items(store.data, ahead=args.ahead or 0, subject=args.subject, kind=kind)
    if not items:
        return ("🎉 今天没有到期的复习项。可以：学新内容 / 来一组交错练习 / 提前复习（review --ahead 3）"), {"items": []}
    limit = args.limit or 15
    m = sum(1 for s, _, _ in items if s == "mistakes")
    need = store.data["settings"].get("master_streak", 3)
    lines = [f"🔁 待复习 {len(items)} 项（错题 {m} · 卡片 {len(items) - m}），列出 {min(limit, len(items))} 项（不含答案）："]
    for sec, r, due in items[:limit]:
        tag = due_tag(due)
        if sec == "mistakes":
            lines.append(f"  {r['id']} [{r.get('subject', '')}/{r.get('topic', '')}] {short(r.get('question') or r['text'], 60)} · {tag} · 连对 {(r.get('srs') or {}).get('streak', 0)}/{need}")
        else:
            lines.append(f"  {r['id']} [{r.get('subject') or r.get('deck') or '卡片'}] {short(r['text'], 40)} · {tag}")
    lines.append("流程：逐个提问（错题第二次起优先出同考点变式）→ 用户作答 → show <ID> 对答案 → grade <ID> again|hard|good|easy（可批量：grade M3 good C5 again）")
    return "\n".join(lines), {"items": [{"id": r["id"], "section": s, "due": due.isoformat()} for s, r, due in items[:limit]], "total": len(items)}


def cmd_grade(store, args):
    pairs = args.pairs
    if len(pairs) < 2 or len(pairs) % 2:
        raise XError("用法：grade <ID> <again|hard|good|easy> [<ID> <评分> ...]")
    st = store.data["settings"]
    algo, need = st.get("srs", "sm2"), int(st.get("master_streak", 3))
    lines, ids = [], []
    for rid, rating in zip(pairs[::2], pairs[1::2]):
        g = parse_grade(rating)
        sec, _, r = require_record(store.data, rid)
        if sec not in ("mistakes", "cards"):
            raise XError(f"{r['id']} 不是错题或卡片，不能复习评分")
        outcome = apply_review(sec, r, g, algo, need)
        due = r["srs"]["due"]
        msg = f"{GRADE_ICONS[g]} {r['id']} {GRADE_LABELS[g]} → 下次 {fmt_date(due)}（{rel_days(due)}）"
        if outcome == "mastered":
            msg = f"🗡️ {r['id']} 斩杀成功！连续 {need} 次答对，已移入「已掌握」"
        elif outcome == "revived":
            msg = f"🧟 {r['id']} 复活：已掌握的题又错了，重新加入复习 → 下次 {fmt_date(due)}"
        elif sec == "mistakes":
            msg += f" · 连对 {r['srs'].get('streak', 0)}/{need}"
        lines.append(msg)
        ids.append(r["id"])
    lines += commit(store, "grade", " ".join(pairs))
    left = len(due_items(store.data))
    lines.append(f"（剩余到期：{left} 项）" if left else "🎉 今天的复习全部完成！")
    return "\n".join(lines), {"ids": ids, "remaining": left}


def read_cards_file(path):
    p = Path(path).expanduser()
    if not p.is_file():
        raise XError(f"找不到文件：{p}")
    lines = [ln for ln in p.read_text("utf-8-sig").splitlines() if ln.strip() and not ln.startswith("#")]
    if not lines:
        return []
    delim = "\t" if "\t" in lines[0] else ","
    out = []
    for row in csv.reader(lines, delimiter=delim):
        if len(row) >= 2 and row[0].strip() and row[1].strip():
            out.append((row[0].strip(), row[1].strip(), parse_tags(row[2]) if len(row) > 2 else []))
    return out


def cmd_card_add(store, args):
    back = args.back or (" ".join(args.rest) if args.rest else None)
    if not back:
        raise XError("用法：card add <正面> <背面> [--subject 英语]  或  card add <正面> --back <背面>")
    rec = create_record(store.data, "cards", {"text": args.front, "back": back, "subject": args.subject,
                                               "topic": args.topic, "deck": args.deck, "tags": args.tags})
    lines = [f"🃏 已添加卡片 {fmt_line('cards', rec)}"] + commit(store, "card-add", rec["id"])
    return "\n".join(lines), {"id": rec["id"]}


def cmd_card_import(store, args):
    rows = read_cards_file(args.path)
    if not rows:
        raise XError("文件里没有可导入的卡片（每行：正面<TAB或逗号>背面[<分隔>标签]）")
    existing = {(c.get("text"), c.get("back")) for c in store.data["records"]["cards"]}
    n = skipped = 0
    for front, back, tags in rows:
        if (front, back) in existing:
            skipped += 1
            continue
        create_record(store.data, "cards", {"text": front, "back": back, "subject": args.subject,
                                            "topic": args.topic, "deck": args.deck, "tags": tags or None,
                                            "source": "import"})
        n += 1
    lines = [f"📥 导入卡片 {n} 张" + (f"（跳过重复 {skipped} 张）" if skipped else "")] + commit(store, "card-import", f"{n} 张")
    return "\n".join(lines), {"imported": n, "skipped": skipped}


def html_field(s):
    s = str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return s.replace("\t", "    ").replace("\r\n", "\n").replace("\n", "<br>")


def cmd_card_export(store, args):
    d = store.data
    rows = []
    for c in d["records"]["cards"]:
        if c.get("status", "active") != "active" or (args.subject and c.get("subject") != args.subject):
            continue
        tags = ["xueban"] + [x for x in (c.get("subject"), c.get("topic"), c.get("deck")) if x] + list(c.get("tags") or [])
        rows.append((c["text"], c.get("back", ""), tags))
    if args.include_mistakes:
        for m in d["records"]["mistakes"]:
            if m.get("status") != "active" or (args.subject and m.get("subject") != args.subject):
                continue
            back = (m.get("answer") or "（暂无参考答案）") + (f"\n\n解析：{m['explanation']}" if m.get("explanation") else "")
            tags = ["xueban", "错题"] + [x for x in (m.get("subject"), m.get("topic"), m.get("error_type")) if x]
            rows.append((m.get("question") or m["text"], back, tags))
    if not rows:
        raise XError("没有可导出的卡片" + ("或错题" if args.include_mistakes else "（可加 --include-mistakes 一并导出错题）"))
    out = ["#separator:tab", "#html:true", "#tags column:3"]
    for f, b, tags in rows:
        out.append("\t".join([html_field(f), html_field(b), " ".join(re.sub(r"\s+", "_", str(t)) for t in tags)]))
    path = Path(args.out).expanduser() if args.out else store.home / "exports" / f"xueban-anki-{today():%Y%m%d}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return (f"📤 已导出 {len(rows)} 张到 {path}\n   Anki：文件 → 导入 → 选择此文件（制表符分隔、允许 HTML、第 3 列为标签）"), {"path": str(path), "count": len(rows)}


# ═════════════════════════════ 命令：计时 / 签到 / 奖励 ═════════════════════════════

def finish_session(store, note=None, focus=None):
    d = store.data
    act = d.get("active_session")
    start = parse_dt(act.get("start"))
    end = now()
    mins = max(0, int(round((end - start).total_seconds() / 60))) if start else 0
    warn = None
    if mins > 720:
        warn = f"⚠️ 计时长达 {fmt_min(mins)}，可能忘了结束；已按 12 小时封顶，请和用户确认实际时长后用 update 修正 minutes"
        mins = 720
    rec = new_record(d, "sessions", act.get("subject") or "学习", {
        "start": act.get("start"), "end": end.replace(microsecond=0).isoformat(), "minutes": mins,
        "planned": act.get("planned"), "subject": act.get("subject"), "task": act.get("task"),
        "note": note or act.get("note"), "focus": clamp_int(focus, 1, 5, "专注度") if focus else None,
        "kind": act.get("kind") or "focus"}, source="session")
    d["active_session"] = None
    return rec, warn


def cmd_start(store, args):
    d = store.data
    lines = []
    if d.get("active_session"):
        if not args.force:
            s = d["active_session"]
            raise XError(f"已有进行中的计时（{s.get('subject') or '学习'}，开始于 {str(s.get('start'))[11:16]}）。先 stop，或加 --force 结束旧的再开始。")
        rec, warn = finish_session(store, note="（开始新计时时自动结束）")
        lines.append(f"⏹️ 已结束上一段：{fmt_line('sessions', rec)}")
        if warn:
            lines.append(warn)
    task, subject = norm_id(args.task), args.subject
    if task:
        found = require_record(d, task)
        subject = subject or found[2].get("subject")
        if found[0] == "tasks" and found[2].get("status") == "todo":
            found[2]["status"] = "doing"
    planned = parse_minutes(args.minutes) if args.minutes else (int(d["settings"].get("pomodoro", 25)) if args.pomodoro else None)
    d["active_session"] = OrderedDict([("start", now_iso()), ("subject", subject), ("task", task),
                                       ("planned", planned), ("note", args.note),
                                       ("kind", "pomodoro" if args.pomodoro else "focus")])
    lines.append(f"⏱️ 开始{'番茄钟' if args.pomodoro else '专注'}{('：' + subject) if subject else ''}（{now():%H:%M}）"
                 + (f" · 计划 {planned} 分钟，预计 {(now() + dt.timedelta(minutes=planned)):%H:%M} 结束" if planned else "")
                 + "。结束时说「结束」→ stop")
    lines += commit(store, "start", subject or "学习")
    return "\n".join(lines), {"start": d["active_session"]["start"], "planned": planned}


def cmd_stop(store, args):
    if not store.data.get("active_session"):
        raise XError("当前没有进行中的计时。若是事后补记，用 log-time <分钟> --subject 科目")
    rec, warn = finish_session(store, note=args.note, focus=args.focus)
    lines = [f"⏹️ 本次专注 {fmt_min(rec['minutes'])}" + (f"（计划 {rec['planned']} 分钟）" if rec.get("planned") else "") + f" · {rec['id']}"]
    if warn:
        lines.append(warn)
    if rec.get("kind") == "pomodoro" and rec["minutes"] >= 20:
        lines.append(f"☕ 番茄完成！休息 {store.data['settings'].get('break', 5)} 分钟：站起来走走、喝口水、看看远处")
    lines += commit(store, "stop", f"{rec['id']} {rec['minutes']}m")
    tm = activity_map(store.data).get(today().isoformat(), Counter())["minutes"]
    goal = int(store.data["settings"].get("daily_goal", 60))
    lines.append(f"📊 今日累计 {fmt_min(tm)} / 目标 {fmt_min(goal)} {bar(tm / goal if goal else 0)}" + (" 🎯 已达成！" if tm >= goal else ""))
    return "\n".join(lines), {"id": rec["id"], "minutes": rec["minutes"], "today_minutes": tm}


def cmd_timer(store, args):
    s = store.data.get("active_session")
    if not s:
        return "当前没有进行中的计时。", {"running": False}
    start = parse_dt(s["start"])
    mins = int((now() - start).total_seconds() // 60) if start else 0
    msg = f"⏱️ {s.get('subject') or '学习'} 已专注 {fmt_min(mins)}（{start:%H:%M} 开始）"
    if s.get("planned"):
        left = s["planned"] - mins
        msg += f" · 还剩 {left} 分钟" if left > 0 else f" · 已超出计划 {-left} 分钟，可以休息啦"
    return msg, {"running": True, "minutes": mins, "planned": s.get("planned")}


def cmd_log_time(store, args):
    mins = parse_minutes(args.minutes)
    if not mins or mins <= 0:
        raise XError("时长需大于 0")
    d = parse_date(args.date, prefer_future=False) if args.date else today()
    rec = new_record(store.data, "sessions", args.subject or "学习", {
        "date": d.isoformat(), "minutes": mins, "subject": args.subject, "task": norm_id(args.task),
        "note": args.note, "focus": clamp_int(args.focus, 1, 5, "专注度") if args.focus else None,
        "kind": "manual"}, source="user")
    lines = [f"⏱️ 已记录学习 {fmt_min(mins)}" + (f" · {args.subject}" if args.subject else "") + f" · {fmt_date(d)}（{rec['id']}）"]
    lines += commit(store, "log-time", f"{rec['id']} {mins}m")
    return "\n".join(lines), {"id": rec["id"]}


def cmd_checkin(store, args):
    d = store.data
    day = today().isoformat()
    j = next((x for x in d["records"]["journal"] if x.get("date") == day and x.get("kind") == "checkin"), None)
    fields = normalize_fields("journal", {"mood": args.mood, "energy": args.energy})
    text = " ".join(args.text or []).strip()
    if text:
        guard_sensitive(args.force, text)
    if j:
        j.update(fields)
        if text:
            j["text"] = text
        j["updated_at"] = now_iso()
        verb = "更新了今天的签到"
    else:
        j = new_record(d, "journal", text or "今日签到", dict(fields, date=day, kind="checkin"), source="user")
        verb = "签到成功"
    lines = [f"☀️ {verb}（{j['id']}）" + (f" · 心情 {j['mood']}/5" if j.get("mood") else "") + (f" · 精力 {j['energy']}/5" if j.get("energy") else "")]
    lines += commit(store, "checkin", j["id"])
    cur, longest, _ = streaks(activity_map(d))
    lines.append(f"🔥 连续学习 {cur} 天（最长 {longest} 天）")
    return "\n".join(lines), {"id": j["id"], "streak": cur}


def cmd_redeem(store, args):
    sec, _, r = require_record(store.data, args.id)
    if sec != "rewards":
        raise XError(f"{r['id']} 不是奖励（奖励 ID 形如 R1，先 add rewards \"看一集剧\" --cost 100）")
    have, cost = coins(store.data), int(r.get("cost", 0) or 0)
    if have < cost:
        raise XError(f"金币不足：兑换「{r['text']}」需要 {cost}，现有 {have}，还差 {cost - have}。继续加油！")
    r.setdefault("redeemed", []).append(now_iso())
    r["updated_at"] = now_iso()
    lines = [f"🎁 兑换成功：{r['text']}（-{cost} 金币，剩余 {have - cost}）好好享受，这是你挣来的！"]
    lines += commit(store, "redeem", r["id"])
    return "\n".join(lines), {"coins": have - cost}


# ═════════════════════════════ 命令：报告 / 统计 / 游戏化 ═════════════════════════════

def cmd_stats(store, args):
    days = args.days or 7
    end = today()
    start = end - dt.timedelta(days=days - 1)
    cur = period_summary(store.data, start, end)
    prev = period_summary(store.data, start - dt.timedelta(days=days), start - dt.timedelta(days=1))
    lines = [f"📊 近 {days} 天学习仪表盘（{fmt_date(start)} ~ {fmt_date(end)}）"]
    dm = cur["minutes"] - prev["minutes"]
    lines.append(f"  学习时长  {fmt_min(cur['minutes']):<8} {spark(cur['minutes_by_day'][-14:])}  日均 {fmt_min(cur['minutes'] / days)}"
                 + (f"  较上期 {'↑' if dm > 0 else '↓'}{fmt_min(abs(dm))}" if dm else ""))
    lines.append(f"  学习天数  {cur['active_days']}/{days}")
    if cur["by_subject"]:
        tot = sum(cur["by_subject"].values()) or 1
        for s, m in cur["by_subject"].most_common(6):
            lines.append(f"    {s:<6} {bar(m / tot, 12)} {fmt_min(m)}（{round(m * 100 / tot)}%）")
    acc_delta = (cur["accuracy"] - prev["accuracy"]) if cur["accuracy"] is not None and prev["accuracy"] is not None else None
    lines.append(f"  测验      {cur['quizzes']} 次 · {cur['questions']} 题 · 正确率 {pct(cur['accuracy'])} {arrow(acc_delta)}")
    lines.append(f"  任务      完成 {cur['tasks_done']} / 新增 {cur['tasks_new']}")
    lines.append(f"  错题      新增 {cur['mistakes_new']} · 斩杀 {cur['mistakes_mastered']} · 复习 {cur['reviews']} 次")
    c, longest, _ = streaks(activity_map(store.data))
    lv = level_info(total_xp(store.data))
    lines.append(f"  连续打卡  {c} 天（最长 {longest}）· 本期 +{cur['xp']} XP · Lv.{lv['level']} {lv['title']}")
    return "\n".join(lines), {"minutes": cur["minutes"], "active_days": cur["active_days"],
                              "questions": cur["questions"], "accuracy": cur["accuracy"],
                              "tasks_done": cur["tasks_done"], "xp": cur["xp"]}


def build_report(store, days):
    d = store.data
    end = today()
    start = end - dt.timedelta(days=days - 1)
    cur = period_summary(d, start, end)
    prev = period_summary(d, start - dt.timedelta(days=days), start - dt.timedelta(days=1))
    name = pval(d["profile"], "name") or "同学"

    def delta(a, b, fmt=str):
        if a is None or b is None:
            return "-"
        diff = a - b
        if abs(diff) < 1e-9:
            return "持平"
        return ("↑ " if diff > 0 else "↓ ") + fmt(abs(diff))

    md = [f"# 📊 学伴学习报告 · {name}", "",
          f"> 统计区间：{start} ~ {end}（{days} 天） · 生成于 {now():%Y-%m-%d %H:%M}", "",
          "## 总览", "", "| 指标 | 本期 | 上期 | 变化 |", "|---|---|---|---|",
          f"| 学习时长 | {fmt_min(cur['minutes'])} | {fmt_min(prev['minutes'])} | {delta(cur['minutes'], prev['minutes'], fmt_min)} |",
          f"| 学习天数 | {cur['active_days']}/{days} | {prev['active_days']}/{days} | {delta(cur['active_days'], prev['active_days'])} |",
          f"| 答题数 | {cur['questions']} | {prev['questions']} | {delta(cur['questions'], prev['questions'])} |",
          f"| 正确率 | {pct(cur['accuracy'])} | {pct(prev['accuracy'])} | {delta(cur['accuracy'], prev['accuracy'], pct)} |",
          f"| 完成任务 | {cur['tasks_done']} | {prev['tasks_done']} | {delta(cur['tasks_done'], prev['tasks_done'])} |",
          f"| 新增 / 斩杀错题 | {cur['mistakes_new']} / {cur['mistakes_mastered']} | {prev['mistakes_new']} / {prev['mistakes_mastered']} | - |",
          f"| 复习次数 | {cur['reviews']} | {prev['reviews']} | {delta(cur['reviews'], prev['reviews'])} |",
          f"| 获得 XP | {cur['xp']} | {prev['xp']} | {delta(cur['xp'], prev['xp'])} |", ""]
    md += ["## 每日学习时长", "", "```"]
    mx = max(cur["minutes_by_day"] or [0]) or 1
    for day, m in zip(cur["days"], cur["minutes_by_day"]):
        md.append(f"{WEEKDAYS[day.weekday()]} {day:%m-%d} {bar(m / mx, 16)} {fmt_min(m)}")
    md += ["```", ""]
    if cur["by_subject"]:
        tot = sum(cur["by_subject"].values()) or 1
        md += ["## 科目分布", "", "| 科目 | 时长 | 占比 |", "|---|---|---|"]
        md += [f"| {s} | {fmt_min(m)} | {round(m * 100 / tot)}% |" for s, m in cur["by_subject"].most_common()]
        md.append("")
    rows = sorted(topic_table(d, since=start), key=lambda r: r["mastery"] if r["mastery"] is not None else 1)
    if rows:
        md += ["## 本期练习的知识点", "", "| 知识点 | 题数 | 正确率 | 掌握度 |", "|---|---|---|---|"]
        md += [f"| {r['subject']}/{r['topic']} | {r['n']} | {pct(r['accuracy'])} | {stars(r['mastery'])} |" for r in rows[:15]]
        md.append("")
    if cur["errors"]:
        md += ["## 错因分析", ""] + [f"- {e}：{n} 次" for e, n in cur["errors"].most_common()] + [""]
    cds = exam_countdowns(d)
    goals = [g for g in d["records"]["goals"] if g.get("status") == "active"]
    if cds or goals:
        md += ["## 目标与考试", ""]
        md += [f"- ⏳ {e['text']}：" + (f"还有 {n} 天（{ph}）" if n >= 0 else f"已过 {-n} 天，待复盘") for e, n, ph in cds]
        md += [f"- 🎯 {g['text']}：进度 {g.get('progress', 0)}%" for g in goals]
        md.append("")
    overdue = [t for t, tag in today_tasks(d) if "逾期" in tag]
    soon = [t for t in d["records"]["tasks"] if t.get("status") in ("todo", "doing") and to_date(t.get("due"))
            and 0 <= (to_date(t["due"]) - end).days <= 7]
    if overdue or soon:
        md += ["## 待办提醒", ""]
        md += [f"- ⚠️ 逾期：{t['id']} {t['text']}（截止 {t['due']}）" for t in overdue]
        md += [f"- 📌 7 天内到期：{t['id']} {t['text']}（{t['due']}）" for t in soon if t not in overdue]
        md.append("")
    ach = [(k, v) for k, v in d["achievements"].items() if to_date(v) and start <= to_date(v) <= end]
    if ach:
        names = {k: (n, desc) for k, n, desc, _ in ACHIEVEMENTS}
        md += ["## 🏆 本期成就", ""] + [f"- {names.get(k, (k, ''))[0]}：{names.get(k, ('', ''))[1]}" for k, _ in ach] + [""]
    tips = []
    for r in rows:
        if r["n"] >= 5 and (r["mastery"] or 0) < 0.5:
            tips.append(f"{r['subject']}/{r['topic']} 掌握度 {pct(r['mastery'])}（{r['n']} 题），建议安排专项突破")
    for r in topic_table(d):
        gap = (end - to_date(r["last_date"])).days
        if gap >= 10:
            tips.append(f"{r['subject']}/{r['topic']} 已 {gap} 天未练，建议交错复习")
    slow = [t for t in d["records"]["tasks"] if int(t.get("postponed", 0) or 0) >= 2 and t.get("status") in ("todo", "doing")]
    if slow:
        tips.append(f"有 {len(slow)} 项任务延期 ≥2 次（{'、'.join(t['id'] for t in slow[:5])}），建议拆小或调整计划")
    goal = int(d["settings"].get("daily_goal", 60))
    under = sum(1 for m in cur["minutes_by_day"] if m < goal)
    if under:
        tips.append(f"{under}/{days} 天低于每日目标 {fmt_min(goal)}：目标是否合理？需要调整吗？")
    if cur["active_days"] < prev["active_days"]:
        tips.append("学习天数比上期少：留意节奏，哪怕每天 15 分钟也能保住手感")
    md += ["## 💡 数据提示（规则生成，供学伴解读）", ""] + [f"- {t}" for t in tips[:8] or ["本期数据平稳，继续保持！"]] + [""]
    return "\n".join(md), cur


def cmd_report(store, args):
    days = 30 if args.month else 7 if args.week else (args.days or 7)
    md, cur = build_report(store, days)
    if args.out:
        path = Path(args.out).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(md, encoding="utf-8")
        return f"📄 报告已生成：{path}\n（{days} 天 · 学习 {fmt_min(cur['minutes'])} · 正确率 {pct(cur['accuracy'])}）", {"path": str(path)}
    return md, {"days": days}


def cmd_heatmap(store, args):
    weeks = max(1, min(args.weeks or 12, 53))
    act = activity_map(store.data)
    t = today()
    this_monday = t - dt.timedelta(days=t.weekday())
    start = this_monday - dt.timedelta(weeks=weeks - 1)

    def cell(day):
        if day > t:
            return " "
        c = act.get(day.isoformat(), Counter())
        m = c["minutes"]
        if m >= 120:
            return "█"
        if m >= 60:
            return "▓"
        if m >= 30:
            return "▒"
        if m > 0 or sum(c.values()) > 0:
            return "░"
        return "·"

    header = [" "] * weeks
    last_month = None
    for w in range(weeks):
        day = start + dt.timedelta(weeks=w)
        if day.month != last_month:
            label = str(day.month)
            if all(header[w + i] == " " for i in range(len(label)) if w + i < weeks):
                for i, ch in enumerate(label):
                    if w + i < weeks:
                        header[w + i] = ch
            last_month = day.month
    lines = [f"🗓️ 近 {weeks} 周学习热力图（列=周，顶部数字=月份）", "      " + "".join(header)]
    for wd in range(7):
        lines.append(f"{WEEKDAYS[wd]}  " + "".join(cell(start + dt.timedelta(weeks=w, days=wd)) for w in range(weeks)))
    days_all = [start + dt.timedelta(days=i) for i in range((t - start).days + 1)]
    active = sum(1 for d in days_all if sum(act.get(d.isoformat(), Counter()).values()) > 0)
    total = sum(act.get(d.isoformat(), Counter())["minutes"] for d in days_all)
    lines.append("图例：· 无  ░ <30m  ▒ 30m+  ▓ 1h+  █ 2h+")
    lines.append(f"合计：{active}/{len(days_all)} 天有学习 · 专注 {fmt_min(total)}")
    return "\n".join(lines), {"active_days": active, "minutes": total}


def cmd_mastery(store, args):
    d = store.data
    rows = topic_table(d, args.subject)
    if not rows:
        return "还没有测验数据，掌握度地图会在做题后自动生成。", {"topics": []}
    weak = [w for w in d["records"]["weak"] if is_open("weak", w)]
    by_sub = OrderedDict()
    for r in sorted(rows, key=lambda r: (r["subject"], r["mastery"] if r["mastery"] is not None else 1)):
        by_sub.setdefault(r["subject"], []).append(r)
    lines = ["🗺️ 掌握度地图（基于近期作答，越新、越难的题权重越高）"]
    for s, rs in by_sub.items():
        lines.append(f"【{s}】")
        for r in rs:
            mark = ""
            ws = [w["id"] for w in weak if weak_matches(w, r)]
            if ws:
                mark = f" 📌 已记为薄弱 {','.join(ws)}"
            elif r["n"] >= 3 and (r["mastery"] or 0) < 0.6:
                mark = " 🔍 疑似薄弱（需用户确认）"
            trend = "" if r["trend"] is None else (" ↑" if r["trend"] > 0.05 else " ↓" if r["trend"] < -0.05 else "")
            gap = (today() - to_date(r["last_date"])).days
            lines.append(f"  {r['topic']:<10} {stars(r['mastery'])} {pct(r['mastery']):>4} · {r['n']} 题{trend} · {'今天' if gap == 0 else str(gap) + '天前'}练过"
                         + ("（样本少）" if r["n"] < 3 else "") + mark)
    return "\n".join(lines), {"topics": rows}


def cmd_streak(store, args):
    act = activity_map(store.data)
    cur, longest, done_today = streaks(act)
    last7 = [today() - dt.timedelta(days=i) for i in range(6, -1, -1)]
    row = "".join("🟩" if sum(act.get(d.isoformat(), Counter()).values()) > 0 else "⬜" for d in last7)
    msg = f"🔥 连续学习 {cur} 天 · 最长 {longest} 天\n近 7 天：{row}（{'今天已打卡' if done_today else '今天还没学习记录'}）"
    nxt = next((n for n in (3, 7, 21, 30, 50, 100, 200, 365) if n > cur), None)
    if nxt:
        msg += f"\n下一个里程碑：{nxt} 天（还差 {nxt - cur} 天）"
    return msg, {"current": cur, "longest": longest, "today": done_today}


def cmd_xp(store, args):
    d = store.data
    ev = xp_events(d)
    xp = sum(x for _, x, _ in ev)
    lv = level_info(xp)
    by = Counter()
    for _, x, k in ev:
        by[k] += x
    span = lv["next"] - lv["floor"]
    lines = [f"{lv['tree']} Lv.{lv['level']} {lv['title']} · 学习之树：{lv['stage']}",
             f"   {bar((xp - lv['floor']) / span if span else 1, 16)} {xp}/{lv['next']} XP（升级还差 {lv['next'] - xp}）",
             f"   💰 金币 {coins(d)}（=XP-已兑换，可兑换自己设定的奖励：add rewards \"看一集剧\" --cost 100）"]
    if by:
        lines.append("   XP 来源：" + " · ".join(f"{k} {v}" for k, v in by.most_common()))
    unlocked = d["achievements"]
    lines.append(f"🏆 成就 {len(unlocked)}/{len(ACHIEVEMENTS)}（achievements 查看全部）")
    rewards = [r for r in d["records"]["rewards"]]
    if rewards:
        lines.append("🎁 奖励：" + "；".join(f"{r['id']} {r['text']}（{r.get('cost', 0)}）" for r in rewards[:5]))
    return "\n".join(lines), {"xp": xp, "level": lv["level"], "coins": coins(d)}


def cmd_achievements(store, args):
    d = store.data
    unlocked = d["achievements"]
    ctx = _ctx(d)
    lines = [f"🏆 成就墙 {len(unlocked)}/{len(ACHIEVEMENTS)}"]
    for key, name, desc, fn in ACHIEVEMENTS:
        if key in unlocked:
            lines.append(f"  ✅ {name} —— {desc}（{unlocked[key]}）")
    locked = [(n, desc) for k, n, desc, _ in ACHIEVEMENTS if k not in unlocked]
    if locked:
        lines.append("  未解锁：" + "、".join(f"{n}（{desc}）" for n, desc in (locked if args.all else locked[:8]))
                     + ("" if args.all or len(locked) <= 8 else f" …共 {len(locked)} 个（--all 查看）"))
    lines.append(f"  进度：答题 {ctx['questions']} · 斩杀错题 {ctx['mastered']} · 最长连续 {ctx['longest']} 天 · 专注 {fmt_min(ctx['minutes'])}")
    return "\n".join(lines), {"unlocked": list(unlocked)}


# ═════════════════════════════ 命令：导出 / 导入 / 日历 / 胶囊 ═════════════════════════════

def export_markdown(store):
    d = store.data
    md = [f"# 📒 学伴学习档案 · {pval(d['profile'], 'name') or '同学'}", "",
          f"> 档案名：{store.profile} · 导出于 {now():%Y-%m-%d %H:%M} · 仅含用户告知/确认的信息与真实学习记录", "",
          "## 👤 个人信息", ""]
    md += [f"- **{PROFILE_FIELDS.get(k, k)}**：{pval(d['profile'], k)}" for k in d["profile"]] or ["- （未记录）"]
    md.append("")
    for sec, (prefix, label, icon) in SECTIONS.items():
        recs = d["records"][sec]
        if not recs:
            continue
        md += [f"## {icon} {label}（{len(recs)}）", ""]
        if sec in ("quizzes", "sessions"):
            recs = sorted(recs, key=lambda r: id_num(r["id"]), reverse=True)[:50]
        for r in recs:
            md.append(f"- {fmt_line(sec, r)}")
            if sec == "plans" and r.get("content"):
                md += ["", "  " + r["content"].replace("\n", "\n  "), ""]
            if sec == "mistakes":
                if r.get("answer"):
                    md.append(f"  - 参考答案：{short(r['answer'], 200)}")
                if r.get("explanation"):
                    md.append(f"  - 解析：{short(r['explanation'], 300)}")
        md.append("")
    cur, longest, _ = streaks(activity_map(d))
    lv = level_info(total_xp(d))
    md += ["## 📊 统计", "", f"- 连续学习 {cur} 天（最长 {longest} 天）", f"- Lv.{lv['level']} {lv['title']} · {lv['xp']} XP",
           f"- 成就 {len(d['achievements'])}/{len(ACHIEVEMENTS)}", ""]
    return "\n".join(md)


def cmd_export(store, args):
    fmt = (args.format or "json").lower()
    stamp = now().strftime("%Y%m%d-%H%M%S")
    if fmt in ("md", "markdown"):
        text = export_markdown(store)
        path = Path(args.out).expanduser() if args.out else store.home / "exports" / f"xueban-{store.profile}-{stamp}.md"
    elif fmt == "json":
        text = json.dumps({"xueban_export": 1, "version": VERSION, "exported_at": now_iso(), "profile": store.profile,
                           "data": store.data}, ensure_ascii=False, indent=1)
        path = Path(args.out).expanduser() if args.out else store.home / "exports" / f"xueban-{store.profile}-{stamp}.json"
    else:
        raise XError("格式只能是 json 或 md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    return f"📦 已导出档案：{path}\n   ⚠️ 文件含个人信息，请妥善保管，不要公开分享。", {"path": str(path)}


def merge_into(dst, src):
    added, skipped = Counter(), 0
    for k, v in src["profile"].items():
        if k not in dst["profile"]:
            dst["profile"][k] = v
            added["profile"] += 1
    fix_counters(dst)
    for sec, (prefix, _, _) in SECTIONS.items():
        ids = {r.get("id") for r in dst["records"][sec]}
        sig = {(r.get("text"), r.get("question"), r.get("date"), r.get("start"), r.get("back")) for r in dst["records"][sec]}
        for r in src["records"][sec]:
            s = (r.get("text"), r.get("question"), r.get("date"), r.get("start"), r.get("back"))
            if s in sig:
                skipped += 1
                continue
            r = OrderedDict(r)
            if r.get("id") in ids or not re.fullmatch(prefix + r"\d+", str(r.get("id", ""))):
                r["id"] = next_id(dst, sec)
            else:
                dst["counters"][prefix] = max(int(dst["counters"].get(prefix, 0) or 0), id_num(r["id"]))
            dst["records"][sec].append(r)
            ids.add(r["id"])
            sig.add(s)
            added[sec] += 1
    for k, v in src["achievements"].items():
        dst["achievements"].setdefault(k, v)
    return added, skipped


def build_capsule(data):
    def compact(r):
        out = OrderedDict()
        for k, v in r.items():
            if k == "srs":
                v = OrderedDict((kk, vv) for kk, vv in v.items() if kk != "history")
            elif isinstance(v, str) and len(v) > 800:
                v = v[:800] + "…"
            out[k] = v
        return out

    keep = OrderedDict()
    for sec in ("facts", "goals", "exams", "tasks", "weak", "plans", "mistakes", "cards", "resources", "rewards", "notes"):
        recs = data["records"][sec]
        if sec in OPEN_STATUS:
            recs = [r for r in recs if is_open(sec, r)]
        keep[sec] = [compact(r) for r in recs]
    obj = {"v": 1, "t": now_iso(), "profile": data["profile"],
           "settings": {k: data["settings"].get(k) for k in ("persona", "quiz_count", "difficulty", "srs", "daily_goal", "auto_log")},
           "records": keep, "achievements": data["achievements"], "counters": data["counters"]}
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "XB1:" + base64.b64encode(zlib.compress(raw, 9)).decode("ascii")


def parse_capsule(text):
    m = re.search(r"XB1:([A-Za-z0-9+/=\s]+)", text)
    if not m:
        raise XError("没有找到记忆胶囊（应以 XB1: 开头）")
    try:
        raw = zlib.decompress(base64.b64decode(re.sub(r"\s+", "", m.group(1))))
        return json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise XError(f"记忆胶囊已损坏或不完整：{e}")


def cmd_capsule(store, args):
    if args.restore:
        src = args.restore
        text = src
        if len(src) < 1024 and not src.lstrip().startswith("XB1:"):
            try:
                p = Path(src).expanduser()
                if p.is_file():
                    text = p.read_text("utf-8-sig")
            except OSError:
                pass
        obj = parse_capsule(text)
        src_data = migrate(obj)
        if args.mode == "replace":
            if not args.yes:
                raise XError("replace 会用胶囊内容覆盖当前档案。请先向用户确认，再加 --yes。")
            store.data = src_data
            commit(store, "import", "capsule replace")
            return "💊 已用记忆胶囊覆盖当前档案。", {"mode": "replace"}
        added, skipped = merge_into(store.data, src_data)
        commit(store, "import", "capsule merge")
        return f"💊 已合并记忆胶囊：新增 {sum(added.values())} 项" + (f"，跳过重复 {skipped} 项" if skipped else ""), {"added": dict(added)}
    cap = build_capsule(store.data)
    if args.out:
        path = Path(args.out).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(cap + "\n", encoding="utf-8")
        return f"💊 记忆胶囊已保存：{path}（{len(cap)} 字符）", {"path": str(path), "length": len(cap)}
    return ("💊 学伴记忆胶囊（含个人信息，只发给你信任的设备/AI；新环境里说「恢复记忆胶囊」并粘贴即可）：\n" + cap), {"capsule": cap}


def cmd_import(store, args):
    p = Path(args.path).expanduser()
    if not p.is_file():
        raise XError(f"找不到文件：{p}")
    text = p.read_text("utf-8-sig")
    if text.lstrip().startswith("XB1:"):
        obj = parse_capsule(text)
    else:
        try:
            obj = json.loads(text)
        except ValueError as e:
            raise XError(f"无法解析 {p}：{e}")
        if isinstance(obj, dict) and obj.get("xueban_export"):
            obj = obj.get("data") or {}
    src = migrate(obj)
    if args.mode == "replace":
        if not args.yes:
            raise XError("replace 会覆盖当前档案（自动备份，可 undo）。请先向用户确认，再加 --yes。")
        store.data = src
        commit(store, "import", f"replace from {p.name}")
        return f"📥 已用 {p.name} 覆盖当前档案。", {"mode": "replace"}
    added, skipped = merge_into(store.data, src)
    commit(store, "import", f"merge from {p.name}")
    detail = "、".join(f"{SECTIONS[k][1] if k in SECTIONS else '个人信息'} {v}" for k, v in added.items())
    return f"📥 已合并 {p.name}：新增 {sum(added.values())} 项（{detail or '无'}）" + (f"，跳过重复 {skipped} 项" if skipped else ""), {"added": dict(added), "skipped": skipped}


def ics_escape(s):
    return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def ics_fold(line):
    if len(line.encode("utf-8")) <= 75:
        return line
    parts, cur, limit = [], b"", 75
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > limit:
            parts.append(cur.decode("utf-8"))
            cur, limit = b, 74
        else:
            cur += b
    parts.append(cur.decode("utf-8"))
    return "\r\n ".join(parts)


def build_ics(data, days=30):
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//XueBan//Study Companion//ZH", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "X-WR-CALNAME:学伴 · 学习日历"]
    n = 0

    def allday(uid, day, summary, desc=None, alarms=()):
        ev = ["BEGIN:VEVENT", f"UID:{uid}@xueban", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
              f"DTEND;VALUE=DATE:{(day + dt.timedelta(days=1)):%Y%m%d}", f"SUMMARY:{ics_escape(summary)}"]
        if desc:
            ev.append(f"DESCRIPTION:{ics_escape(desc)}")
        for trig in alarms:
            ev += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{ics_escape(summary)}", f"TRIGGER:{trig}", "END:VALARM"]
        ev.append("END:VEVENT")
        return ev

    for e in data["records"]["exams"]:
        day = to_date(e.get("date"))
        if day and e.get("status") != "done" and day >= today():
            lines += allday(f"exam-{e['id']}", day, f"📅 考试：{e['text']}", e.get("note") or e.get("target"), ("-P6DT15H", "-PT15H"))
            n += 1
    for t in data["records"]["tasks"]:
        day = to_date(t.get("due"))
        if day and t.get("status") in ("todo", "doing") and day >= today():
            lines += allday(f"task-{t['id']}", day, f"✅ {t['text']}", f"学伴待学清单 {t['id']}" + (f" · {t['subject']}" if t.get("subject") else ""), ("PT9H",))
            n += 1
    for g in data["records"]["goals"]:
        day = to_date(g.get("due"))
        if day and g.get("status") == "active" and day >= today():
            lines += allday(f"goal-{g['id']}", day, f"🎯 目标截止：{g['text']}", None, ("-PT15H",))
            n += 1
    counts = Counter()
    for sec in ("mistakes", "cards"):
        for r in data["records"][sec]:
            if r.get("status", "active") == "active":
                due = max(to_date((r.get("srs") or {}).get("due")) or today(), today())
                if due <= today() + dt.timedelta(days=days):
                    counts[due] += 1
    for day, c in sorted(counts.items()):
        lines += allday(f"review-{day:%Y%m%d}", day, f"🔁 学伴复习 {c} 项", "打开学伴说「开始复习」", ("PT20H",))
        n += 1
    lines.append("END:VCALENDAR")
    return "\r\n".join(ics_fold(ln) for ln in lines) + "\r\n", n


def cmd_ics(store, args):
    text, n = build_ics(store.data, args.days or 30)
    path = Path(args.out).expanduser() if args.out else store.home / "exports" / "xueban-calendar.ics"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return (f"📆 已生成日历文件：{path}（{n} 个事件：考试、任务截止、目标、复习提醒）\n"
            f"   导入方式：双击用系统日历打开，或在手机/Outlook/Google 日历中「导入 .ics」"), {"path": str(path), "events": n}


# ═════════════════════════════ 命令：维护 ═════════════════════════════

def doctor_issues(d):
    issues = []
    t = today()
    R = d["records"]
    for e in R["exams"]:
        day = to_date(e.get("date"))
        if e.get("status") != "done" and day and day < t:
            issues.append(("提醒", f"{e['id']} {e['text']} 的考试日期 {day} 已过", f"问用户考得如何 → done {e['id']} --score 分数，并做考后复盘"))
        if not day and e.get("status") != "done":
            issues.append(("完善", f"{e['id']} {e['text']} 还没有考试日期", f"问用户日期 → update {e['id']} --date YYYY-MM-DD"))
    for tk in R["tasks"]:
        due = to_date(tk.get("due"))
        if tk.get("status") in ("todo", "doing") and due and (t - due).days > 7:
            issues.append(("提醒", f"{tk['id']} {short(tk['text'], 20)} 已逾期 {(t - due).days} 天", "问用户还做不做 → postpone / done / delete"))
        if int(tk.get("postponed", 0) or 0) >= 3 and tk.get("status") in ("todo", "doing"):
            issues.append(("建议", f"{tk['id']} 已延期 {tk['postponed']} 次", "和用户聊聊卡点，拆小任务或调整预期"))
    for g in R["goals"]:
        due = to_date(g.get("due"))
        if g.get("status") == "active" and due and due < t:
            issues.append(("提醒", f"{g['id']} {short(g['text'], 20)} 的目标日 {due} 已过", "问用户：达成了吗？要不要调整目标日？"))
    for w in R["weak"]:
        upd = to_date(w.get("updated_at"))
        if is_open("weak", w) and upd and (t - upd).days > 45:
            issues.append(("核实", f"{w['id']} {short(w['text'], 20)} 记录于 {upd}，已较久未更新", "问用户现在是否仍然薄弱（可出 2-3 题检验）"))
    sess = d.get("active_session")
    if sess and parse_dt(sess.get("start")) and (now() - parse_dt(sess["start"])).total_seconds() > 4 * 3600:
        issues.append(("提醒", f"有一个已持续 {fmt_min((now() - parse_dt(sess['start'])).total_seconds() / 60)} 的计时没有结束", "问用户实际学了多久：stop 后用 update S? --minutes N 修正"))
    for sec in ("tasks", "goals", "weak", "facts", "cards", "exams"):
        groups = defaultdict(list)
        for r in R[sec]:
            if is_open(sec, r):
                groups[re.sub(r"\s+", "", str(r.get("text", "")).lower())].append(r["id"])
        for _, ids in groups.items():
            if len(ids) > 1:
                issues.append(("整理", f"{SECTIONS[sec][1]}里有重复：{'、'.join(ids)}", "问用户是否合并（保留一条，delete 其余）"))
    no_ans = [m["id"] for m in R["mistakes"] if m.get("status") == "active" and not m.get("answer")]
    if no_ans:
        issues.append(("完善", f"{len(no_ans)} 道错题缺少参考答案（{'、'.join(no_ans[:5])}）", "复习时补上：update M? --answer \"…\""))
    rows = topic_table(d)
    weak = [w for w in R["weak"] if is_open("weak", w)]
    for w in weak:
        rel = [r for r in rows if weak_matches(w, r)]
        if rel and all(r["n"] >= 6 and (r["mastery"] or 0) >= 0.85 for r in rel):
            issues.append(("好消息", f"{w['id']} {short(w['text'], 16)} 相关知识点近期掌握度 ≥85%", f"问用户是否标记为已掌握 → done {w['id']}"))
    for r in rows:
        if r["n"] >= 5 and (r["mastery"] or 0) < 0.5 and not any(weak_matches(w, r) for w in weak):
            issues.append(("发现", f"{r['subject']}/{r['topic']} 近期掌握度仅 {pct(r['mastery'])}（{r['n']} 题）",
                           "可以问用户要不要记为薄弱点（用户同意后：add weak … --source confirmed）"))
    return issues


def cmd_doctor(store, args):
    d = store.data
    issues = doctor_issues(d)
    lines = ["🩺 档案体检"]
    try:
        size = store.path.stat().st_size if store.exists() else 0
    except OSError:
        size = 0
    if size > 5 * 1024 * 1024:
        issues.append(("维护", f"档案文件已有 {size // 1024 // 1024} MB", "可 export 备份后 clear quizzes --only-done 等精简"))
    if not issues:
        lines.append("  ✅ 一切正常，没有需要处理的事项。")
    for level, what, how in issues:
        lines.append(f"  [{level}] {what}\n         → {how}")
    lines.append(f"  数据：{store.path}（{size // 1024} KB）")
    return "\n".join(lines), {"issues": [{"level": a, "what": b, "how": c} for a, b, c in issues]}


def cmd_path(store, args):
    bdir = store.pdir / "backups"
    nb = len(list(bdir.glob("*.json"))) if bdir.is_dir() else 0
    info = {"home": str(store.home), "profile": store.profile, "data": str(store.path), "exists": store.exists(),
            "backups": nb, "skill_dir": str(SKILL_DIR), "version": VERSION}
    return "\n".join(f"{k}: {v}" for k, v in info.items()), info


def cmd_profiles(store, args):
    pdir = store.home / "profiles"
    names = sorted(p.name for p in pdir.iterdir() if p.is_dir()) if pdir.is_dir() else []
    if store.profile not in names:
        names.append(store.profile)
    lines = ["👥 档案列表（--profile <名字> 临时切换，use <名字> 设为默认）："]
    for n in names:
        f = pdir / n / "data.json"
        info = ""
        if f.is_file():
            try:
                dd = json.loads(f.read_text("utf-8"))
                nm = pval(dd.get("profile", {}), "name")
                cnt = sum(len(v) for v in (dd.get("records") or {}).values())
                info = f"{nm or ''} · {cnt} 条记录"
            except ValueError:
                info = "（文件损坏）"
        else:
            info = "（空）"
        lines.append(f"  {'👉' if n == store.profile else '  '} {n}  {info}")
    return "\n".join(lines), {"profiles": names, "current": store.profile}


def cmd_use(store, args):
    name = sanitize_profile(args.name)
    store.write_config(current_profile=name)
    return f"👥 默认档案已切换为「{name}」。", {"current": name}


HELP_TEXT = """学伴 XueBan {version} · 学习档案与进度引擎
用法：python xueban.py [--home 目录] [--profile 档案名] [--json] <命令> [参数]

【开场 / 总览】
  brief                         会话开场简报（倒计时、待办、复习、打卡、建议）
  today                         今日安排          suggest      现在该学什么
  show [分区|ID|profile|done]   查看档案/分区/单条记录（--all 含已完成，--subject 过滤）
  search <关键词>               全档案搜索        countdown    考试倒计时与阶段策略
【记忆：个人信息与记录】
  set <字段> <值>               记住个人信息（称呼/身份/年级/每日可用时间/学习偏好…或自定义）
  unset <字段>                  删除个人信息
  add <分区> <内容> [选项]      新增记录：facts背景 goals目标 exams考试 tasks待学 weak薄弱点
                                plans计划 cards卡片 mistakes错题 journal日志 resources资料 rewards奖励 notes备忘
                                选项：--subject --topic --due --date --priority --est --level --goal
                                      --content/--content-file --back --total --unit --cost --set k=v
                                      --data '<json>' / --file x.json 批量；--source confirmed 表示用户确认过的推断
  update <ID> [选项]            修改单条（--text 新内容 --due … --status … --unset 字段）
  delete <ID>…                  删除单条（进回收站）   restore <ID>  从回收站恢复   trash  查看回收站
  clear <分区|profile> --yes    清空分区（先征得用户同意）  wipe --yes  清空全部   purge --yes  永久删除备份
  undo                          撤销上一次写操作   history   查看变更日志
  pause / resume                隐私暂停 / 恢复记录
【任务与进度】
  done <ID>… [--minutes N] [--score 分]   完成任务/达成目标/考完/掌握
  reopen <ID>   progress <ID> <值>   postpone <ID> [--to 日期|--days N]
【测验与复习】
  quiz plan [--subject S] [--count N]     自适应出题建议（错题/薄弱/低掌握/久未练/难度）
  quiz log --file q.json | --q 题干 --correct/--wrong [--score --max --topic --error-type …]
  quiz stats [--subject S] [--days N]     正确率、错因、自信度校准、趋势
  review [--subject S] [--ahead N]        今日到期的错题与卡片
  grade <ID> <again|hard|good|easy> …     复习评分（错题连对 N 次自动「斩杀」）
  card add <正面> <背面>   card import <tsv/csv>   card export [--include-mistakes]（Anki）
  mastery [--subject S]                   掌握度地图
【陪伴与时间】
  start [--subject S] [--task T] [--minutes N]   开始专注   pomodoro  番茄钟   stop  结束   timer  剩余时间
  log-time <分钟> [--subject S] [--date D]       补记学习时长
  checkin [--mood 1-5] [--energy 1-5] [文字]     每日签到
【报告与成就】
  stats [--days N]   report [--week|--month] [--out x.md]   heatmap [--weeks N]
  streak   xp   achievements [--all]   redeem <R-ID>
【导入导出】
  export [--format json|md] [--out 路径]   import <文件> [--mode merge|replace --yes]
  capsule [--out 路径]   capsule --restore <胶囊文本|文件>   ics [--out 路径]  日历文件
【设置与维护】
  config [键] [值]   profiles   use <档案名>   doctor   path   init   version
日期可写：2026-12-20、12-20、明天、周五、下周一、+3、3天后、月底；时长可写：45、1h30m、1.5小时
"""


def cmd_help(store, args):
    return HELP_TEXT.format(version=VERSION), {"version": VERSION}


def cmd_version(store, args):
    return f"学伴 XueBan {VERSION}（schema {SCHEMA_VERSION}）", {"version": VERSION}


# ═════════════════════════════ 参数解析 ═════════════════════════════

def add_record_flags(sp):
    sp.add_argument("--text", dest="text_opt", help="内容（等同位置参数）")
    sp.add_argument("--subject", "-s")
    sp.add_argument("--topic")
    sp.add_argument("--tags")
    sp.add_argument("--due")
    sp.add_argument("--date")
    sp.add_argument("--start")
    sp.add_argument("--end")
    sp.add_argument("--priority", "-p")
    sp.add_argument("--est")
    sp.add_argument("--goal")
    sp.add_argument("--task")
    sp.add_argument("--level")
    sp.add_argument("--status")
    sp.add_argument("--note")
    sp.add_argument("--source", choices=list(SOURCE_LABELS))
    sp.add_argument("--content")
    sp.add_argument("--content-file")
    sp.add_argument("--question")
    sp.add_argument("--answer")
    sp.add_argument("--user-answer")
    sp.add_argument("--error-type")
    sp.add_argument("--explanation")
    sp.add_argument("--type")
    sp.add_argument("--difficulty")
    sp.add_argument("--back")
    sp.add_argument("--deck")
    sp.add_argument("--total")
    sp.add_argument("--current")
    sp.add_argument("--unit")
    sp.add_argument("--cost")
    sp.add_argument("--period")
    sp.add_argument("--mood")
    sp.add_argument("--energy")
    sp.add_argument("--focus")
    sp.add_argument("--minutes")
    sp.add_argument("--score")
    sp.add_argument("--target")
    sp.add_argument("--evidence")
    sp.add_argument("--kind")
    sp.add_argument("--progress")
    sp.add_argument("--set", action="append", metavar="KEY=VALUE")
    sp.add_argument("--data", help="JSON 字符串（对象或列表）")
    sp.add_argument("--file", help="UTF-8 JSON 文件路径")
    sp.add_argument("--force", action="store_true", help=argparse.SUPPRESS)


def build_parser():
    p = argparse.ArgumentParser(prog="xueban.py", add_help=False)
    sub = p.add_subparsers(dest="cmd")

    def cmd(name, func, aliases=(), **kw):
        sp = sub.add_parser(name, aliases=list(aliases), add_help=True, **kw)
        sp.set_defaults(func=func, cmd_name=name)
        return sp

    cmd("help", cmd_help, ("h",))
    cmd("version", cmd_version)
    cmd("init", cmd_init)
    cmd("path", cmd_path)
    cmd("brief", cmd_brief)
    cmd("today", cmd_today)
    cmd("suggest", cmd_suggest, ("next",))
    cmd("countdown", cmd_countdown)
    sp = cmd("show", cmd_show, ("list", "ls"))
    sp.add_argument("target", nargs="*")
    sp.add_argument("--all", action="store_true")
    sp.add_argument("--status")
    sp.add_argument("--subject", "-s")
    sp.add_argument("--limit", type=int)
    sp = cmd("search", cmd_search, ("find",))
    sp.add_argument("keyword", nargs="+")
    sp = cmd("set", cmd_set)
    sp.add_argument("key")
    sp.add_argument("value", nargs="+")
    sp.add_argument("--confirmed", action="store_true")
    sp.add_argument("--force", action="store_true")
    sp = cmd("unset", cmd_unset)
    sp.add_argument("keys", nargs="+")
    sp = cmd("add", cmd_add, ("new",))
    sp.add_argument("section")
    sp.add_argument("text", nargs="*")
    add_record_flags(sp)
    sp = cmd("update", cmd_update, ("edit",))
    sp.add_argument("id")
    add_record_flags(sp)
    sp.add_argument("--unset")
    sp = cmd("delete", cmd_delete, ("del", "rm"))
    sp.add_argument("ids", nargs="+")
    sp = cmd("restore", cmd_restore)
    sp.add_argument("id")
    cmd("trash", cmd_trash)
    sp = cmd("clear", cmd_clear)
    sp.add_argument("section")
    sp.add_argument("--yes", action="store_true")
    sp.add_argument("--only-done", action="store_true")
    sp = cmd("wipe", cmd_wipe)
    sp.add_argument("--yes", action="store_true")
    sp = cmd("purge", cmd_purge)
    sp.add_argument("--yes", action="store_true")
    cmd("undo", cmd_undo)
    sp = cmd("history", cmd_history, ("changelog",))
    sp.add_argument("--limit", type=int)
    sp = cmd("config", cmd_config, ("settings",))
    sp.add_argument("key", nargs="?")
    sp.add_argument("value", nargs="*")
    cmd("pause", cmd_pause)
    cmd("resume", cmd_resume)
    sp = cmd("done", cmd_done, ("finish", "complete"))
    sp.add_argument("ids", nargs="+")
    sp.add_argument("--minutes")
    sp.add_argument("--score")
    sp.add_argument("--note")
    sp = cmd("reopen", cmd_reopen)
    sp.add_argument("id")
    sp = cmd("progress", cmd_progress)
    sp.add_argument("id")
    sp.add_argument("value")
    sp = cmd("postpone", cmd_postpone, ("delay",))
    sp.add_argument("id")
    sp.add_argument("--to")
    sp.add_argument("--days", type=int)

    qp = cmd("quiz", None)
    qsub = qp.add_subparsers(dest="qcmd")
    sp = qsub.add_parser("log")
    sp.set_defaults(func=cmd_quiz_log, cmd_name="quiz-log")
    for f in ("--data", "--file", "--subject", "--topic", "--mode", "--title", "--minutes", "--date", "--q",
              "--answer", "--user-answer", "--type", "--difficulty", "--score", "--max", "--error-type",
              "--explanation", "--confidence", "--hints", "--mistake-id"):
        sp.add_argument(f)
    sp.add_argument("--correct", action="store_true")
    sp.add_argument("--wrong", action="store_true")
    sp.add_argument("--partial", action="store_true")
    sp.add_argument("--no-mistakes", action="store_true")
    sp = qsub.add_parser("stats")
    sp.set_defaults(func=cmd_quiz_stats, cmd_name="quiz-stats")
    sp.add_argument("--subject", "-s")
    sp.add_argument("--topic")
    sp.add_argument("--days", type=int)
    sp = qsub.add_parser("plan")
    sp.set_defaults(func=cmd_quiz_plan, cmd_name="quiz-plan")
    sp.add_argument("--subject", "-s")
    sp.add_argument("--count", type=int)

    sp = cmd("review", cmd_review)
    sp.add_argument("--subject", "-s")
    sp.add_argument("--type")
    sp.add_argument("--ahead", type=int)
    sp.add_argument("--limit", type=int)
    sp = cmd("grade", cmd_grade, ("rate",))
    sp.add_argument("pairs", nargs="+")

    cp = cmd("card", None, ("cards",))
    csub = cp.add_subparsers(dest="ccmd")
    sp = csub.add_parser("add")
    sp.set_defaults(func=cmd_card_add, cmd_name="card-add")
    sp.add_argument("front")
    sp.add_argument("rest", nargs="*")
    for f in ("--back", "--subject", "--topic", "--deck", "--tags"):
        sp.add_argument(f)
    sp = csub.add_parser("import")
    sp.set_defaults(func=cmd_card_import, cmd_name="card-import")
    sp.add_argument("path")
    for f in ("--subject", "--topic", "--deck"):
        sp.add_argument(f)
    sp = csub.add_parser("export")
    sp.set_defaults(func=cmd_card_export, cmd_name="card-export")
    sp.add_argument("--out")
    sp.add_argument("--subject")
    sp.add_argument("--include-mistakes", action="store_true")

    for name, pomo in (("start", False), ("pomodoro", True)):
        sp = cmd(name, cmd_start)
        sp.set_defaults(pomodoro=pomo, cmd_name="start")
        for f in ("--subject", "--task", "--minutes", "--note"):
            sp.add_argument(f)
        sp.add_argument("-s", dest="subject")
        sp.add_argument("--force", action="store_true")
    sp = cmd("stop", cmd_stop, ("end",))
    sp.add_argument("--note")
    sp.add_argument("--focus")
    cmd("timer", cmd_timer)
    sp = cmd("log-time", cmd_log_time, ("logtime",))
    sp.add_argument("minutes")
    for f in ("--subject", "--date", "--task", "--note", "--focus"):
        sp.add_argument(f)
    sp.add_argument("-s", dest="subject")
    sp = cmd("checkin", cmd_checkin)
    sp.add_argument("text", nargs="*")
    sp.add_argument("--mood")
    sp.add_argument("--energy")
    sp.add_argument("--force", action="store_true")
    sp = cmd("redeem", cmd_redeem)
    sp.add_argument("id")

    sp = cmd("stats", cmd_stats, ("dashboard",))
    sp.add_argument("--days", type=int)
    sp = cmd("report", cmd_report)
    sp.add_argument("--days", type=int)
    sp.add_argument("--week", action="store_true")
    sp.add_argument("--month", action="store_true")
    sp.add_argument("--out")
    sp = cmd("heatmap", cmd_heatmap)
    sp.add_argument("--weeks", type=int)
    sp = cmd("mastery", cmd_mastery)
    sp.add_argument("--subject", "-s")
    cmd("streak", cmd_streak)
    cmd("xp", cmd_xp, ("level",))
    sp = cmd("achievements", cmd_achievements, ("badges",))
    sp.add_argument("--all", action="store_true")

    sp = cmd("export", cmd_export)
    sp.add_argument("--format")
    sp.add_argument("--out")
    sp = cmd("import", cmd_import)
    sp.add_argument("path")
    sp.add_argument("--mode", choices=("merge", "replace"), default="merge")
    sp.add_argument("--yes", action="store_true")
    sp = cmd("capsule", cmd_capsule)
    sp.add_argument("--out")
    sp.add_argument("--restore")
    sp.add_argument("--mode", choices=("merge", "replace"), default="merge")
    sp.add_argument("--yes", action="store_true")
    sp = cmd("ics", cmd_ics, ("calendar",))
    sp.add_argument("--out")
    sp.add_argument("--days", type=int)

    cmd("doctor", cmd_doctor)
    cmd("profiles", cmd_profiles)
    sp = cmd("use", cmd_use)
    sp.add_argument("name")
    return p


PAUSE_BLOCKED = {"add", "set", "update", "done", "reopen", "progress", "postpone", "quiz-log", "grade",
                 "card-add", "card-import", "start", "log-time", "checkin", "redeem", "import"}


def extract_globals(argv):
    opts = {"home": None, "profile": None, "json": False}
    rest, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--json":
            opts["json"] = True
        elif a in ("--home", "--profile"):
            if i + 1 >= len(argv):
                raise XError(f"{a} 需要一个值")
            opts[a[2:]] = argv[i + 1]
            i += 1
        elif a.startswith("--home=") or a.startswith("--profile="):
            k, v = a[2:].split("=", 1)
            opts[k] = v
        else:
            rest.append(a)
        i += 1
    return opts, rest


def emit(text, payload, as_json, emoji=True):
    if as_json:
        out = {"ok": True}
        out.update(payload or {})
        out["message"] = text
        print(json.dumps(out, ensure_ascii=False, default=str, indent=1))
    else:
        print(text if emoji else strip_emoji(text))


def main(argv=None):
    setup_io()
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    try:
        opts, rest = extract_globals(argv)
        as_json = opts["json"]
        parser = build_parser()
        if not rest or rest in (["-h"], ["--help"]):
            rest = ["help"]
        try:
            args = parser.parse_args(rest)
        except SystemExit as e:
            return int(e.code or 0)
        if getattr(args, "func", None) is None:
            rest = ["help"]
            args = parser.parse_args(rest)
        home = resolve_home(opts["home"])
        store = Store(home, opts["profile"])
        if store.data["settings"].get("paused") and args.cmd_name in PAUSE_BLOCKED:
            raise XError("🔒 隐私暂停中：本次不会写入档案。等用户说「恢复记录」后运行 resume。")
        text, payload = args.func(store, args)
        emit(text, payload, as_json, emoji=store.data["settings"].get("emoji", "on") != "off")
        return 0
    except XError as e:
        if as_json:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        else:
            print(f"❌ {e}", file=sys.stderr)
        return e.code
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
