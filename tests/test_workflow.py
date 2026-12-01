import copy
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from PIL import Image

from drillkit.ai_processing import GenerationError, _run_json, generate_worksheets_from_image, generate_theme
from drillkit.models import validate_package
from drillkit.pdf_generator import render_worksheet
from drillkit.theme_styles import DEFAULT_THEME, validate_css


def sample_package():
    return {
        "summary": "Practice subject-verb agreement and everyday English.",
        "worksheets": [{
            "version": v,
            "fill_in_the_blanks": [
                {"q": f"In story {v}, child {n} ___ to school every day.", "a": "walks"}
                for n in range(1, 16)
            ],
            "multiple_choices": [
                {"q": f"In lesson {v}, what does student {n} do after school?",
                 "options": ["Reads a book", "Read a book", "Reading a book", "To read a book"],
                 "answer": "A"}
                for n in range(1, 16)
            ],
        } for v in range(1, 6)],
    }


class ContractTests(unittest.TestCase):
    def test_valid_package(self):
        self.assertEqual(len(validate_package(sample_package()).worksheets), 5)

    def test_bad_counts_versions_duplicates_choices_and_blank(self):
        for mutation in ("count", "version", "duplicate", "choices", "answer", "blank"):
            with self.subTest(mutation=mutation):
                data = sample_package()
                ws = data["worksheets"][0]
                if mutation == "count":
                    ws["fill_in_the_blanks"].pop()
                elif mutation == "version":
                    ws["version"] = 2
                elif mutation == "duplicate":
                    data["worksheets"][1]["fill_in_the_blanks"][0]["q"] = ws["fill_in_the_blanks"][0]["q"].upper()
                elif mutation == "choices":
                    ws["multiple_choices"][0]["options"][1] = " reads a BOOK "
                elif mutation == "answer":
                    ws["multiple_choices"][0]["answer"] = "E"
                else:
                    ws["fill_in_the_blanks"][0]["q"] = "No blank here"
                with self.assertRaises(ValueError):
                    validate_package(data)

    def test_multiple_choice_stem_can_repeat_when_choices_differ(self):
        data = sample_package()
        first = data["worksheets"][0]["multiple_choices"][0]
        second = data["worksheets"][1]["multiple_choices"][0]
        first["q"] = second["q"] = "Which sentence is correct?"
        first["options"] = ["I need another cup.", "Others cup.", "Another cups.", "The others cup."]
        second["options"] = ["I need another orange.", "Others orange.", "Another oranges.", "The others orange."]
        validate_package(data)
        second["options"] = list(first["options"])
        with self.assertRaises(ValueError):
            validate_package(data)

    def test_css_rejects_external_or_structural_content(self):
        validate_css(DEFAULT_THEME["css"])
        validate_css(".header { background-image: linear-gradient(90deg, #fff, #eee); }")
        for css in ["@import 'https://example.com';", ".header{background-image:url(file:///secret)}",
                    ".question{display:none}", ".title{color:red!important}",
                    "body{color:red}", ".header{color:red}</style><script>evil()</script>",
                    ".header{background-image:image-set('https://example.com')}" ]:
            with self.subTest(css=css), self.assertRaises(ValueError):
                validate_css(css)

    def test_render_escapes_input_and_separates_answers(self):
        data = sample_package()
        ws = data["worksheets"][0]
        ws["fill_in_the_blanks"][0]["q"] = "<script>alert(1)</script> ___"
        ws["fill_in_the_blanks"][0]["a"] = "SECRET_ANSWER"
        html = render_worksheet(ws, data["summary"])
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("SECRET_ANSWER", html)
        self.assertEqual(html.count('<article class="sheet"'), 4)
        answer = render_worksheet(ws, data["summary"], answers=True)
        self.assertIn("SECRET_ANSWER", answer)
        self.assertEqual(answer.count('<article class="sheet"'), 1)


class AdapterTests(unittest.TestCase):
    @patch("drillkit.ai_processing.codex_executable", return_value="codex")
    def test_cli_sends_stdin_image_schema_and_cleans_temp(self, _):
        directories = []
        def run(command, **kwargs):
            directories.append(Path(kwargs["cwd"]))
            self.assertEqual(kwargs["input"], "Thai ไทย prompt")
            self.assertIn("read-only", command)
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", command)
            self.assertEqual(Path(command[command.index("--image") + 1]).read_bytes(), b"test")
            path = Path(command[command.index("--output-last-message") + 1])
            path.write_text('{"ok": true}', encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)
        with patch("drillkit.ai_processing.subprocess.run", side_effect=run):
            self.assertEqual(_run_json("Thai ไทย prompt", {"type": "object"}, b"test"), {"ok": True})
        self.assertFalse(directories[0].exists())

    @patch("drillkit.ai_processing.codex_executable", return_value="codex")
    def test_errors_do_not_leak_logs(self, _):
        with patch("drillkit.ai_processing.subprocess.run", return_value=subprocess.CompletedProcess([], 1, stderr="secret-key")):
            with self.assertRaises(GenerationError) as caught:
                _run_json("test", {})
            self.assertNotIn("secret-key", str(caught.exception))
        with patch("drillkit.ai_processing.subprocess.run", side_effect=subprocess.TimeoutExpired("codex", 600)):
            with self.assertRaises(GenerationError):
                _run_json("test", {})

    def test_image_attached_and_bad_generation_rejected(self):
        image = io.BytesIO()
        Image.new("RGB", (10, 10)).save(image, format="PNG")
        with patch("drillkit.ai_processing._run_json", return_value=sample_package()) as mock:
            self.assertEqual(len(generate_worksheets_from_image(image)["worksheets"]), 5)
            self.assertTrue(mock.call_args.args[2].startswith(b"\x89PNG"))
        with patch("drillkit.ai_processing._run_json", return_value={"summary": "Unreadable", "worksheets": []}):
            with self.assertRaises(GenerationError):
                generate_worksheets_from_image(image)
        incomplete = sample_package()
        incomplete["worksheets"][0]["fill_in_the_blanks"].pop()
        with patch("drillkit.ai_processing._run_json", return_value=incomplete):
            draft = generate_worksheets_from_image(image)
            self.assertEqual(len(draft["worksheets"][0]["fill_in_the_blanks"]), 14)
            with self.assertRaises(ValueError):
                validate_package(draft)

    def test_design_prompt_and_validation(self):
        with patch("drillkit.ai_processing._run_json", return_value=DEFAULT_THEME) as mock:
            self.assertEqual(generate_theme("อวกาศ")["name"], DEFAULT_THEME["name"])
            self.assertIn("อวกาศ", mock.call_args.args[0])
        bad = dict(DEFAULT_THEME, css=".question { display: none; }")
        with patch("drillkit.ai_processing._run_json", return_value=bad):
            with self.assertRaises(ValueError):
                generate_theme("test")


class AppTests(unittest.TestCase):
    def test_editor_survives_design_and_archive_invalidates(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
        app.run(timeout=20)
        self.assertFalse(app.exception)
        self.assertTrue(app.button(key="start_generation").disabled)
        data = json.dumps(sample_package())
        app.text_area(key="editor").set_value(data).run()
        self.assertFalse(app.exception)
        app.text_area(key="design_prompt").set_value("Space theme").run()
        with patch("drillkit.ai_processing.generate_theme", return_value=dict(DEFAULT_THEME, name="Space")):
            app.button(key="generate_theme").click().run()
        self.assertEqual(app.session_state["editor"], data)
        self.assertEqual(app.session_state["theme"]["name"], "Space")
        with patch("drillkit.pdf_generator.create_pdf", return_value=[{"filename": "test.pdf", "data": b"PDF"}]):
            app.button(key="create_pdf").click().run()
        self.assertIsNotNone(app.session_state["archive"])
        app.run()
        self.assertIsNotNone(app.session_state["archive"])
        changed = sample_package()
        changed["summary"] = "Changed summary"
        app.text_area(key="editor").set_value(json.dumps(changed)).run()
        self.assertIsNone(app.session_state["archive"])
        self.assertFalse(app.exception)


if __name__ == "__main__":
    unittest.main()
