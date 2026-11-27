# -*- coding: utf-8 -*-
"""校验 skill 包结构：frontmatter 合规、引用的文件都存在、长文档有目录。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "SKILL.md"


def read_frontmatter(text):
    lines = text.splitlines()
    assert lines and lines[0].strip() == "---", "SKILL.md 必须以 --- 开头"
    end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    data, parent = {}, None
    for line in lines[1:end]:
        if not line.strip():
            continue
        if line.startswith((" ", "\t")) and parent:
            k, _, v = line.strip().partition(":")
            data[parent][k.strip()] = v.strip().strip('"')
            continue
        k, _, v = line.partition(":")
        k, v = k.strip(), v.strip()
        if v == "":
            data[k], parent = {}, k
        else:
            data[k], parent = v.strip('"'), None
    return data, "\n".join(lines[end + 1:])


class TestSkillPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = SKILL.read_text("utf-8")
        cls.meta, cls.body = read_frontmatter(cls.text)

    def test_name(self):
        name = self.meta.get("name", "")
        self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(name), 64)

    def test_description(self):
        desc = self.meta.get("description", "")
        self.assertTrue(desc)
        self.assertLessEqual(len(desc), 500, "DeepSeek Harness 目录默认只展示前 500 字")
        self.assertLessEqual(len(desc), 1024, "Agent Skills 规范上限 1024 字")
        for kw in ("学习", "复习", "考试", "出题", "批改", "错题", "计划", "档案"):
            self.assertIn(kw, desc)

    def test_no_rejected_keys(self):
        for bad in ("disableModelInvocation", "modelInvocable", "userInvocable"):
            self.assertNotIn(bad, self.meta, f"{bad} 会让 DeepSeek Harness 丢弃整个 skill")
        allowed = {"name", "description", "license", "compatibility", "metadata", "allowed-tools",
                   "whenToUse", "disable-model-invocation", "user-invocable"}
        self.assertTrue(set(self.meta) <= allowed, set(self.meta) - allowed)
        self.assertLessEqual(len(self.meta.get("compatibility", "")), 500)

    def test_body_is_concise(self):
        self.assertLess(len(self.body.splitlines()), 500, "SKILL.md 正文应保持精简，细节放 references/")

    def test_referenced_files_exist(self):
        pattern = re.compile(r"`?((?:references|assets|scripts)/[A-Za-z0-9_.\-/]+\.(?:md|py|json))`?")
        docs = [SKILL] + sorted((ROOT / "references").glob("*.md")) + [ROOT / "README.md"]
        missing = []
        for doc in docs:
            for rel in pattern.findall(doc.read_text("utf-8")):
                if not (ROOT / rel).exists():
                    missing.append(f"{doc.name} → {rel}")
        self.assertEqual(missing, [])

    def test_every_reference_is_routed(self):
        for ref in (ROOT / "references").glob("*.md"):
            self.assertIn(f"references/{ref.name}", self.text, f"{ref.name} 没有在 SKILL.md 中被引用")

    def test_long_references_have_toc(self):
        for ref in (ROOT / "references").glob("*.md"):
            lines = ref.read_text("utf-8").splitlines()
            if len(lines) > 100:
                self.assertTrue(any(l.strip() == "## 目录" for l in lines), f"{ref.name} 超过 100 行，需要目录")

    def test_runtime_files_present(self):
        for rel in ("scripts/xueban.py", "assets/fallback-profile.md", "assets/exam-paper-template.md",
                    "assets/quiz-log.example.json", "assets/tasks.example.json", "LICENSE"):
            self.assertTrue((ROOT / rel).is_file(), rel)


if __name__ == "__main__":
    unittest.main(verbosity=2)
