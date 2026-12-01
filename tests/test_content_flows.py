import copy
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from drillkit.content_flows import apply_review, design_lesson, review_questions
from drillkit.models import Lesson, validate_package
from drillkit.pdf_generator import render_worksheet
from drillkit.theme_library import ThemeLibrary, import_theme
from drillkit.theme_styles import DEFAULT_THEME
from test_workflow import sample_package


def lesson_fixture():
    return Lesson.model_validate(dict(title='Another, Other & Others', intro='A quick review before you practise.', blocks=[
        dict(kind='rule', title='Another', rows=[dict(label='One more', explanation='Use before a singular countable noun.', example='May I have another pencil?')]),
        dict(kind='bullets', title='Other', items=['Use before plural nouns or uncountable nouns.', 'Example: I need other books.']),
        dict(kind='paragraph', title='Others', text='Use for unspecified plural items without a following noun. Some pupils read; others draw.'),
        dict(kind='table', title='The remaining items', rows=[
            dict(label='The other', explanation='The remaining one of two.', example='One sock is blue; the other is red.'),
            dict(label='The others', explanation='All remaining members of a known group.', example='Two pupils left; the others stayed.')])])).model_dump()


def proposal():
    return dict(questions=[dict(version=1, kind='fill_in_the_blanks', index=0,
        q='Child 1 ___ to school every morning.', options=[], answer='walks', reason='Remove repeated direction.')],
        instructions=[dict(kind='fill_in_the_blanks', instruction='Complete each sentence with the correct verb.',
                           reason='Use one direction for this part.')])


class ContentTests(unittest.TestCase):
    def test_legacy_migration_and_structured_content_authority(self):
        data = validate_package(sample_package()).model_dump()
        self.assertEqual(data['lesson']['blocks'][0]['text'], data['summary'])
        data['lesson'] = lesson_fixture()
        data['summary'] = 'Legacy text must not replace the edited lesson.'
        html = render_worksheet(data['worksheets'][0], data['summary'], lesson=data['lesson'], scope=data['scope'])
        self.assertIn('Another, Other &amp; Others', html)
        self.assertNotIn('Legacy text must', html)
        self.assertEqual(html.count('class="lesson-review"'), 1)
        all_pages = render_worksheet(data['worksheets'][0], data['summary'], lesson=data['lesson'],
                                    scope=data['scope'], lesson_visibility='all')
        self.assertEqual(all_pages.count('class="lesson-review"'), 4)
        hidden = render_worksheet(data['worksheets'][0], data['summary'], lesson=data['lesson'], lesson_visibility='hidden')
        self.assertNotIn('class="lesson-review"', hidden)

    def test_lesson_escaping_and_continued_directions(self):
        data = validate_package(sample_package()).model_dump()
        data['scope']['sections'][0]['student_instruction'] = 'Read <script>carefully</script>.'
        lesson = lesson_fixture()
        lesson['blocks'][0]['rows'][0]['example'] = '<img src=x onerror=bad>'
        html = render_worksheet(data['worksheets'][0], data['summary'], lesson=lesson, scope=data['scope'])
        self.assertIn('(continued)', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('&lt;img src=x', html)
        self.assertNotIn('<img src=x', html)
        self.assertEqual(html.count('class="question-card"'), 30)

    def test_selective_apply_retains_answers_and_other_questions(self):
        data = validate_package(sample_package()).model_dump()
        original = copy.deepcopy(data)
        result = apply_review(data, proposal(), {(1,'fill_in_the_blanks',0)}, set())
        self.assertEqual(result['worksheets'][0]['fill_in_the_blanks'][0]['a'], 'walks')
        self.assertEqual(result['scope'], original['scope'])
        self.assertEqual(data, original)
        self.assertEqual(result['worksheets'][1:], original['worksheets'][1:])
        bad = proposal(); bad['questions'][0]['q'] = 'No blank.'
        with self.assertRaises(ValueError): apply_review(data, bad, {(1,'fill_in_the_blanks',0)}, set())
        self.assertEqual(data, original)

    def test_ai_draft_does_not_mutate_source_and_rejects_outside_target(self):
        data = validate_package(sample_package()).model_dump()
        original = copy.deepcopy(data)
        with patch('drillkit.content_flows._run_json', return_value=lesson_fixture()):
            draft = design_lesson(data, 'Use clear headings')
        self.assertEqual(draft['title'], 'Another, Other & Others')
        self.assertEqual(data, original)
        with patch('drillkit.content_flows._run_json', return_value=proposal()):
            result = review_questions(data, 'fill_in_the_blanks')
            self.assertEqual(len(result['questions']), 1)
            with self.assertRaises(ValueError): review_questions(data, 'multiple_choices')


class LibraryTests(unittest.TestCase):
    def test_persistence_update_copy_and_corrupt_row(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'themes.sqlite3'
            library = ThemeLibrary(path)
            first = library.save(dict(DEFAULT_THEME, lesson_layout='cards', heading_font='Georgia', background_grid=True),
                                 'Favourite', 'Readable', ['grammar'])
            loaded = ThemeLibrary(path).list()[0][0]
            self.assertEqual(loaded, first)
            updated = library.save(first.theme.model_dump(), 'Renamed', identity=first.id)
            self.assertEqual(updated.created_at, first.created_at)
            self.assertEqual(updated.id, first.id)
            with self.assertRaises(ValueError): library.save(first.theme.model_dump(), '', identity=first.id)
            self.assertEqual(library.list()[0][0].name, 'Renamed')
            library.save(first.theme.model_dump(), 'Copy')
            with sqlite3.connect(path) as db:
                db.execute('INSERT INTO themes VALUES (?,?)', ('damaged', '{invalid'))
            db.close()
            themes, errors = library.list()
            self.assertEqual(len(themes), 2); self.assertEqual(len(errors), 1)
            library.delete('damaged'); library.delete(first.id)
            self.assertEqual(len(library.list()[0]), 1)

    def test_import_legacy_and_export_validates_css(self):
        old = import_theme(json.dumps(DEFAULT_THEME))
        self.assertEqual(old.theme.lesson_layout, 'single')
        self.assertEqual(import_theme(old.model_dump_json()), old)
        for value in (dict(DEFAULT_THEME, css='.question { display:none; }'),
                      dict(DEFAULT_THEME, heading_font='bad font'),
                      dict(old.model_dump(), schema_version=99)):
            with self.assertRaises(ValueError): import_theme(json.dumps(value))


class FlowUITests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = patch.dict(os.environ, {'WORKSHEET_THEME_DB': str(Path(self.folder.name)/'themes.sqlite3')})
        self.env.start(); self.addCleanup(self.env.stop)
        from streamlit.testing.v1 import AppTest
        self.app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'app.py')).run(timeout=30)
        self.app.text_area(key='editor').set_value(json.dumps(sample_package())).run()
        self.assertFalse(self.app.exception)

    def test_lesson_commit_undo_and_stale_editor(self):
        app = self.app
        app.button(key='edit_lesson').click().run()
        epoch = app.session_state['lesson_epoch']
        app.text_input(key=f'lesson_{epoch}_title').set_value('Edited lesson').run()
        app.button(key='apply_lesson').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(json.loads(app.session_state['editor'])['lesson']['title'], 'Edited lesson')
        app.button(key='undo_content').click().run()
        self.assertEqual(json.loads(app.session_state['editor'])['lesson']['title'], '')
        app.button(key='edit_lesson').click().run()
        data = json.loads(app.session_state['editor']); data['summary']='New source'
        app.text_area(key='editor').set_value(json.dumps(data)).run()
        self.assertNotIn('apply_lesson', [b.key for b in app.button])
        self.assertFalse(app.exception)

    def test_review_subset_and_theme_loading_syncs_widgets(self):
        app = self.app
        with patch('drillkit.flow_ui.review_questions', return_value=proposal()):
            app.button(key='review_questions').click().run()
        epoch = app.session_state['review_epoch']
        app.checkbox(key=f'accept_question_{epoch}_0').set_value(True).run()
        app.checkbox(key=f'accept_instruction_{epoch}_fill_in_the_blanks').set_value(True).run()
        app.button(key='apply_review').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.text_area(key='instruction_fill_in_the_blanks').value,
                         proposal()['instructions'][0]['instruction'])
        content = app.session_state['editor']
        library = ThemeLibrary()
        saved = library.save(dict(DEFAULT_THEME, heading_font='Georgia', body_font='Arial',
                                   background_grid=True, creativity=80, lesson_layout='cards'), 'Saved theme')
        app.run()
        app.selectbox(key='library_choice').set_value(saved.id).run()
        app.button(key='load_theme').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox(key='heading_font').value, 'Georgia')
        self.assertTrue(app.checkbox(key='background_grid').value)
        self.assertEqual(app.selectbox(key='lesson_layout').value, 'cards')
        self.assertEqual(app.session_state['editor'], content)

    def test_json_scope_import_and_rule_editor(self):
        app = self.app
        data = validate_package(sample_package()).model_dump()
        data['lesson'] = lesson_fixture()
        data['scope']['sections'][0]['student_instruction']='Use the word bank.'
        app.text_area(key='editor').set_value(json.dumps(data)).run()
        self.assertEqual(app.text_area(key='instruction_fill_in_the_blanks').value, 'Use the word bank.')
        app.button(key='edit_lesson').click().run()
        self.assertFalse(app.exception)
        app.button(key='add_lesson_block').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.session_state['lesson_draft']['lesson']['blocks']), 5)

    def test_theme_save_update_and_archive_invalidation(self):
        app = self.app
        app.text_input(key='save_theme_name').set_value('My theme').run()
        app.text_input(key='save_theme_tags').set_value('grammar, kids').run()
        app.button(key='save_theme').click().run()
        self.assertFalse(app.exception)
        saved = ThemeLibrary().list()[0][0]
        self.assertEqual(saved.tags, ['grammar', 'kids'])
        with patch('drillkit.pdf_generator.create_pdf', return_value=[dict(filename='test.pdf',data=b'PDF')]):
            app.button(key='create_pdf').click().run()
        self.assertIsNotNone(app.session_state['archive'])
        app.selectbox(key='lesson_layout').set_value('cards').run()
        self.assertIsNone(app.session_state['archive'])
        app.button(key='update_theme').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(ThemeLibrary().list()[0][0].theme.lesson_layout, 'cards')
        self.assertEqual(len(ThemeLibrary().list()[0]), 1)

    def test_reorder_preserves_uncommitted_text(self):
        app = self.app
        data = validate_package(sample_package()).model_dump(); data['lesson']=lesson_fixture()
        app.text_area(key='editor').set_value(json.dumps(data)).run()
        app.button(key='edit_lesson').click().run()
        epoch = app.session_state['lesson_epoch']
        app.text_input(key=f'lesson_{epoch}_1_title').set_value('Changed bullet heading').run()
        app.button(key=f'lesson_{epoch}_1_up').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['lesson_draft']['lesson']['blocks'][0]['title'], 'Changed bullet heading')
        app.button(key='apply_lesson').click().run()
        self.assertEqual(json.loads(app.session_state['editor'])['lesson']['blocks'][0]['title'], 'Changed bullet heading')


if __name__ == '__main__':
    unittest.main()
