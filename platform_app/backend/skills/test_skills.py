import dataclasses
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from platform_app.backend.skills import list_skills, load_skill, save_skill


class BundledSkillTests(unittest.TestCase):
    def test_inventory_report_discovery_and_loading(self):
        skill = load_skill("inventory-report")
        self.assertEqual(skill.tool, "inventory_total")
        self.assertEqual(skill.heading, "库存报告")
        self.assertIn("inventory_total", skill.instructions)
        self.assertIn({"name": skill.name, "description": skill.description, "tool": skill.tool}, list_skills())
        with self.assertRaises(dataclasses.FrozenInstanceError):
            skill.heading = "changed"


class LocalSkillTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workspace = Path(directory.name)
        self.root = self.workspace / "skills"
        self.enterContext(patch("platform_app.backend.skills.SKILLS_ROOT", self.root))

    def test_save_uses_fixed_tool_and_can_update_description_and_markdown(self):
        self.assertEqual(list_skills(), [])
        first = save_skill("daily-stock", "需要汇总库存时使用。", "初稿", "调用 inventory_total。")
        self.assertEqual(first.tool, "inventory_total")
        edited = save_skill("daily-stock", "需要汇总当日库存时使用。", "当日库存", "# 操作\n\n核对输出。")
        self.assertEqual(edited, load_skill("daily-stock"))
        self.assertEqual(edited.instructions, "# 操作\n\n核对输出。")
        self.assertEqual(list_skills(), [{"name": "daily-stock", "description": edited.description,
                                          "tool": "inventory_total"}])

    def test_invalid_save_leaves_the_previous_skill_readable(self):
        original = save_skill("daily-stock", "需要汇总库存时使用。", "库存", "使用 inventory_total。")
        for value in ('"引号标量"', "多行\n内容", "包含: 映射符号", " >"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "description"):
                save_skill("daily-stock", value, "库存", "使用工具。")
        self.assertEqual(load_skill("daily-stock"), original)

    def test_path_is_restricted_to_a_single_safe_slug(self):
        for name in ("../outside", "../skills/daily-stock", "..\\outside", "daily/stock", "CON", "con", "a--b"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "名称"):
                save_skill(name, "描述", "标题", "正文")
        self.assertFalse(self.root.exists())

    def test_malformed_files_explain_the_field_problem(self):
        directory = self.root / "daily-stock"
        directory.mkdir(parents=True)
        path = directory / "SKILL.md"
        sample = "---\nname: daily-stock\ndescription: 描述\ntool: inventory_total\nheading: 标题\n---\n正文\n"
        for changes, expected in (
            (("inventory_total", "open_baidu"), "inventory_total"),
            (("name: daily-stock", "name: other-skill"), "目录"),
            (("heading: 标题", "heading: 标题\nheading: 重复"), "重复"),
            (("heading: 标题", "unexpected: 内容"), "unexpected"),
            (("正文\n", ""), "正文"),
        ):
            with self.subTest(changes=changes):
                path.write_text(sample.replace(*changes), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, expected):
                    load_skill("daily-stock")
                with self.assertRaisesRegex(ValueError, "daily-stock"):
                    list_skills()

    def test_oversized_files_and_unknown_skills_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            load_skill("missing")
        directory = self.root / "daily-stock"
        directory.mkdir(parents=True)
        (directory / "SKILL.md").write_bytes(b"x" * 20_000)
        with self.assertRaisesRegex(ValueError, "大小"):
            load_skill("daily-stock")

    def test_symlink_does_not_allow_read_or_replacement_of_outside_file(self):
        directory = self.root / "daily-stock"
        directory.mkdir(parents=True)
        outside = self.workspace / "outside.md"
        outside.write_text("keep me", encoding="utf-8")
        try:
            (directory / "SKILL.md").symlink_to(outside)
        except OSError as error:
            self.skipTest(f"symlink permission unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "链接"):
            load_skill("daily-stock")
        with self.assertRaisesRegex(ValueError, "链接"):
            save_skill("daily-stock", "描述", "标题", "正文")
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")

    def test_hardlink_does_not_allow_read_or_replacement_of_outside_file(self):
        directory = self.root / "daily-stock"
        directory.mkdir(parents=True)
        outside = self.workspace / "outside.md"
        outside.write_text("keep me", encoding="utf-8")
        (directory / "SKILL.md").hardlink_to(outside)
        with self.assertRaisesRegex(ValueError, "硬链接"):
            load_skill("daily-stock")
        with self.assertRaisesRegex(ValueError, "硬链接"):
            save_skill("daily-stock", "描述", "标题", "正文")
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")

    def test_save_returns_the_same_instructions_it_persists(self):
        result = save_skill("daily-stock", "描述", "标题", "# 正文\r\n\r\n下一行")
        self.assertEqual(result, load_skill("daily-stock"))
        self.assertEqual(result.instructions, "# 正文\n\n下一行")

    def test_concurrent_edits_produce_a_complete_definition(self):
        def edit(number):
            return save_skill("daily-stock", f"版本 {number}", f"标题 {number}", f"正文 {number}")

        with ThreadPoolExecutor(max_workers=8) as workers:
            saved = list(workers.map(edit, range(8)))
        self.assertIn(load_skill("daily-stock"), saved)
        self.assertEqual([path.name for path in (self.root / "daily-stock").iterdir()], ["SKILL.md"])
