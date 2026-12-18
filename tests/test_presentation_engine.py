import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pptx.util import Inches

from pptx import Presentation

from presentation_engine import (build_presentation, _quality_preflight, _taste_art_direction,
                                 _fit_font_size, _validate_exported_presentation,
                                 _verify_slide_references, _validate_claim_evidence,
                                 _is_medical_topic)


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

    def test_four_to_six_card_grids_have_no_text_overlap(self):
        for count in (4, 5, 6):
            with self.subTest(card_count=count):
                slides = [{
                    "heading": f"Клинические проявления: {count} групп",
                    "type": "cards",
                    "columns": [
                        {
                            "title": f"Группа {index + 1}",
                            "text": "Короткое пояснение клинической особенности и её значения для диагностики."
                        }
                        for index in range(count)
                    ],
                    "notes": f"Проверка сетки из {count} карточек.",
                }]
                with tempfile.TemporaryDirectory() as directory:
                    output, _ = build_presentation(
                        "Card overlap regression", slides,
                        design="clinical", output_dir=directory
                    )
                    report = _validate_exported_presentation(output, slides)
                self.assertEqual(report["text_overlap"], "passed")
                self.assertEqual(report["text_fit_estimate"], "passed")

    def test_long_six_step_algorithm_uses_wide_grid_without_word_splitting(self):
        slides = [{
            "heading": "Диагностический алгоритм",
            "type": "process",
            "steps": [
                "Анамнез и дневник мочеиспусканий",
                "Осмотр и оценка неврологического статуса",
                "Общий анализ мочи и бактериологическое исследование по показаниям",
                "УЗИ почек и мочевого пузыря с определением остаточной мочи",
                "Урофлоуметрия с оценкой кривой мочеиспускания",
                "Уродинамическое исследование по клиническим показаниям",
            ],
            "notes": "Проверка шестишаговой диагностической схемы.",
        }]
        with tempfile.TemporaryDirectory() as directory:
            output, _ = build_presentation(
                "Проверка алгоритма", slides, design="clinical", output_dir=directory
            )
            deck = Presentation(str(output))
        slide = deck.slides[1]
        step_shapes = [
            shape for shape in slide.shapes
            if getattr(shape, "has_text_frame", False)
            and "дневник мочеиспусканий" in (shape.text or "")
        ]
        self.assertEqual(len(step_shapes), 1)
        self.assertGreater(step_shapes[0].width, Inches(4.5))

    def test_closing_extracts_visible_takeaways_from_speaker_notes(self):
        notes = (
            "Итоги: нейрогенная дисфункция отражает нарушение нервной регуляции нижних мочевых путей. "
            "Ранняя диагностика направлена на защиту верхних мочевых путей. "
            "Подчеркнуть междисциплинарный характер помощи детям."
        )
        slides = [{
            "heading": "Заключение",
            "type": "closing",
            "notes": notes,
        }]
        with tempfile.TemporaryDirectory() as directory:
            output, _ = build_presentation(
                "Проверка заключения", slides, design="clinical", output_dir=directory
            )
            deck = Presentation(str(output))
        visible_text = "\\n".join(
            shape.text for shape in deck.slides[1].shapes
            if getattr(shape, "has_text_frame", False)
        )
        self.assertIn("нейрогенная дисфункция отражает", visible_text)
        self.assertIn("Ранняя диагностика направлена", visible_text)
        self.assertIn("междисциплинарный характер помощи", visible_text)

    def test_medical_claims_require_full_text_evidence_records(self):
        slides = [{
            "heading": "Патофизиология",
            "type": "bullets",
            "bullets": ["Ключевой клинический тезис."],
        }]
        self.assertTrue(_is_medical_topic("Нейрогенная дисфункция мочевого пузыря у детей", slides, "academic"))
        with self.assertRaisesRegex(ValueError, "отсутствует claim_evidence"):
            _validate_claim_evidence(slides, medical=True)

    def test_medical_claim_evidence_requires_full_text_and_locator(self):
        slides = [{
            "heading": "Патофизиология",
            "type": "bullets",
            "bullets": ["Ключевой клинический тезис."],
            "claim_evidence": [{
                "claim": "Ключевой клинический тезис.",
                "source": "Guideline, DOI: 10.1000/example",
                "location": "Раздел 4.2, таблица 3",
                "supporting_passage": "Подробный пересказ соответствующего фрагмента полного текста источника.",
                "source_access": "guideline_full_text",
                "status": "supports",
            }],
        }]
        report = _validate_claim_evidence(slides, medical=True)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["claims_checked"], 1)

    def test_six_long_references_render_in_two_columns(self):
        slides = [{
            "heading": "References",
            "type": "references",
            "references": [
                f"Author {i}. A detailed clinical review of pediatric lower urinary tract dysfunction. Journal of Pediatric Urology. 2026. https://doi.org/10.1000/example-{i}"
                for i in range(1, 7)
            ],
            "notes": "Bibliography layout smoke test.",
        }]
        with tempfile.TemporaryDirectory() as directory:
            output, _ = build_presentation(
                "Bibliography layout", slides, design="academic", output_dir=directory
            )
            deck = Presentation(str(output))
        ref_texts = [
            shape.text for shape in deck.slides[1].shapes
            if getattr(shape, "has_text_frame", False) and "A detailed clinical review" in (shape.text or "")
        ]
        self.assertEqual(len(ref_texts), 6)

    def test_export_validation_detects_unbreakable_table_cell(self):
        slides = [{
            "heading": "Wide but unbreakable table cell",
            "type": "table",
            "headers": ["A", "B", "C", "D", "E", "F", "G"],
            "rows": [[
                "сверхдлинноесложноесоставноесловобезпереноса" * 2,
                "B", "C", "D", "E", "F", "G",
            ]],
            "notes": "This intentionally invalid cell tests the post-export text-fit check.",
        }]
        with tempfile.TemporaryDirectory() as directory:
            output, _ = build_presentation(
                "Table overflow test", slides, design="clinical", output_dir=directory
            )
            with self.assertRaisesRegex(ValueError, "переполнение ячейки таблицы"):
                _validate_exported_presentation(output, slides)

    def test_font_fit_rejects_unbreakable_long_word(self):
        with self.assertRaisesRegex(ValueError, "не помещается"):
            _fit_font_size(
                "сверхдлинноесложноесоставноесловобезпереноса",
                1.0, 0.8, 13, 0.06,
            )

    def test_doi_verification_adds_canonical_reference_slide(self):
        metadata = {
            "doi": "10.1000/example",
            "title": "A verified example article",
            "authors": [{"family": "Mosiello", "given": "Sofia"}],
            "family_names": ["Mosiello"],
            "journal": "Journal of Verified Examples",
            "year": 2026,
            "type": "journal-article",
            "url": "https://doi.org/10.1000/example",
        }
        slides = [{
            "heading": "Evidence",
            "type": "bullets",
            "bullets": ["A carefully qualified finding."],
            "source": "Mosiello et al., Journal of Verified Examples, 2026. DOI: 10.1000/example",
        }]
        with patch("presentation_engine._crossref_work", return_value=metadata):
            report = _verify_slide_references(slides)
        self.assertEqual(report["doi_checked"], 1)
        self.assertEqual(slides[-1]["type"], "references")
        self.assertIn("A verified example article", slides[-1]["references"][0])

    def test_doi_verification_rejects_author_mismatch(self):
        metadata = {
            "doi": "10.1000/example",
            "title": "A verified example article",
            "authors": [{"family": "Smith", "given": "Alex"}],
            "family_names": ["Smith"],
            "journal": "Journal of Verified Examples",
            "year": 2026,
            "type": "journal-article",
            "url": "https://doi.org/10.1000/example",
        }
        slides = [{
            "heading": "Evidence",
            "type": "bullets",
            "bullets": ["A claim."],
            "source": "Mosiello et al., Journal of Verified Examples, 2026. DOI: 10.1000/example",
        }]
        with patch("presentation_engine._crossref_work", return_value=metadata):
            with self.assertRaisesRegex(ValueError, "Библиографическое несоответствие"):
                _verify_slide_references(slides)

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
