import tempfile
import unittest
from pathlib import Path

from pptx import Presentation

from presentation_engine import (build_presentation, _quality_preflight, _taste_art_direction,
                                 _fit_font_size, _validate_exported_presentation)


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

    def test_text_fit_keeps_readable_size_or_fails_explicitly(self):
        fitted = _fit_font_size("Неврологический контроль", 2.0, 0.8, 13, 0.06)
        self.assertGreaterEqual(fitted, 11)
        with self.assertRaisesRegex(ValueError, "не помещается"):
            _fit_font_size("Слишком длинный текст " * 20, 1.0, 0.25, 13, 0.06)

    def test_export_validation_reopens_pptx_and_verifies_notes(self):
        slides = [{
            "heading": "Notes verification",
            "type": "statement",
            "notes": "Проверяемые заметки докладчика для контрольного слайда."
        }]
        with tempfile.TemporaryDirectory() as directory:
            output, _ = build_presentation(
                "Export validation", slides, design="clinical", output_dir=directory
            )
            report = _validate_exported_presentation(output, slides)
        self.assertEqual(report["slides"], 2)
        self.assertEqual(report["speaker_notes_verified"], 1)
        self.assertEqual(report["geometry"], "passed")
        self.assertEqual(report["package_reopen"], "passed")

    def test_rejects_non_finite_chart_values(self):
        slides = [{
            "heading": "Invalid numeric chart",
            "type": "chart",
            "chart": {
                "chart_type": "line",
                "categories": ["A"],
                "series": [{"name": "Series", "values": [float("nan")]}],
            },
        }]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "NaN и бесконечность запрещены"):
                build_presentation(
                    "Invalid chart values", slides, design="clinical", output_dir=directory
                )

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
