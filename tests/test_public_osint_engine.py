import unittest

from public_osint_engine import register_public_osint_tools


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn
        return decorator


class PublicOsintTests(unittest.TestCase):
    def setUp(self):
        self.mcp = FakeMCP()
        register_public_osint_tools(self.mcp)

    def test_tools_registered(self):
        self.assertEqual(
            set(self.mcp.tools),
            {
                "osint_public_username_search",
                "osint_public_email_search",
                "osint_public_phone_search",
                "osint_domain_recon",
                "osint_domain_public_artifacts",
                "osint_domain_security_files",
                "public_osint_guide",
            },
        )

    def test_invalid_username_rejected_before_search(self):
        result = self.mcp.tools["osint_public_username_search"]("bad username")
        self.assertIn("Некорректный никнейм", result)

    def test_invalid_email_rejected_before_search(self):
        result = self.mcp.tools["osint_public_email_search"]("not-an-email")
        self.assertIn("корректный email", result)

    def test_invalid_phone_rejected_before_search(self):
        result = self.mcp.tools["osint_public_phone_search"]("abc")
        self.assertIn("Некорректный формат телефона", result)

    def test_invalid_domain_rejected_before_network(self):
        result = self.mcp.tools["osint_domain_recon"]("localhost")
        self.assertIn("корректное доменное имя", result)

    def test_guide_discloses_limits_and_sources(self):
        result = self.mcp.tools["public_osint_guide"]()
        self.assertIn("не гарантирует полноту", result)
        self.assertIn("не доказывают личность", result)
        self.assertIn("crt.sh", result)
        self.assertIn("Wayback Machine", result)


if __name__ == "__main__":
    unittest.main()
