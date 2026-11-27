# -*- coding: utf-8 -*-
"""学伴 XueBan 档案引擎测试（仅标准库）：python -m unittest discover -s tests -v"""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "xueban.py"
spec = importlib.util.spec_from_file_location("xueban", str(SCRIPT))
xb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(xb)

BASE_NOW = "2026-11-17T19:30:00+08:00"  # 周二


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xueban-test-"))
        self.home = self.tmp / "home"
        self._env = {k: os.environ.get(k) for k in ("XUEBAN_HOME", "XUEBAN_NOW")}
        os.environ["XUEBAN_HOME"] = str(self.home)
        os.environ["XUEBAN_NOW"] = BASE_NOW

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def at(self, iso):
        os.environ["XUEBAN_NOW"] = iso

    def run_cli(self, *argv, ok=True):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = xb.main([str(a) for a in argv])
        if ok:
            self.assertEqual(code, 0, f"命令失败：{argv}\nstdout={out.getvalue()}\nstderr={err.getvalue()}")
        return code, out.getvalue(), err.getvalue()

    def out(self, *argv):
        return self.run_cli(*argv)[1]

    def data(self, profile="default"):
        return json.loads((self.home / "profiles" / profile / "data.json").read_text("utf-8"))

    def write_json(self, name, obj):
        p = self.tmp / name
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        return p


class TestParsing(Base):
    def test_parse_date(self):
        base = dt.date(2026, 11, 17)  # 周二
        P = lambda s, f=True: xb.parse_date(s, prefer_future=f, base=base)
        self.assertEqual(P("今天"), base)
        self.assertEqual(P("明天"), dt.date(2026, 11, 18))
        self.assertEqual(P("后天"), dt.date(2026, 11, 19))
        self.assertEqual(P("+3"), dt.date(2026, 11, 20))
        self.assertEqual(P("3天后"), dt.date(2026, 11, 20))
        self.assertEqual(P("2周后"), dt.date(2026, 12, 1))
        self.assertEqual(P("周五"), dt.date(2026, 11, 20))
        self.assertEqual(P("周二"), base)
        self.assertEqual(P("下周一"), dt.date(2026, 11, 23))
        self.assertEqual(P("本周日"), dt.date(2026, 11, 22))
        self.assertEqual(P("月底"), dt.date(2026, 11, 30))
        self.assertEqual(P("2027-06-07"), dt.date(2027, 6, 7))
        self.assertEqual(P("2027/6/7"), dt.date(2027, 6, 7))
        self.assertEqual(P("2027年6月7日"), dt.date(2027, 6, 7))
        self.assertEqual(P("20270607"), dt.date(2027, 6, 7))
        self.assertEqual(P("6月7日"), dt.date(2027, 6, 7))        # 已过 → 明年
        self.assertEqual(P("12-20"), dt.date(2026, 12, 20))
        self.assertEqual(P("11-10", False), dt.date(2026, 11, 10))  # 过去偏好
        self.assertEqual(P("12-20", False), dt.date(2025, 12, 20))
        self.assertEqual(P("25号"), dt.date(2026, 11, 25))
        self.assertEqual(P("3号"), dt.date(2026, 12, 3))
        self.assertIsNone(P(""))
        with self.assertRaises(xb.XError):
            P("下辈子")
        with self.assertRaises(xb.XError):
            P("2026-02-30")

    def test_parse_minutes(self):
        M = xb.parse_minutes
        self.assertEqual(M("45"), 45)
        self.assertEqual(M("1h30m"), 90)
        self.assertEqual(M("1.5小时"), 90)
        self.assertEqual(M("1小时30分钟"), 90)
        self.assertEqual(M("90分钟"), 90)
        self.assertEqual(M("半小时"), 30)
        self.assertEqual(M("1个半小时"), 90)
        self.assertEqual(M("2hours"), 120)
        self.assertEqual(M(25), 25)
        with self.assertRaises(xb.XError):
            M("很久")

    def test_misc_normalizers(self):
        self.assertEqual(xb.parse_priority("高"), "high")
        self.assertEqual(xb.parse_priority("p3"), "low")
        self.assertEqual(xb.norm_error("计算"), "计算失误")
        self.assertEqual(xb.norm_error("概念混淆了"), "概念不清")
        self.assertEqual(xb.norm_error("自定义错因"), "自定义错因")
        self.assertEqual(xb.norm_section("薄弱点"), "weak")
        self.assertEqual(xb.norm_section("待办"), "tasks")
        self.assertEqual(xb.norm_mode("模考"), "exam")
        self.assertEqual(xb.parse_grade("秒答"), 3)
        self.assertEqual(xb.norm_status("进行中", "tasks"), "doing")


class TestSRS(unittest.TestCase):
    def test_sm2_progression(self):
        day = dt.date(2026, 11, 17)
        s = xb.srs_new(day)
        s = xb.srs_apply(s, 2, "sm2", day)
        self.assertEqual(s["interval"], 1)
        s = xb.srs_apply(s, 2, "sm2", day)
        self.assertEqual(s["interval"], 3)
        s = xb.srs_apply(s, 2, "sm2", day)
        self.assertGreaterEqual(s["interval"], 7)
        self.assertEqual(s["streak"], 3)
        s = xb.srs_apply(s, 0, "sm2", day)
        self.assertEqual((s["interval"], s["streak"], s["lapses"]), (1, 0, 1))
        self.assertGreaterEqual(s["ease"], 1.3)
        self.assertEqual(len(s["history"]), 4)

    def test_ebbinghaus_steps(self):
        day = dt.date(2026, 11, 17)
        s = xb.srs_new(day)
        got = []
        for _ in range(4):
            s = xb.srs_apply(s, 2, "ebbinghaus", day)
            got.append(s["interval"])
        self.assertEqual(got, [1, 2, 4, 7])
        s = xb.srs_apply(s, 0, "ebbinghaus", day)
        self.assertEqual(s["interval"], 1)
        s = xb.srs_apply(s, 3, "ebbinghaus", day)
        self.assertEqual(s["interval"], 4)

    def test_level_info(self):
        self.assertEqual(xb.level_info(0)["level"], 1)
        self.assertEqual(xb.level_info(99)["level"], 1)
        self.assertEqual(xb.level_info(100)["level"], 2)
        self.assertEqual(xb.level_info(300)["level"], 3)
        self.assertEqual(xb.level_info(4500)["level"], 10)


class TestMemory(Base):
    def test_profile_set_update_unset(self):
        self.assertIn("已记住", self.out("set", "称呼", "小林"))
        self.assertIn("小林 → 小林同学", self.out("set", "name", "小林同学"))
        d = self.data()
        self.assertEqual(d["profile"]["name"]["value"], "小林同学")
        self.assertEqual(d["profile"]["name"]["source"], "user")
        self.out("set", "目标院校", "浙江大学")
        self.assertIn("目标院校", self.data()["profile"])
        self.out("unset", "目标院校")
        self.assertNotIn("目标院校", self.data()["profile"])

    def test_sensitive_info_rejected(self):
        code, _, err = self.run_cli("set", "密码", "abc123", ok=False)
        self.assertNotEqual(code, 0)
        code, _, _ = self.run_cli("set", "密码", "abc123", "--force", ok=False)
        self.assertNotEqual(code, 0, "密码即使 --force 也不能保存")
        code, _, _ = self.run_cli("add", "facts", "我的手机号是13812345678", ok=False)
        self.assertNotEqual(code, 0)
        code, _, _ = self.run_cli("set", "手机号", "13812345678", ok=False)
        self.assertNotEqual(code, 0)
        self.out("add", "facts", "我在学密码学和网络安全")  # 正常学习内容不应误伤

    def test_add_update_delete_restore_undo(self):
        self.out("add", "tasks", "导数专项", "--subject", "数学", "--due", "明天", "-p", "高", "--est", "40")
        t = self.data()["records"]["tasks"][0]
        self.assertEqual((t["id"], t["due"], t["priority"], t["est"], t["status"]), ("T1", "2026-11-18", "high", 40, "todo"))
        self.assertIn("截止", self.out("update", "T1", "--due", "周五", "--text", "导数大题专项"))
        t = self.data()["records"]["tasks"][0]
        self.assertEqual((t["due"], t["text"]), ("2026-11-20", "导数大题专项"))
        self.out("delete", "T1")
        self.assertEqual(self.data()["records"]["tasks"], [])
        self.out("restore", "T1")
        self.assertEqual(self.data()["records"]["tasks"][0]["id"], "T1")
        self.out("undo")  # 撤销 restore
        self.assertEqual(self.data()["records"]["tasks"], [])
        self.out("add", "tasks", "新任务")
        self.assertEqual(self.data()["records"]["tasks"][0]["id"], "T2", "ID 不复用")
        code, _, _ = self.run_cli("delete", "T99", ok=False)
        self.assertNotEqual(code, 0)

    def test_clear_and_wipe_need_confirmation(self):
        self.out("add", "weak", "完形填空", "--subject", "英语")
        code, _, err = self.run_cli("clear", "weak", ok=False)
        self.assertNotEqual(code, 0)
        self.assertEqual(len(self.data()["records"]["weak"]), 1)
        self.out("clear", "weak", "--yes")
        self.assertEqual(self.data()["records"]["weak"], [])
        self.assertEqual(len(self.data()["trash"]), 1)
        code, _, _ = self.run_cli("wipe", ok=False)
        self.assertNotEqual(code, 0)
        self.out("set", "称呼", "A")
        self.out("wipe", "--yes")
        self.assertEqual(self.data()["profile"], {})
        self.out("undo")
        self.assertEqual(self.data()["profile"]["name"]["value"], "A")
        self.out("purge", "--yes")
        self.assertEqual(list((self.home / "profiles" / "default" / "backups").glob("*.json")), [])

    def test_pause_blocks_new_records(self):
        self.out("pause")
        code, _, _ = self.run_cli("add", "tasks", "不应记录", ok=False)
        self.assertNotEqual(code, 0)
        code, _, _ = self.run_cli("set", "称呼", "X", ok=False)
        self.assertNotEqual(code, 0)
        self.out("resume")
        self.out("add", "tasks", "现在可以记录")
        self.assertEqual(len(self.data()["records"]["tasks"]), 1)

    def test_batch_add_and_show(self):
        f = self.write_json("t.json", [{"text": "A", "due": "今天"}, {"text": "B", "priority": "低"}])
        self.out("add", "tasks", "--file", f)
        self.assertEqual([t["id"] for t in self.data()["records"]["tasks"]], ["T1", "T2"])
        self.assertIn("T1", self.out("show", "tasks"))
        self.assertIn("待学清单", self.out("show", "T2"))
        self.out("done", "T1", "--minutes", "30")
        d = self.data()
        self.assertEqual(d["records"]["tasks"][0]["status"], "done")
        self.assertEqual(d["records"]["sessions"][0]["minutes"], 30)
        self.assertIn("T1", self.out("show", "done"))


class TestQuizAndReview(Base):
    QUIZ = {
        "subject": "数学", "topic": "导数", "mode": "专项", "minutes": 15,
        "questions": [
            {"q": "Q-a", "type": "单选", "topic": "单调性", "answer": "A", "user_answer": "A", "correct": True},
            {"q": "Q-b", "type": "解答", "topic": "含参讨论", "score": 4, "max_score": 12, "error_type": "方法"},
            {"q": "Q-c", "type": "填空", "topic": "切线", "correct": False, "error_type": "计算", "answer": "y=x+1"},
            {"q": "Q-d", "type": "作文", "topic": "写作", "score": 8, "max_score": 10},
        ],
    }

    def test_quiz_log_creates_mistakes(self):
        out = self.out("quiz", "log", "--file", self.write_json("q.json", self.QUIZ))
        self.assertIn("Q1", out)
        d = self.data()
        qz = d["records"]["quizzes"][0]
        self.assertEqual((qz["count"], qz["correct"], qz["mode"]), (4, 1, "drill"))
        ms = d["records"]["mistakes"]
        self.assertEqual([m["question"] for m in ms], ["Q-b", "Q-c"], "主观题 80% 不进错题本")
        self.assertEqual(ms[0]["error_type"], "方法不会")
        self.assertEqual(ms[1]["srs"]["due"], "2026-11-18")
        self.assertEqual(ms[1]["quiz_id"], "Q1")

    def test_redo_mastery_and_revive(self):
        self.out("quiz", "log", "--q", "Q-x", "--wrong", "--subject", "数学", "--topic", "极限", "--answer", "1")
        days = ["2026-11-18", "2026-11-19", "2026-11-22"]
        for i, day in enumerate(days):
            self.at(day + "T20:00:00+08:00")
            redo = {"mode": "redo", "questions": [{"q": "变式", "topic": "极限", "mistake_id": "M1", "correct": True}]}
            out = self.out("quiz", "log", "--file", self.write_json(f"r{i}.json", redo))
        self.assertIn("斩杀", out)
        m = self.data()["records"]["mistakes"][0]
        self.assertEqual(m["status"], "mastered")
        self.out("grade", "M1", "again")
        m = self.data()["records"]["mistakes"][0]
        self.assertEqual((m["status"], m["srs"]["streak"]), ("active", 0))

    def test_redo_only_applies_to_pre_existing_mistakes(self):
        quiz = {"questions": [
            {"q": "新题", "correct": False, "topic": "A"},
            {"q": "引用了不存在/同批次的错题", "mistake_id": "M1", "correct": False, "topic": "A"},
        ]}
        out = self.out("quiz", "log", "--file", self.write_json("q.json", quiz))
        self.assertIn("已按普通题处理", out)
        ms = self.data()["records"]["mistakes"]
        self.assertEqual([m["id"] for m in ms], ["M1", "M2"])
        self.assertEqual(ms[0]["srs"]["history"], [], "同一次测验里新建的错题不能被当成重做")

    def test_review_and_grade_cards(self):
        self.out("card", "add", "abandon", "放弃", "--subject", "英语")
        self.assertIn("C1", self.out("review"))
        self.out("grade", "C1", "good")
        self.assertIn("没有到期", self.out("review"))
        self.assertEqual(self.data()["records"]["cards"][0]["srs"]["due"], "2026-11-18")
        code, _, _ = self.run_cli("grade", "C1", ok=False)
        self.assertNotEqual(code, 0)

    def test_quiz_plan_stats_mastery(self):
        self.out("add", "weak", "含参讨论", "--subject", "数学", "--topic", "含参讨论")
        self.out("quiz", "log", "--file", self.write_json("q.json", self.QUIZ))
        self.at("2026-11-18T20:00:00+08:00")
        plan = self.out("quiz", "plan", "--subject", "数学")
        self.assertIn("W1", plan)
        self.assertIn("M", plan)
        self.assertIn("含参讨论", self.out("quiz", "stats"))
        self.assertIn("已记为薄弱", self.out("mastery"))


class TestProgressAndReports(Base):
    def populate(self):
        self.out("set", "称呼", "小林")
        self.out("add", "goals", "数学130", "--due", "2027-06-07")
        self.out("add", "exams", "期末考试", "--date", "12-12")
        self.out("add", "tasks", "导数", "--due", "今天", "-p", "高")
        self.out("start", "--subject", "数学", "--minutes", "25")
        self.at("2026-11-17T20:10:00+08:00")
        self.out("stop", "--focus", "4")
        self.out("quiz", "log", "--q", "1+1", "--correct", "--subject", "数学", "--topic", "加法")
        self.at("2026-11-18T08:00:00+08:00")
        self.out("checkin", "--mood", "4", "状态不错")
        self.out("log-time", "45", "--subject", "英语")

    def test_streak_xp_and_session(self):
        self.populate()
        s = self.data()["records"]["sessions"]
        self.assertEqual(s[0]["minutes"], 40)
        cur, longest, today_done = xb.streaks(xb.activity_map(self.data()))
        self.assertEqual((cur, longest, today_done), (2, 2, True))
        self.assertGreater(xb.total_xp(self.data()), 0)
        self.assertIn("hello", self.data()["achievements"])

    def test_every_read_command_runs(self):
        for argv in (["brief"], ["show"], ["today"], ["stats"], ["report"], ["heatmap"], ["mastery"],
                     ["xp"], ["achievements", "--all"], ["streak"], ["countdown"], ["doctor"], ["suggest"],
                     ["review"], ["quiz", "plan"], ["quiz", "stats"], ["history"], ["config"], ["path"],
                     ["profiles"], ["help"], ["trash"], ["show", "profile"]):
            self.run_cli(*argv)
        self.populate()
        for argv in (["brief"], ["show"], ["show", "tasks", "--all"], ["show", "E1"], ["today"], ["stats", "--days", "30"],
                     ["report", "--month"], ["heatmap", "--weeks", "20"], ["mastery"], ["xp"], ["achievements"],
                     ["streak"], ["countdown"], ["doctor"], ["suggest"], ["search", "导数"], ["--json", "brief"]):
            self.run_cli(*argv)

    def test_progress_postpone_redeem(self):
        self.out("add", "goals", "G", "--due", "+30")
        self.out("progress", "G1", "60%")
        self.assertEqual(self.data()["records"]["goals"][0]["progress"], 60)
        self.out("add", "resources", "高数", "--total", "12", "--unit", "章")
        self.out("progress", "L1", "3/12")
        self.assertEqual(self.data()["records"]["resources"][0]["current"], 3)
        self.out("add", "tasks", "拖延的任务", "--due", "今天")
        for _ in range(3):
            out = self.out("postpone", "T1", "--days", "1")
        self.assertIn("多次延期", out)
        self.out("add", "rewards", "奖励", "--cost", "99999")
        code, _, _ = self.run_cli("redeem", "R1", ok=False)
        self.assertNotEqual(code, 0)


class TestPortability(Base):
    def test_export_import_and_capsule(self):
        self.out("set", "称呼", "小林")
        self.out("add", "weak", "导数")
        self.out("card", "add", "apple", "苹果")
        exp = self.tmp / "exp.json"
        self.out("export", "--out", exp)
        cap = self.tmp / "cap.txt"
        self.out("capsule", "--out", cap)
        self.assertTrue(cap.read_text("utf-8").startswith("XB1:"))
        os.environ["XUEBAN_HOME"] = str(self.tmp / "home2")
        self.home = self.tmp / "home2"
        self.out("capsule", "--restore", cap)
        d = self.data()
        self.assertEqual(d["profile"]["name"]["value"], "小林")
        self.assertEqual(len(d["records"]["weak"]), 1)
        out = self.out("import", exp)
        self.assertIn("跳过重复", out)
        self.assertEqual(len(self.data()["records"]["cards"]), 1)
        self.out("export", "--format", "md", "--out", self.tmp / "exp.md")
        self.assertIn("学伴学习档案", (self.tmp / "exp.md").read_text("utf-8"))

    def test_ics_and_anki(self):
        self.out("add", "exams", "期末考试", "--date", "12-12")
        self.out("add", "tasks", "很长很长的任务标题" * 6, "--due", "明天")
        self.out("card", "add", "a<b", "小于\n第二行")
        ics = self.tmp / "c.ics"
        self.out("ics", "--out", ics)
        raw = ics.read_bytes()
        self.assertIn(b"BEGIN:VCALENDAR\r\n", raw)
        self.assertIn(b"DTSTART;VALUE=DATE:20261212", raw)
        for line in raw.split(b"\r\n"):
            self.assertLessEqual(len(line), 75, line)
        anki = self.tmp / "a.txt"
        self.out("card", "export", "--out", anki)
        text = anki.read_text("utf-8")
        self.assertIn("#separator:tab", text)
        self.assertIn("a&lt;b\t小于<br>第二行", text)

    def test_profiles(self):
        self.out("--profile", "妹妹", "set", "称呼", "小雨")
        self.assertEqual(self.data("妹妹")["profile"]["name"]["value"], "小雨")
        self.out("use", "妹妹")
        self.assertIn("小雨", self.out("brief"))

    def test_json_output(self):
        _, out, _ = self.run_cli("--json", "add", "tasks", "T")
        obj = json.loads(out)
        self.assertTrue(obj["ok"])
        self.assertEqual(obj["ids"], ["T1"])
        code, out, _ = self.run_cli("show", "T9", "--json", ok=False)
        self.assertFalse(json.loads(out)["ok"])

    def test_home_resolution(self):
        os.environ.pop("XUEBAN_HOME", None)
        learn = self.tmp / "learn"
        (learn / "a" / "b").mkdir(parents=True)
        old = os.getcwd()
        try:
            os.chdir(str(learn))
            self.run_cli("init")
            self.assertTrue((learn / ".xueban" / "config.json").is_file())
            os.chdir(str(learn / "a" / "b"))
            self.assertEqual(xb.resolve_home(), (learn / ".xueban").resolve())
            os.chdir(str(ROOT))
            with self.assertRaises(xb.XError):
                xb.resolve_home()
        finally:
            os.chdir(old)


if __name__ == "__main__":
    unittest.main(verbosity=2)
