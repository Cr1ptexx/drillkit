import json
from pathlib import Path
import unittest
from unittest.mock import patch

from drillkit.ai_processing import generate_theme
from drillkit.json_repair import repair_package_json
from drillkit.models import WorksheetScope
from drillkit.pdf_generator import _worksheet_candidates, render_worksheet
from drillkit.theme_styles import DEFAULT_THEME
from test_workflow import sample_package


class UpdateTests(unittest.TestCase):
    def test_overflow_never_adds_pages_or_discards_questions(self):
        data = sample_package()
        candidates = _worksheet_candidates(data['worksheets'][0], data['summary'], DEFAULT_THEME,
                                           WorksheetScope(pages_per_version=2).model_dump())
        for _ in range(4):
            html = next(candidates) if _ == 0 else candidates.send({'worksheet'})
            self.assertEqual(html.count('<article class="sheet"'), 2)
            self.assertEqual(html.count('class="question-card"'), 30)
            self.assertIn('Part 1 · Fill in the blanks', html)
            self.assertIn('Part 2 · Choose the correct answer', html)
        with self.assertRaises(StopIteration):
            candidates.send({'worksheet'})

    def test_one_page_can_contain_all_four_parts(self):
        from drillkit.models import KINDS
        scope = WorksheetScope(versions=1, pages_per_version=1,
            sections=[dict(kind=kind, count=1, title=kind) for kind in KINDS])
        ws = dict(version=1, fill_in_the_blanks=[dict(q='The cat ___ here.', a='is')],
            multiple_choices=[dict(q='Choose a verb.', options=['is','cat','hat','dog'], answer='A')],
            true_false=[dict(q='A cat is an animal.', answer='True')],
            short_answers=[dict(q='Write about cats.', a='Cats are animals.')])
        html = render_worksheet(ws, 'Animals', scope=scope)
        self.assertEqual(html.count('<article class="sheet"'), 1)
        self.assertEqual(html.count('class="question-card"'), 4)
        for part in range(1, 5):
            self.assertIn(f'Part {part} ·', html)

    def test_exact_page_count_for_uneven_groups_and_grid_toggle(self):
        scope = WorksheetScope(versions=1, pages_per_version=6,
            sections=[{'kind': 'true_false', 'count': 10, 'title': 'Facts'}])
        ws = {'version': 1, 'true_false': [{'q': f'Fact {i}', 'answer': 'True'} for i in range(10)]}
        html = render_worksheet(ws, 'Facts', dict(DEFAULT_THEME, background_grid=True), scope=scope)
        self.assertEqual(html.count('<article class="sheet grid-enabled"'), 6)
        self.assertEqual(html.count('class="question-card"'), 10)
        plain = render_worksheet(ws, 'Facts', DEFAULT_THEME, scope=scope)
        self.assertNotIn('<article class="sheet grid-enabled"', plain)

    def test_local_repair_preserves_content_and_does_not_call_ai(self):
        data = sample_package()
        original = data['worksheets'][0]['fill_in_the_blanks'][0]
        original['q'] = 'A string contains comma, } and ___ is still present.'
        text = '```json\n' + json.dumps(data)[:-1] + ',}\n```'
        with patch('drillkit.json_repair._run_json') as call:
            result, used_ai = repair_package_json(text, WorksheetScope())
        self.assertFalse(used_ai)
        call.assert_not_called()
        self.assertEqual(result['worksheets'][0]['fill_in_the_blanks'][0], original)

    def test_ai_repair_must_validate_before_returning(self):
        with patch('drillkit.json_repair._run_json', return_value=sample_package()):
            result, used_ai = repair_package_json('{malformed', WorksheetScope())
        self.assertTrue(used_ai)
        self.assertEqual(len(result['worksheets']), 5)
        with patch('drillkit.json_repair._run_json', return_value={'summary': 'Bad', 'worksheets': []}):
            with self.assertRaises(ValueError):
                repair_package_json('{malformed', WorksheetScope())

    def test_creativity_changes_brief_and_real_vector_motif(self):
        with patch('drillkit.ai_processing._run_json', return_value=DEFAULT_THEME) as call:
            theme = generate_theme('Space explorers', creativity=90)
        self.assertIn('90/100', call.call_args.args[0])
        self.assertIn('storybook', call.call_args.args[0])
        self.assertEqual(theme['creativity'], 90)
        self.assertEqual(theme['motif'], 'stars')
        html = render_worksheet(sample_package()['worksheets'][0], 'Facts', theme)
        self.assertIn('<svg viewBox=', html)

    def test_ui_repair_backup_grid_and_creativity(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'app.py')).run(timeout=30)
        text = json.dumps(sample_package())[:-1] + ',}'
        app.text_area(key='editor').set_value(text).run()
        app.button(key='repair_json').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['editor_before_repair'], text)
        self.assertEqual(len(json.loads(app.session_state['editor'])['worksheets']), 5)
        with patch('drillkit.pdf_generator.create_pdf', return_value=[{'filename': 'test.pdf', 'data': b'PDF'}]):
            app.button(key='create_pdf').click().run()
        self.assertIsNotNone(app.session_state['archive'])
        app.checkbox(key='background_grid').set_value(True).run()
        self.assertIsNone(app.session_state['archive'])
        app.slider(key='theme_creativity').set_value(95)
        app.text_area(key='design_prompt').set_value('Space explorers').run()
        with patch('drillkit.ai_processing.generate_theme', return_value=dict(DEFAULT_THEME, creativity=95)) as call:
            app.button(key='generate_theme').click().run()
        call.assert_called_once_with('Space explorers', creativity=95)
        self.assertFalse(app.exception)
