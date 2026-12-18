import unittest

from skills_catalog_engine import register_skill_catalog_tools


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn
        return decorator


class SkillCatalogTests(unittest.TestCase):
    def setUp(self):
        self.mcp = FakeMCP()
        register_skill_catalog_tools(self.mcp)

    def test_tools_registered(self):
        self.assertEqual(set(self.mcp.tools), {
            "list_installed_agent_skills",
            "read_installed_agent_skill",
        })

    def test_lists_five_skills(self):
        result = self.mcp.tools["list_installed_agent_skills"]()
        for name in ("frontend-slides", "ui-ux-pro-max", "impeccable", "humanizer", "pptx"):
            self.assertIn(name, result)

    def test_reads_pptx_skill(self):
        result = self.mcp.tools["read_installed_agent_skill"]("pptx")
        self.assertIn("PowerPoint authoring and review", result)
        self.assertIn("create_presentation", result)

    def test_reads_impeccable_reference(self):
        result = self.mcp.tools["read_installed_agent_skill"]("impeccable", "reference/audit.md")
        self.assertIn("Audit", result)

    def test_rejects_path_traversal(self):
        result = self.mcp.tools["read_installed_agent_skill"]("humanizer", "../server.py")
        self.assertIn("Недопустимый путь", result)


if __name__ == "__main__":
    unittest.main()
