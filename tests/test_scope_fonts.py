import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image
from drillkit.ai_processing import generate_worksheets_from_image
from drillkit.models import WorksheetScope, validate_package
from drillkit.pdf_generator import render_worksheet
from drillkit.theme_styles import DEFAULT_THEME, make_theme_prominent
from drillkit.worksheet_fonts import FONTS, font_css, font_preview, font_path


def custom_package():
    scope = WorksheetScope(grade="Grade 7", versions=2, sections=[
        {"kind": "true_false", "count": 3, "title": "Check the facts"},
        {"kind": "short_answers", "count": 2, "title": "Rewrite the sentence"},
    ], instructions="Use past tense. Rewrite the written tasks.", answer_lines=4)
    return {"summary": "Past tense practice", "scope": scope.model_dump(), "worksheets": [
        {"version": v, "fill_in_the_blanks": [], "multiple_choices": [],
         "true_false": [{"q": f"Statement {v}-{n} is about yesterday.", "answer": "True"} for n in range(3)],
         "short_answers": [{"q": f"Rewrite sentence {v}-{n} in past tense.", "a": "MODEL_ANSWER " + str(n)} for n in range(2)]}
        for v in (1, 2)]}


class ScopeFontTests(unittest.TestCase):
    def test_custom_scope_and_mismatch(self):
        data = custom_package()
        self.assertEqual(len(validate_package(data).worksheets), 2)
        data["worksheets"][0]["true_false"].pop()
        with self.assertRaises(ValueError):
            validate_package(data)

    def test_empty_and_excessive_scope(self):
        for values in [{"sections": []}, {"versions": 0}, {"versions": 11},
                       {"versions": 10, "sections": [{"kind": "true_false", "count": 50, "title": "Facts"}]}]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                WorksheetScope(**values)

    def test_page_target_validation_and_distribution(self):
        with self.assertRaises(ValueError):
            WorksheetScope(pages_per_version=31)
        scope = WorksheetScope(pages_per_version=6)
        from test_workflow import sample_package
        html = render_worksheet(sample_package()["worksheets"][0], "Practice", scope=scope)
        self.assertEqual(html.count('<article class="sheet"'), 6)

    def test_one_version_multiple_choice_only(self):
        from test_workflow import sample_package
        data = sample_package()
        data["worksheets"] = data["worksheets"][:1]
        data["worksheets"][0]["fill_in_the_blanks"] = []
        scope = WorksheetScope(versions=1, sections=[{"kind": "multiple_choices", "count": 15, "title": "Choose"}])
        package = validate_package(data, scope).model_dump()
        html = render_worksheet(package["worksheets"][0], package["summary"], scope=scope)
        self.assertNotIn("Fill in the blanks", html)
        self.assertIn("Part 1 · Choose", html)

    def test_render_grade_order_writing_lines_and_answer_separation(self):
        data = custom_package()
        theme = dict(DEFAULT_THEME, heading_font="Georgia", body_font="Comic Sans MS")
        html = render_worksheet(data["worksheets"][0], data["summary"], theme, scope=data["scope"])
        self.assertIn("Grade 7", html)
        self.assertNotIn("GRADE 4", html)
        self.assertLess(html.index("Check the facts"), html.index("Rewrite the sentence"))
        self.assertEqual(html.count('class="writing-line"'), 8)
        self.assertNotIn("MODEL_ANSWER", html)
        self.assertIn('font-family: "Comic Sans MS"', html)
        self.assertIn('font-family: "Georgia"', html)
        self.assertNotIn("VERSION", html)
        self.assertNotIn("Version ", html)
        answers = render_worksheet(data["worksheets"][0], data["summary"], theme, answers=True, scope=data["scope"])
        self.assertIn("MODEL_ANSWER", answers)
        self.assertNotIn("VERSION", answers)
        self.assertNotIn("Version ", answers)

    def test_generated_theme_gets_visible_css_and_reaches_renderer(self):
        from test_workflow import sample_package
        css = make_theme_prominent(".title { color: #be123c; }")
        theme = dict(DEFAULT_THEME, name="Rose", css=css)
        html = render_worksheet(sample_package()["worksheets"][0], "Practice", theme)
        self.assertIn(css, html)
        for selector in (".header", ".title", ".section-title", ".question", ".number"):
            self.assertIn(selector, css)

    def test_scope_sent_to_ai_and_saved_in_draft(self):
        draft = custom_package()
        scope = draft.pop("scope")
        picture = io.BytesIO()
        Image.new("RGB", (20, 20)).save(picture, "PNG")
        with patch("drillkit.ai_processing._run_json", return_value=draft) as call:
            result = generate_worksheets_from_image(picture, scope)
        self.assertEqual(result["scope"], scope)
        self.assertIn('"versions": 2', call.call_args.args[0])
        self.assertIn("Use past tense", call.call_args.args[0])
        self.assertNotIn("All 150", call.call_args.args[0])

    def test_font_allowlist_and_real_preview(self):
        with self.assertRaises(ValueError):
            font_css({"body_font": '</style><script>alert(1)</script>'})
        for name in FONTS:
            if font_path(name):
                self.assertTrue(font_preview(name).startswith(b"\x89PNG"))

    def test_ui_scope_validation_and_font_invalidates_archive(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=20)
        app.number_input(key="scope_versions").set_value(2)
        app.text_input(key="scope_grade").set_value("Grade 7")
        app.multiselect(key="scope_kinds").set_value(["true_false", "short_answers"]).run()
        app.number_input(key="count_true_false").set_value(3)
        app.number_input(key="count_short_answers").set_value(2)
        app.text_area(key="editor").set_value(json.dumps(custom_package())).run()
        self.assertFalse(app.exception)
        self.assertFalse(app.button(key="create_pdf").disabled)
        with patch("drillkit.pdf_generator.create_pdf", return_value=[{"filename": "test.pdf", "data": b"PDF"}]):
            app.button(key="create_pdf").click().run()
        self.assertIsNotNone(app.session_state["archive"])
        app.selectbox(key="body_font").set_value("Comic Sans MS").run()
        self.assertIsNone(app.session_state["archive"])
        app.number_input(key="count_true_false").set_value(4).run()
        self.assertTrue(app.button(key="create_pdf").disabled)
        self.assertFalse(app.exception)
