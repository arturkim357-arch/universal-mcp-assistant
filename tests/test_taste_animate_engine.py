import unittest

from taste_animate_engine import register_animate_tools, register_taste_tools


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn
        return decorator


class TasteAnimateTests(unittest.TestCase):
    def setUp(self):
        self.mcp = FakeMCP()
        register_taste_tools(self.mcp)
        register_animate_tools(self.mcp)

    def test_registers_expected_tools(self):
        self.assertEqual(
            set(self.mcp.tools),
            {"taste_design_direction", "taste_design_critique", "animate_motion_plan"},
        )

    def test_taste_direction_validates_dials(self):
        result = self.mcp.tools["taste_design_direction"](
            "Medical conference presentation", medium="presentation", design_variance=11
        )
        self.assertIn("от 1 до 10", result)

    def test_taste_direction_returns_art_direction(self):
        result = self.mcp.tools["taste_design_direction"](
            "Pediatric urology lecture", medium="medical_visual", visual_density=4
        )
        self.assertIn("АРТ-ДИРЕКЦИЯ", result)
        self.assertIn("анатомическая", result.lower())

    def test_critique_discloses_limits(self):
        result = self.mcp.tools["taste_design_critique"]("A hero with cards")
        self.assertIn("не автоматический", result.lower())

    def test_animation_rejects_unnecessary_motion(self):
        result = self.mcp.tools["animate_motion_plan"](
            "command-menu", "keyboard shortcut", frequency="keyboard_or_100_daily"
        )
        self.assertIn("НЕ ДОБАВЛЯТЬ АНИМАЦИЮ", result)

    def test_animation_includes_accessibility_and_hover_gating(self):
        result = self.mcp.tools["animate_motion_plan"](
            "primary-button", "press feedback", frequency="occasional"
        )
        self.assertIn("prefers-reduced-motion", result)
        self.assertIn("(hover: hover)", result)
        self.assertIn("transform", result)


if __name__ == "__main__":
    unittest.main()
