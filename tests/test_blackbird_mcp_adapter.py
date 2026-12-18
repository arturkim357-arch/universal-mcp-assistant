import os
import unittest
from unittest.mock import patch

import blackbird_mcp_adapter as adapter


class BlackbirdAdapterTests(unittest.TestCase):
    def test_unconfigured_command_returns_setup_hint(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIn("BLACKBIRD_COMMAND", adapter._run("--username", "sample"))

    def test_rejects_empty_and_control_characters(self):
        self.assertIn("Укажите значение", adapter._run("--username", "  "))
        self.assertIn("управляющие символы", adapter._run("--username", "abc\n--email"))

    def test_command_is_split_without_shell(self):
        with patch.dict(os.environ, {"BLACKBIRD_COMMAND": "/usr/bin/python /opt/blackbird/blackbird.py"}):
            self.assertEqual(adapter._command(), ["/usr/bin/python", "/opt/blackbird/blackbird.py"])


if __name__ == "__main__":
    unittest.main()
