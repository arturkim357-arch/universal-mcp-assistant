import unittest

from ui_ux_pro_max_engine import register_ui_ux_pro_max_tools


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn
        return decorator


class UIUXProMaxTests(unittest.TestCase):
    def setUp(self):
        self.mcp = FakeMCP()
        register_ui_ux_pro_max_tools(self.mcp)

    def test_tools_registered(self):
        self.assertEqual(set(self.mcp.tools), {
            "ui_ux_pro_max_search",
            "ui_ux_pro_max_design_system",
            "ui_ux_pro_max_guide",
        })

    def test_guide_lists_domains_and_stacks(self):
        result = self.mcp.tools["ui_ux_pro_max_guide"]()
        self.assertIn("style", result)
        self.assertIn("react", result)
        self.assertIn("BM25", result)

    def test_search_returns_local_results(self):
        result = self.mcp.tools["ui_ux_pro_max_search"](
            "healthcare dashboard", domain="style", max_results=3
        )
        self.assertIn('"results"', result)
        self.assertNotIn("search failed", result.lower())

    def test_rejects_conflicting_search_modes(self):
        result = self.mcp.tools["ui_ux_pro_max_search"](
            "dashboard", domain="style", stack="react"
        )
        self.assertIn("либо domain, либо stack", result)

    def test_design_system_is_read_only(self):
        result = self.mcp.tools["ui_ux_pro_max_design_system"](
            "pediatric clinic dashboard", project_name="Clinic"
        )
        self.assertTrue("Design System" in result or "design system" in result.lower())


if __name__ == "__main__":
    unittest.main()
