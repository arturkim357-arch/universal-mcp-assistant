import unittest
from unittest.mock import patch

from healthcare_public_data_engine import (
    _clean, _limit, _render, register_healthcare_tools,
)


class _FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(function):
            self.tools[function.__name__] = function
            return function
        return decorator


class HealthcarePublicDataTests(unittest.TestCase):
    def test_query_validation(self):
        with self.assertRaises(ValueError):
            _clean(" ")
        with self.assertRaises(ValueError):
            _clean("x" * 251)
        self.assertEqual(_clean(" PubMed "), "PubMed")

    def test_limits_are_bounded(self):
        self.assertEqual(_limit(0), 1)
        self.assertEqual(_limit(100), 10)

    def test_json_response_contains_source_and_limitations(self):
        result = _render("PubMed", "spina bifida", [{"pmid": "1"}])
        self.assertIn('"source": "PubMed"', result)
        self.assertIn('"pmid": "1"', result)
        self.assertIn("клинической рекомендацией", result)

    def test_registers_all_public_data_tools(self):
        mcp = _FakeMCP()
        register_healthcare_tools(mcp)
        expected = {
            "healthcare_pubmed_search", "healthcare_trials_search",
            "healthcare_drug_lookup", "healthcare_fda_search",
            "healthcare_cms_coverage_search", "healthcare_cms_open_data_search",
            "healthcare_care_compare_search", "healthcare_npi_lookup",
            "healthcare_public_data_guide",
        }
        self.assertEqual(set(mcp.tools), expected)

    @patch("healthcare_public_data_engine._get_json")
    def test_pubmed_search_returns_pmids_and_source_links(self, get_json):
        get_json.side_effect = [
            {"esearchresult": {"idlist": ["12345"]}},
            {"result": {"12345": {
                "title": "Test article", "pubdate": "2025",
                "fulljournalname": "Test Journal", "authors": [{"name": "A Author"}],
            }}},
        ]
        mcp = _FakeMCP()
        register_healthcare_tools(mcp)
        output = mcp.tools["healthcare_pubmed_search"]("test")
        self.assertIn("12345", output)
        self.assertIn("https://pubmed.ncbi.nlm.nih.gov/12345/", output)
        self.assertEqual(get_json.call_count, 2)


if __name__ == "__main__":
    unittest.main()
