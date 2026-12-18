import tempfile
import unittest
from pathlib import Path

from pptx import Presentation

from presentation_engine import build_presentation, _quality_preflight, _taste_art_direction


class PresentationEngineSmokeTests(unittest.TestCase):
    def test_builds_editable_deck_with_chart_table_and_notes(self):
        slides = [
            {
                "heading": "Three core ideas",
                "type": "cards",
                "columns": [
                    {"title": "Evidence", "text": "Use verified sources."},
                    {"title": "Structure", "text": "One idea per slide."},
                    {"title": "Design", "text": "Create visual rhythm."},
                ],
                "notes": "Speaker note for the first content slide.",
                "source": "Example source, 2026",
            },
            {
                "heading": "A simple trend",
                "type": "chart",
                "chart": {
                    "chart_type": "line",
                    "categories": ["2024", "2025", "2026"],
                    "series": [{"name": "Index", "values": [2, 4, 5]}],
                    "show_values": True,
                },
            },
            {
                "heading": "Comparison table",
                "type": "table",
                "headers": ["Method", "Strength"],
                "rows": [["A", "Fast"], ["B", "Flexible"]],
            },
            {
                "heading": "Four-part framework",
                "type": "matrix",
                "quadrants": [
                    {"title": "A", "text": "First"},
                    {"title": "B", "text": "Second"},
                    {"title": "C", "text": "Third"},
                    {"title": "D", "text": "Fourth"},
                ],
            },
            {"heading": "Conclusion", "type": "closing", "subtitle": "Questions"},
        ]

        with tempfile.TemporaryDirectory() as directory:
            output, theme = build_presentation(
                "Presentation engine smoke test",
                slides,
                design="tech",
                output_dir=directory,
            )
            self.assertTrue(Path(output).is_file())
            self.assertEqual(theme, "tech")
            deck = Presentation(str(output))
            self.assertEqual(len(deck.slides), 6)  # five content slides + cover
            self.assertTrue(deck.slides[1].has_notes_slide)
            self.assertTrue(any(shape.has_chart for shape in deck.slides[2].shapes))
            self.assertTrue(any(shape.has_table for shape in deck.slides[3].shapes))

    def test_rejects_more_than_sixty_content_slides(self):
        with self.assertRaises(ValueError):
            build_presentation(
                "Too many slides",
                [{"heading": "Slide", "type": "statement"}] * 61,
                output_dir=tempfile.gettempdir(),
            )

    def test_auto_theme_selects_medical_palette(self):
        slides = [{"heading": "Summary", "type": "statement"}]
        with tempfile.TemporaryDirectory() as directory:
            _, theme = build_presentation(
                "Детская урология: клинический обзор",
                slides,
                design="auto",
                output_dir=directory,
            )
        self.assertEqual(theme, "clinical")


    def test_quality_preflight_stops_on_invalid_chart_before_export(self):
        slides = [
            {"heading": "Broken chart", "type": "chart", "bullets": ["No chart data"]}
        ]
        with self.assertRaisesRegex(ValueError, "Проверка качества остановила экспорт"):
            _quality_preflight(slides, "clinical")

    def test_quality_preflight_reports_warnings_without_rewriting_content(self):
        slides = [
            {"heading": "Dense list", "type": "bullets",
             "bullets": ["a", "b", "c", "d", "e", "f", "g"]}
        ]
        report = _quality_preflight(slides, "clinical")
        self.assertGreater(report["summary"]["warnings"], 0)
        self.assertEqual(len(slides[0]["bullets"]), 7)

    def test_taste_art_direction_uses_medical_accuracy_rules(self):
        profile = _taste_art_direction("Детская урология", "clinical")
        self.assertIn("холод", profile["palette"])
        self.assertIn("клиническая точность", profile["accuracy"])


if __name__ == "__main__":
    unittest.main()
