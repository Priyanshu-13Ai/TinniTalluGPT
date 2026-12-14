"""Automated tests for the centralized AI response sanitizer."""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.response_sanitizer import sanitize_ai_response


class TestResponseSanitizer(unittest.TestCase):
    def test_1_br_tag(self):
        self.assertEqual(sanitize_ai_response("Coagulation<br>Flocculation"), "Coagulation\n\nFlocculation")

    def test_2_br_self_closing(self):
        self.assertEqual(sanitize_ai_response("Coagulation<br/>Flocculation"), "Coagulation\n\nFlocculation")

    def test_3_br_self_closing_spaced(self):
        self.assertEqual(sanitize_ai_response("Coagulation<br />Flocculation"), "Coagulation\n\nFlocculation")

    def test_4_escaped_backslash_br(self):
        self.assertEqual(sanitize_ai_response(r"Coagulation \<br> Flocculation"), "Coagulation\n\nFlocculation")

    def test_5_html_entity_br(self):
        self.assertEqual(sanitize_ai_response("Coagulation &lt;br&gt; Flocculation"), "Coagulation\n\nFlocculation")

    def test_6_normal_markdown(self):
        md = "**Coagulation**\n\n- Coagulant\n- pH\n- Temperature"
        self.assertEqual(sanitize_ai_response(md), md)

    def test_7_normal_paragraph(self):
        p = "Coagulation is the process of destabilizing colloidal particles."
        self.assertEqual(sanitize_ai_response(p), p)

    def test_8_code_block_preserved(self):
        code = '```python\nprint("hello")\n```'
        self.assertEqual(sanitize_ai_response(code), code)

    def test_9_url_preserved(self):
        url = "https://example.com"
        self.assertEqual(sanitize_ai_response(url), url)

    def test_10_math_preserved(self):
        math_text = "Al³⁺, Fe³⁺, pH 6–7, x < 5 and y > 2"
        self.assertEqual(sanitize_ai_response(math_text), math_text)

    def test_table_br_cleaned_without_breaking_row(self):
        table = "| Process | Steps |\n|---|---|\n| Coagulation | 1. Coagulant dissolves \\<br>2. Ions neutralize |"
        cleaned = sanitize_ai_response(table)
        self.assertNotIn("<br", cleaned.lower())
        self.assertIn("1. Coagulant dissolves; 2. Ions neutralize", cleaned)

    def test_xss_and_raw_html_removed(self):
        dirty = '<div>Hello</div><script>alert(1)</script><iframe src="x"></iframe><strong>World</strong>'
        cleaned = sanitize_ai_response(dirty)
        self.assertNotIn("<script", cleaned)
        self.assertNotIn("<iframe", cleaned)
        self.assertNotIn("<div", cleaned)
        self.assertIn("Hello", cleaned)
        self.assertIn("**World**", cleaned)

    def test_inline_source_citations_removed(self):
        dirty = "Career Objective\n\nMotivated engineer. (Source: Page 1)\n\nSkills: Python [Source: resume.pdf — Page 1]"
        cleaned = sanitize_ai_response(dirty)
        self.assertNotIn("Source: Page", cleaned)
        self.assertNotIn("[Source:", cleaned)
        self.assertIn("Motivated engineer.", cleaned)
        self.assertIn("Skills: Python", cleaned)


if __name__ == "__main__":
    unittest.main()
