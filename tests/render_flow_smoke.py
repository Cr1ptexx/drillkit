"""Real Chromium layout QA for the three content subflows; never calls AI."""
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drillkit.models import validate_package
from drillkit.pdf_generator import create_pdf
from drillkit.theme_styles import DEFAULT_THEME
from test_content_flows import lesson_fixture
from test_workflow import sample_package


def fixture():
    data = validate_package(sample_package()).model_dump()
    data['worksheets'] = data['worksheets'][:1]
    data['worksheets'][0]['fill_in_the_blanks'] = [
        dict(q=q, a=a) for q,a in [
            ('I need ___ pencil.', 'another'),
            ('Some students read; ___ draw.', 'others'),
            ('Do you have any ___ books?', 'other'),
            ('One sock is blue; the ___ is red.', 'other'),
            ('May I have ___ orange?', 'another'),
            ('Two pupils left; the ___ stayed.', 'others'),
            ('We need ___ information.', 'other'),
            ('This chair is broken. Please bring ___.', 'another')]]
    data['worksheets'][0]['multiple_choices'] = [
        dict(q=q, options=['another', 'other', 'others', 'the others'], answer=a)
        for q,a in [
            ('Please give me ___ cup.', 'A'), ('I like these. Do you have ___ colours?', 'B'),
            ('Some children sing; ___ dance.', 'C'), ('Three children arrived; ___ are still coming.', 'D')]]
    data['scope']['versions'] = 1
    data['scope']['pages_per_version'] = 2
    data['scope']['sections'][0].update(count=8, student_instruction='Complete each sentence with another, other, or others.')
    data['scope']['sections'][1].update(count=4, student_instruction='Select the best word or phrase for each sentence.')
    data['lesson'] = lesson_fixture()
    return validate_package(data).model_dump()


if __name__ == '__main__':
    output = ROOT/'tmp'/'pdfs'/'flows'
    output.mkdir(parents=True, exist_ok=True)
    data = fixture()
    for layout in ('single', 'two_columns', 'cards'):
        theme = dict(DEFAULT_THEME, lesson_layout=layout, heading_font='Georgia', body_font='Arial', background_grid=True)
        for file in create_pdf(data, theme):
            (output/(layout+'-'+file['filename'])).write_bytes(file['data'])
    for visibility in ('hidden', 'all'):
        variant = copy.deepcopy(data)
        variant['lesson_visibility'] = visibility
        create_pdf(variant, dict(DEFAULT_THEME, lesson_layout='two_columns'))
    oversized = copy.deepcopy(data)
    oversized['lesson']['blocks'] = [dict(kind='paragraph', title='Long review', text='Long lesson text. '*100,
                                          items=[], rows=[]) for _ in range(12)]
    try:
        create_pdf(oversized, DEFAULT_THEME)
    except ValueError as exc:
        assert 'layout' in str(exc)
    else:
        raise AssertionError('Oversized lesson was not rejected')
    print('PASS: three layouts, all/hidden visibility and oversized lesson rejection; PDFs in', output)
