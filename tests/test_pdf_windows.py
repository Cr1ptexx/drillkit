"""Regression: Streamlit's Windows selector policy must not break Chromium."""
import asyncio
import sys
import unittest

from drillkit.pdf_generator import create_pdf
from test_workflow import sample_package


@unittest.skipUnless(sys.platform == "win32", "Windows event-loop regression")
class WindowsPDFTests(unittest.TestCase):
    def test_impossible_fixed_count_fails_instead_of_adding_pages(self):
        from drillkit.models import WorksheetScope
        scope = WorksheetScope(versions=1, pages_per_version=1, answer_lines=6,
            sections=[dict(kind='short_answers', count=8, title='Explain')])
        data = dict(summary='Writing practice', scope=scope.model_dump(), worksheets=[dict(
            version=1, fill_in_the_blanks=[], multiple_choices=[], true_false=[],
            short_answers=[dict(q=f'Task {i}: ' + 'Explain this long sentence in your own words. ' * 10,
                                a='Model answer.') for i in range(8)])])
        with self.assertRaisesRegex(ValueError, '1 หน้าที่กำหนด'):
            create_pdf(data)

    def test_custom_scope_fonts_and_empty_sections(self):
        from test_scope_fonts import custom_package
        from drillkit.theme_styles import DEFAULT_THEME
        files = create_pdf(custom_package(), dict(DEFAULT_THEME, heading_font="Georgia", body_font="Comic Sans MS"))
        self.assertEqual(len(files), 4)
        self.assertTrue(all(file["data"].startswith(b"%PDF-") for file in files))

    def test_real_pdf_under_streamlit_selector_policy(self):
        original = asyncio.get_event_loop_policy()
        selector_policy = asyncio.WindowsSelectorEventLoopPolicy()
        asyncio.set_event_loop_policy(selector_policy)
        try:
            files = create_pdf(sample_package())
            self.assertEqual(len(files), 10)
            self.assertEqual(len({f["filename"] for f in files}), 10)
            self.assertTrue(all(f["data"].startswith(b"%PDF-") for f in files))
            self.assertIs(asyncio.get_event_loop_policy(), selector_policy)
        finally:
            asyncio.set_event_loop_policy(original)


if __name__ == "__main__":
    unittest.main()
