"""检查 skill 的格式：frontmatter、目录名、相对链接、插件清单。"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]


class Repo(unittest.TestCase):
    def test_frontmatter(self):
        skills = sorted(ROOT.glob("skills/*/SKILL.md"))
        self.assertEqual(len(skills), 1)
        for f in skills:
            m = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", f.read_text(encoding="utf-8"))
            self.assertTrue(m, f)
            self.assertEqual(m[1], f.parent.name)
            self.assertRegex(m[1], r"^[a-z0-9-]{1,64}$")
            self.assertLessEqual(len(m[2]), 1024)
            body = f.read_text(encoding="utf-8")
            for part in ("references", "scripts"):
                for used in (f.parent / part).glob("*.*"):
                    self.assertIn(used.name, body + "".join(r.read_text(encoding="utf-8") for r in f.parent.glob("references/*.md")), f"{used.name} 没有被引用")
            self.assertNotIn(": ", m[2], f"{f}: 描述里的“冒号加空格”会破坏 YAML")

    def test_relative_links(self):
        for f in ROOT.rglob("*.md"):
            for link in re.findall(r"\]\((?!https?:|#|mailto:)([^)#]+)", f.read_text(encoding="utf-8")):
                self.assertTrue((f.parent / link).exists(), f"{f.relative_to(ROOT)} -> {link}")

    def test_site(self):
        """网站引用的本地文件和仓库文件都存在，按钮复制的 prompt 与 README 一致。"""
        for page, readme in (("site/index.html", "README.md"), ("site/en/index.html", "README.en.md")):
            f = ROOT / page
            html = f.read_text(encoding="utf-8")
            for link in re.findall(r'(?:src|srcset|href)="(?!https?:|#)([^"#]+)', html):
                self.assertTrue((f.parent / link).exists(), f"{page} -> {link}")
            for path in re.findall(r"paper-lie-detector/(?:blob|tree)/main/([^\"#]+)", html):
                self.assertTrue((ROOT / path).exists(), f"{page} -> {path}")
            for anchor in re.findall(r'href="#([^"]+)"', html):
                self.assertIn(f'id="{anchor}"', html)
            json.loads(re.search(r'id="text">(.*?)</script>', html, re.S)[1])
            prompt = re.search(r'id="prompt">(.*?)</div>', html, re.S)[1].strip()
            self.assertIn(prompt, (ROOT / readme).read_text(encoding="utf-8"))

    def test_plugin_manifests(self):
        plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], market["plugins"][0]["name"])


if __name__ == "__main__":
    unittest.main()
