import unittest

from find_skills_engine import _install_command, _skills_url, register_skills_tools


class _FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(function):
            self.tools[function.__name__] = function
            return function
        return decorator


class FindSkillsTests(unittest.TestCase):
    def test_builds_install_command_from_skills_sh_detail_url(self):
        url = "https://skills.sh/vercel-labs/skills/find-skills"
        self.assertEqual(
            _install_command(url),
            "npx skills add vercel-labs/skills --skill find-skills",
        )

    def test_rejects_non_skills_sh_urls(self):
        self.assertFalse(_skills_url("https://example.com/owner/repo/skill"))
        self.assertEqual(_install_command("https://example.com/owner/repo/skill"), "")

    def test_rejects_incomplete_directory_url(self):
        self.assertEqual(_install_command("https://skills.sh/vercel-labs/skills"), "")

    def test_registers_discovery_and_guide_tools(self):
        mcp = _FakeMCP()
        register_skills_tools(mcp)
        self.assertIn("find_skills", mcp.tools)
        self.assertIn("find_skills_guide", mcp.tools)
        self.assertIn("explicit approval", mcp.tools["find_skills_guide"]().lower())


if __name__ == "__main__":
    unittest.main()
