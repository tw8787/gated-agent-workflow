"""The documents say what the code does, where that can be checked."""

import glob
import os
import re
import unittest

import harness

from workflow import VERSION, cli
from workflow.adapters.base import BaseAdapter
from workflow.core import layout, rules, settings
from workflow.reporting import events, requests

OLD_WORDS = r"critic|kanban|grill|open calls?|task loop|state\.md|scripts/|NEEDS_INTERVENTION|TASK_DONE"


def read(path):
    with open(os.path.join(harness.KIT, path), encoding="utf-8") as handle:
        return handle.read()


def paths(*patterns):
    found = (name for one in patterns for name in glob.glob(one, root_dir=harness.KIT, recursive=True))
    return sorted(name.replace("\\", "/") for name in found)


def anchor(heading):
    """The anchor GitHub gives a heading."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")


class LinkTest(unittest.TestCase):
    def test_every_link_leads_to_a_file_and_a_heading(self):
        for path in paths("*.md", "docs/**/*.md", "examples/**/*.md"):
            text = re.sub(r"```.*?```", "", read(path), flags=re.DOTALL)
            for target in re.findall(r"\]\(([^)\s]+)\)", text):
                if target.startswith("http"):
                    continue
                file, _, heading = target.partition("#")
                there = os.path.normpath(os.path.join(os.path.dirname(path), file)) if file else path
                with self.subTest(path=path, link=target):
                    self.assertTrue(os.path.exists(os.path.join(harness.KIT, there)))
                    if heading:
                        self.assertIn(heading, [anchor(one) for one in re.findall(r"(?m)^#+ (.*)$", read(there))])


class ContentTest(unittest.TestCase):
    def test_the_changelog_has_the_version(self):
        self.assertRegex(read("CHANGELOG.md"), rf"(?m)^## \[{re.escape(VERSION)}\] - \d{{4}}-\d{{2}}-\d{{2}}$")

    def test_every_setting_is_documented_with_its_default(self):
        text = read("docs/configuration.md")
        for name, default in settings.KNOWN.items():
            row = re.sub(r"^reviews\.\w+\.", "reviews.<kind>.", name)
            shown = str(default).lower() if isinstance(default, bool) else default
            with self.subTest(name):
                self.assertIn(f"| `{row}` | `{shown}` |", text)

    def test_every_event_and_request_is_documented(self):
        text = read("docs/status-api.md")
        for name in (*events.TYPES, *requests.KINDS):
            self.assertIn(f"| `{name}` |", text)

    def test_every_command_a_text_names_exists(self):
        known = next(action for action in cli.parser()._actions if action.dest == "command").choices
        for path in paths("README.md", "docs/*.md", "skills/**/*.md", "workflow/*.md", ".claude/skills/*/*.md"):
            for name in re.findall(r"python (?:\.claude/)?workflow ([a-z-]+)", read(path)):
                with self.subTest(path=path, command=name):
                    self.assertIn(name, known)

    def test_every_option_a_text_names_exists(self):
        commands = next(action for action in cli.parser()._actions if action.dest == "command").choices
        named = "|".join(sorted(commands, key=len, reverse=True))
        pattern = rf"(?:python (?:\.claude/)?workflow |`)({named})((?: [^`\n]*)?)(?:`|$)"
        seen = 0
        for path in paths(
            "README.md", "CLAUDE.md", "docs/*.md", "skills/**/*.md", "workflow/*.md", ".claude/skills/*/*.md"
        ):
            for name, rest in re.findall(pattern, read(path), re.MULTILINE):
                known = {option for action in commands[name]._actions for option in action.option_strings}
                for option in re.findall(r"(?<!\S)--?[a-z][a-z-]*", re.sub(r'"[^"]*"', "", rest)):
                    seen += 1
                    with self.subTest(path=path, command=name):
                        self.assertIn(option, known)
        self.assertGreater(seen, 20)

    def test_every_stage_a_text_moves_to_exists(self):
        for path in paths("docs/*.md", "skills/**/*.md", "workflow/*.md"):
            for stage in re.findall(r'stage --to "([^"<]+)"', read(path)):
                with self.subTest(path=path, stage=stage):
                    self.assertIn(stage, rules.load()["stages"])

    def test_every_skill_a_text_names_exists(self):
        skills = {*os.listdir(os.path.join(harness.KIT, "skills")), "setup-workflow"}
        for path in paths("README.md", "docs/*.md", "skills/**/*.md", "workflow/*.md"):
            for name in re.findall(r"`/([a-z]+-[a-z-]+)", read(path)):
                with self.subTest(path=path, skill=name):
                    self.assertIn(name, skills)

    def test_the_adapter_guide_names_what_an_adapter_must_answer(self):
        text = read("docs/configuration.md")
        for name in ("missing", "suite_command", "lint", "is_test_file"):
            self.assertIn(f"| `{name}(", text)
        for name in ("functions", "sidecar_source", "variants", "prepare", "leftovers"):
            self.assertIn(f"`{name}()`", text)
            self.assertTrue(callable(getattr(BaseAdapter, name)))

    def test_every_place_and_branch_is_documented_with_its_default(self):
        text = read("docs/configuration.md")
        for name, default in (*layout.DOCUMENTS.items(), *layout.BRANCHES.items()):
            self.assertIn(f"| `{name}` | `{default}` |", text)

    def test_one_word_is_used_for_each_thing(self):
        for path in paths("README.md", "docs/*.md", "skills/**/*.md", "workflow/**/*.md", "workflow/**/*.py"):
            with self.subTest(path):
                self.assertNotRegex(read(path), rf"(?i)\b({OLD_WORDS})\b")


if __name__ == "__main__":
    unittest.main()
