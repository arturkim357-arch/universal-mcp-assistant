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

    def test_reports_table_shape_mismatch(self):
        report = audit_slides([{
            "type": "table", "heading": "Bad table",
            "headers": ["A", "B"], "rows": [["only one"]],
        }])
        self.assertIn("table_shape_mismatch", {x["code"] for x in report["findings"]})


if __name__ == "__main__":
    unittest.main()
