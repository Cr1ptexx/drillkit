"""Streamlit subflows. All content commits rerun before the JSON widget is created."""
import copy
import json

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd

from drillkit.content_flows import apply_review, design_lesson, fingerprint, review_questions, suspicious_questions
from drillkit.models import Lesson, LessonBlock, Theme, WorksheetScope, LABELS
from drillkit.theme_library import ThemeLibrary, checked_theme, import_theme


def queue_content(package, before=None):
    if before is not None:
        st.session_state.content_undo = {'before': before, 'after': fingerprint(package)}
    st.session_state.pending_editor = json.dumps(package, ensure_ascii=False, indent=2)
    st.session_state.pending_scope = package['scope']
    st.session_state.archive = None
    st.rerun()


def read_editor_scope():
    try:
        value = json.loads(st.session_state.editor).get('scope')
        if value is not None:
            st.session_state.pending_scope = WorksheetScope.model_validate(value).model_dump()
    except (ValueError, TypeError, AttributeError):
        pass


def process_pending():
    if 'pending_editor' in st.session_state:
        st.session_state.editor = st.session_state.pop('pending_editor')
    if 'pending_scope' in st.session_state:
        scope = WorksheetScope.model_validate(st.session_state.pop('pending_scope'))
        for key, value in {'scope_grade': scope.grade, 'scope_versions': scope.versions,
                           'scope_kinds': [s.kind for s in scope.sections], 'scope_lines': scope.answer_lines,
                           'scope_pages': scope.pages_per_version, 'scope_prompt': scope.instructions}.items():
            st.session_state[key] = value
        for section in scope.sections:
            for prefix, value in [('count', section.count), ('title', section.title),
                                  ('instruction', section.student_instruction)]:
                st.session_state[f'{prefix}_{section.kind}'] = value
    if 'pending_theme' in st.session_state:
        theme = checked_theme(st.session_state.pop('pending_theme'))
        st.session_state.theme = theme
        for key in ('heading_font', 'body_font', 'background_grid', 'lesson_layout'):
            st.session_state[key] = theme[key]
        st.session_state.theme_creativity = theme['creativity']
        st.session_state.save_theme_name = theme['name']
        st.session_state.save_theme_description = theme['description']
        st.session_state.archive = None


def _new_lesson_draft(data, lesson=None):
    st.session_state.lesson_draft = {'source': fingerprint(data),
                                    'lesson': copy.deepcopy(lesson or data['lesson']),
                                    'visibility': data['lesson_visibility']}
    st.session_state.lesson_epoch = st.session_state.get('lesson_epoch', 0) + 1


def content_flows(data):
    if not data:
        return
    st.subheader('3A. จัดคำอธิบายบทเรียน')
    st.caption('แก้ข้อความและจัดบล็อกได้โดยไม่เรียก AI · ฉบับร่างจะใช้เมื่อกดใช้การแก้ไข')
    st.selectbox('การจัดวางกล่องทบทวนบทเรียน', ['single', 'two_columns', 'cards'],
        format_func=lambda v: {'single':'หนึ่งคอลัมน์', 'two_columns':'สองคอลัมน์', 'cards':'การ์ดแยกหัวข้อ'}[v],
        key='lesson_layout')
    undo = st.session_state.get('content_undo')
    if undo and undo['after'] == fingerprint(data):
        if st.button('คืนฉบับก่อนแก้เนื้อหาล่าสุด', key='undo_content'):
            previous = undo['before']
            st.session_state.pop('content_undo', None)
            st.session_state.pop('lesson_draft', None)
            st.session_state.pop('question_review', None)
            queue_content(previous)
    if st.button('เปิด / โหลดคำอธิบายจาก JSON ล่าสุด', key='edit_lesson'):
        _new_lesson_draft(data)
    draft = st.session_state.get('lesson_draft')
    if draft:
        if draft['source'] != fingerprint(data):
            st.warning('ข้อมูลหลักเปลี่ยนแล้ว กรุณาโหลดคำอธิบายล่าสุดก่อนแก้ เพื่อป้องกันเขียนทับงานใหม่')
        else:
            _lesson_editor(data, draft)

    st.subheader('3B. ตรวจคำสั่งซ้ำและปรับโจทย์')
    parts = [s['kind'] for s in data['scope']['sections']]
    target = st.selectbox('ส่วนที่ต้องการตรวจ', [None, *parts],
                          format_func=lambda k: 'ทุกพาร์ต' if k is None else LABELS[k], key='review_target')
    hints = suspicious_questions(data, target)
    with st.expander(f'ข้อที่อาจมีคำสั่งซ้ำ {len(hints)} ข้อ — ตรวจบนเครื่อง ไม่ใช้ AI'):
        for version, kind, index, question in hints:
            st.write(f'ชุด {version} · {LABELS[kind]} · ข้อ {index+1}: {question}')
        st.caption('เป็นเพียงข้อสังเกตจากรูปแบบข้อความ ระบบไม่ลบคำสั่งอัตโนมัติ')
    if st.button('ตรวจคำสั่งซ้ำและเสนอการปรับด้วย AI — ใช้โควตา', key='review_questions'):
        try:
            with st.spinner('กำลังตรวจโจทย์และคำสั่งระดับพาร์ต...'):
                review = review_questions(data, target)
            st.session_state.question_review = {'source': fingerprint(data), 'review': review}
            st.session_state.review_epoch = st.session_state.get('review_epoch', 0) + 1
        except Exception as exc:
            st.error(str(exc))
    pending = st.session_state.get('question_review')
    if not pending:
        return
    if pending['source'] != fingerprint(data):
        st.warning('ข้อมูลเปลี่ยนหลังตรวจโจทย์ กรุณาตรวจใหม่ก่อนใช้ข้อเสนอ')
        return
    review = pending['review']
    accepted_questions, accepted_instructions = set(), set()
    epoch = st.session_state.get('review_epoch', 0)
    sections = {s['kind']: s for s in data['scope']['sections']}
    for edit in review['instructions']:
        st.write(f"**คำสั่งพาร์ต {LABELS[edit['kind']]}**")
        left, right = st.columns(2)
        left.write('ก่อน: ' + sections[edit['kind']]['student_instruction'])
        right.write('เสนอ: ' + edit['instruction'])
        st.caption(edit['reason'])
        if st.checkbox('ใช้คำสั่งนี้', key=f"accept_instruction_{epoch}_{edit['kind']}"):
            accepted_instructions.add(edit['kind'])
    worksheets = {ws['version']: ws for ws in data['worksheets']}
    for i, edit in enumerate(review['questions']):
        identity = (edit['version'], edit['kind'], edit['index'])
        old = worksheets[edit['version']][edit['kind']][edit['index']]
        with st.expander(f"ชุด {edit['version']} · {LABELS[edit['kind']]} · ข้อ {edit['index']+1}"):
            left, right = st.columns(2)
            left.write('ก่อน'); left.json(old)
            right.write('เสนอ'); right.json({k: edit[k] for k in ('q', 'options', 'answer')})
            st.caption(edit['reason'])
            if st.checkbox('ยอมรับข้อนี้พร้อมเฉลย', key=f'accept_question_{epoch}_{i}'):
                accepted_questions.add(identity)
    if not review['questions'] and not review['instructions']:
        st.info('ไม่พบข้อเสนอแก้ไขจาก AI')
    if st.button('ใช้ข้อเสนอที่เลือก', key='apply_review',
                 disabled=not (accepted_questions or accepted_instructions)):
        try:
            result = apply_review(data, review, accepted_questions, accepted_instructions)
            st.session_state.pop('question_review', None)
            queue_content(result, data)
        except ValueError as exc:
            st.error(f'ชุดที่เลือกยังไม่ผ่าน validation: {exc}')
    if st.button('ยกเลิกข้อเสนอ', key='cancel_review'):
        st.session_state.pop('question_review', None)
        st.rerun()


def _lesson_editor(data, draft):
    epoch = st.session_state.get('lesson_epoch', 0)
    prefix = f'lesson_{epoch}'
    lesson = draft['lesson']
    with st.expander('คำอธิบายต้นฉบับก่อนแก้'):
        st.json(data['lesson'])
    title = st.text_input('หัวข้อหลักของบทเรียน', value=lesson['title'], max_chars=150, key=prefix+'_title')
    intro = st.text_area('คำเกริ่น (เว้นว่างเพื่อซ่อน)', value=lesson['intro'], max_chars=1200, key=prefix+'_intro')
    visibility = st.selectbox('แสดงคำอธิบาย', ['first', 'all', 'hidden'],
        index=['first', 'all', 'hidden'].index(draft['visibility']),
        format_func=lambda v: {'first':'หน้าแรก', 'all':'ทุกหน้า', 'hidden':'ซ่อน'}[v], key=prefix+'_visibility')
    blocks, action = [], None
    for i, block in enumerate(lesson['blocks']):
        key = f'{prefix}_{i}'
        with st.expander(f"บล็อก {i+1}: {block['title'] or block['kind']}", expanded=True):
            kind = st.selectbox('ประเภทบล็อก', ['paragraph', 'bullets', 'rule', 'table'],
                index=['paragraph', 'bullets', 'rule', 'table'].index(block['kind']), key=key+'_kind',
                format_func=lambda v: {'paragraph':'ย่อหน้า', 'bullets':'รายการ', 'rule':'กฎและตัวอย่าง', 'table':'ตาราง'}[v])
            heading = st.text_input('หัวข้อย่อย', value=block['title'], max_chars=150, key=key+'_title')
            text = st.text_area('เนื้อหาย่อหน้า / คำอธิบายบล็อก', value=block['text'], max_chars=2000, key=key+'_text')
            # Retain inactive fields while switching types; only active fields render.
            items, rows = block['items'], block['rows']
            if kind == 'bullets':
                text_items = st.text_area('รายการ — หนึ่งบรรทัดต่อรายการ', value='\n'.join(items), key=key+'_items')
                items = [line.strip() for line in text_items.splitlines() if line.strip()]
            if kind in ('rule', 'table'):
                edited_rows = st.data_editor(pd.DataFrame(rows, columns=['label','explanation','example']), column_order=['label','explanation','example'],
                    column_config={'label':st.column_config.TextColumn('คำ / กฎ'),
                                   'explanation':st.column_config.TextColumn('คำอธิบาย'),
                                   'example':st.column_config.TextColumn('ตัวอย่าง')},
                    num_rows='dynamic', key=key+'_rows', hide_index=True)
                rows = [{field: '' if pd.isna(row.get(field)) else str(row.get(field) or '')
                         for field in ('label','explanation','example')}
                        for row in edited_rows.to_dict('records')]
                rows = [row for row in rows if any(row.values())]
            blocks.append(dict(kind=kind, title=heading, text=text, items=items, rows=rows))
            up, down, delete = st.columns(3)
            if up.button('ขึ้น', key=key+'_up', disabled=i==0): action=('up',i)
            if down.button('ลง', key=key+'_down', disabled=i==len(lesson['blocks'])-1): action=('down',i)
            if delete.button('ลบบล็อก', key=key+'_delete'): action=('delete',i)
    if st.button('เพิ่มบล็อก', key='add_lesson_block', disabled=len(blocks)>=12): action=('add',0)
    edited = dict(title=title, intro=intro, blocks=blocks)
    if action:
        operation, i = action
        if operation == 'add': blocks.append(LessonBlock().model_dump())
        elif operation == 'delete': blocks.pop(i)
        else:
            other = i-1 if operation == 'up' else i+1
            blocks[i], blocks[other] = blocks[other], blocks[i]
        draft.update(lesson=edited, visibility=visibility)
        st.session_state.lesson_epoch = epoch+1
        st.rerun()
    brief = st.text_area('คำสั่งปรับคำอธิบายเพิ่มเติมสำหรับ AI', key='lesson_brief',
                         placeholder='เช่น แยกกฎแต่ละคำเป็นการ์ด พร้อมตัวอย่างสั้น ๆ')
    if st.button('จัดโครงสร้าง / ปรับคำอธิบายด้วย AI — ใช้โควตา', key='design_lesson'):
        try:
            current = copy.deepcopy(data)
            current['lesson'] = Lesson.model_validate(edited).model_dump()
            with st.spinner('กำลังจัดคำอธิบายฉบับร่าง...'):
                proposed = design_lesson(current, brief)
            _new_lesson_draft(data, proposed)
            st.session_state.lesson_draft['visibility'] = visibility
            st.rerun()
        except Exception as exc:
            st.error(str(exc))
    if st.button('ใช้การแก้ไขคำอธิบาย', key='apply_lesson'):
        try:
            result = copy.deepcopy(data)
            result['lesson'] = Lesson.model_validate(edited).model_dump()
            result['lesson_visibility'] = visibility
            st.session_state.pop('lesson_draft', None)
            queue_content(result, data)
        except ValueError as exc:
            st.error(str(exc))
    if st.button('ยกเลิกการแก้คำอธิบาย', key='cancel_lesson'):
        st.session_state.pop('lesson_draft', None)
        st.rerun()


def theme_library_picker():
    st.caption('คลังธีมบันทึกบนเครื่องเซิร์ฟเวอร์ ใช้ร่วมกันทุกคนที่เปิดแอปนี้ · เลือก/บันทึกไม่ใช้ AI')
    library = ThemeLibrary()
    try:
        saved, errors = library.list()
    except Exception as exc:
        st.error(f'เปิดคลังธีมไม่ได้: {exc}')
        return
    for error in errors:
        st.warning(error)
    query = st.text_input('ค้นหาธีมจากชื่อ คำอธิบาย หรือแท็ก', key='theme_search').casefold()
    matches = [t for t in saved if query in ' '.join([t.name,t.description,*t.tags]).casefold()]
    chosen_id = st.selectbox('เลือกจากคลังธีม', [None, *[t.id for t in matches]], key='library_choice',
        format_func=lambda identity: 'เลือกธีม…' if identity is None else next(t.name for t in matches if t.id==identity))
    chosen = next((t for t in matches if t.id == chosen_id), None)
    if chosen:
        st.write(chosen.description)
        st.caption(f"บันทึก: {chosen.created_at} · อัปเดต: {chosen.updated_at} · {', '.join(chosen.tags)}")
        # Safe thumbnail uses only validated, cosmetic CSS and escaped names.
        from drillkit.pdf_generator import render_worksheet
        example_scope = WorksheetScope(versions=1, pages_per_version=1,
            sections=[dict(kind='fill_in_the_blanks', count=1, title='Practice', student_instruction='Complete the sentence.')])
        components.html(render_worksheet({'version':1,'fill_in_the_blanks':[{'q':'I need ___ pencil.', 'a':'another'}]},
            'Use another before a singular countable noun.', chosen.theme.model_dump(), scope=example_scope),
            height=230, scrolling=True)
        if st.button('ใช้ธีมนี้', key='load_theme'):
            st.session_state.pending_theme = chosen.theme.model_dump()
            st.session_state.active_theme_id = chosen.id
            st.session_state.save_theme_name = chosen.name
            st.session_state.save_theme_description = chosen.description
            st.session_state.save_theme_tags = ', '.join(chosen.tags)
            st.rerun()
        st.download_button('ส่งออกธีมที่บันทึก', chosen.model_dump_json(indent=2), 'saved_theme.json', 'application/json')
        new_name = st.text_input('เปลี่ยนชื่อธีมที่บันทึก', value=chosen.name, key='rename_'+chosen.id)
        if st.button('บันทึกชื่อใหม่', key='rename_theme'):
            try:
                library.save(chosen.theme.model_dump(), new_name, chosen.description, chosen.tags, chosen.id)
                st.rerun()
            except (ValueError, OSError) as exc: st.error(str(exc))
        confirm = st.checkbox('ยืนยันลบธีมที่เลือกออกจากคลัง', key='confirm_delete_'+chosen.id)
        if st.button('ลบธีมที่เลือก', disabled=not confirm, key='delete_theme'):
            library.delete(chosen.id)
            if st.session_state.get('active_theme_id') == chosen.id:
                st.session_state.pop('active_theme_id', None)
            st.rerun()
    with st.expander('นำเข้าธีม JSON — รองรับ theme.json รุ่นเดิม'):
        upload = st.file_uploader('ไฟล์ธีม', type=['json'], key='theme_import')
        if st.button('นำเข้าเป็นธีมใหม่', disabled=upload is None, key='import_theme'):
            try:
                if upload.size > 200_000: raise ValueError('ไฟล์ใหญ่เกิน 200 KB')
                imported = import_theme(upload.getvalue().decode('utf-8-sig'))
                library.save(imported.theme.model_dump(), imported.name, imported.description, imported.tags)
                st.success('บันทึกธีมที่นำเข้าแล้ว เลือกได้จากคลังด้านบน')
                st.rerun()
            except (ValueError, OSError, UnicodeError) as exc: st.error(f'นำเข้าไม่ได้: {exc}')
    if errors:
        with st.expander('ลบรายการธีมที่เสีย'):
            damaged_id = st.text_input('ID ของรายการที่เสีย', key='damaged_theme_id')
            confirm_bad = st.checkbox('ยืนยันลบรายการที่เสียตาม ID', key='confirm_damaged_theme')
            if st.button('ลบรายการที่เสีย', disabled=not confirm_bad):
                library.delete(damaged_id)
                st.rerun()


def theme_library_save(theme):
    with st.expander('บันทึกธีมปัจจุบัน / บันทึกเป็นสำเนา'):
        name = st.text_input('ชื่อธีมที่จะบันทึก', value=theme['name'], key='save_theme_name')
        description = st.text_area('คำอธิบายธีม', value=theme['description'], key='save_theme_description')
        tags = st.text_input('แท็ก คั่นด้วย comma', key='save_theme_tags')
        identity = st.session_state.get('active_theme_id')
        copy_clicked = st.button('บันทึกธีมนี้เป็นรายการใหม่', key='save_theme')
        update_clicked = st.button('อัปเดตธีมเดิมที่โหลดมา', key='update_theme', disabled=not identity)
        if copy_clicked or update_clicked:
            try:
                saved = ThemeLibrary().save(theme, name, description,
                    [tag.strip() for tag in tags.split(',') if tag.strip()], identity if update_clicked else None)
                st.session_state.active_theme_id = saved.id
                st.session_state.theme_notice = 'บันทึกธีมลงคลังแล้ว'
                st.rerun()
            except Exception as exc: st.error(f'บันทึกไม่สำเร็จ: {exc}')
    st.download_button('ส่งออกธีมปัจจุบัน', json.dumps(theme, ensure_ascii=False, indent=2),
                       'theme.json', 'application/json')
