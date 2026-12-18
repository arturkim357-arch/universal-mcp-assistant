import json
import unittest

from impeccable_engine import audit_slides, _parse_slides


class ImpeccableDesignTests(unittest.TestCase):
    def test_detects_dense_slide_and_repeated_layouts(self):
        slides = [
            {"type": "bullets", "heading": "Dense", "bullets": [str(i) for i in range(8)]},
            {"type": "bullets", "heading": "Second"},
            {"type": "bullets", "heading": "Third"},
            {"type": "bullets", "heading": "Fourth"},
            {"type": "bullets", "heading": "Fifth"},
        ]
        report = audit_slides(slides, "clinical")
        codes = {item["code"] for item in report["findings"]}
        self.assertIn("dense_bullets", codes)
        self.assertIn("layout_repetition", codes)

    def test_rejects_non_array_json(self):
        with self.assertRaises(ValueError):
            _parse_slides('{"heading":"not an array"}')

    def test_detects_long_process_that_will_use_adaptive_grid(self):
        report = audit_slides([{
            "type": "process",
            "heading": "Diagnostic pathway",
            "steps": [
                "Anamnesis and voiding diary",
                "Neurological assessment",
                "Urinalysis and culture when indicated",
                "Renal and bladder ultrasound with post-void residual",
                "Uroflowmetry",
                "Urodynamics according to risk",
            ],
        }], "clinical")
        codes = {item["code"] for item in report["findings"]}
        self.assertIn("adaptive_process_grid", codes)

    def test_flags_closing_without_visible_or_speaker_content(self):
        report = audit_slides([{
            "type": "closing",
            "heading": "Conclusion",
        }], "clinical")
        self.assertIn("empty_closing", {item["code"] for item in report["findings"]})

    def test_flags_more_than_six_cards_without_silently_truncating(self):
        report = audit_slides([{
            "type": "cards",
            "heading": "Too many cards",
            "columns": [{"title": str(i), "text": "content"} for i in range(7)],
        }], "clinical")
        self.assertIn("too_many_cards", {item["code"] for item in report["findings"]})

    def test_reports_table_shape_mismatch(self):
        report = audit_slides([{
            "type": "table", "heading": "Bad table",
            "headers": ["A", "B"], "rows": [["only one"]],
        }])
        self.assertIn("table_shape_mismatch", {x["code"] for x in report["findings"]})


if __name__ == "__main__":
    unittest.main()
