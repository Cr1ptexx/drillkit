import hashlib
import io
import json
import zipfile

import streamlit as st
import streamlit.components.v1 as components

from drillkit.ai_processing import generate_worksheets_from_image, generate_theme
from drillkit.models import Theme, WorksheetScope, validate_package, LABELS, TITLES
from drillkit.json_repair import repair_package_json
from drillkit.pdf_generator import create_pdf, render_worksheet
from drillkit.theme_styles import DEFAULT_THEME
from drillkit.worksheet_fonts import FONTS, font_preview
from drillkit.flow_ui import (process_pending, read_editor_scope, content_flows,
                     theme_library_picker, theme_library_save)

st.set_page_config(page_title="drillkit", page_icon="📝", layout="wide")
st.title("📝 drillkit")
st.caption("ภาพเนื้อหา → กำหนดรูปแบบใบงาน → ตรวจ JSON → ออกแบบธีมและฟอนต์ → PDF / ZIP")
with st.expander("เชื่อมต่อ AI อย่างไร / ใช้จากเครื่องอื่น"):
    st.markdown("แอปเรียก **Codex CLI บนเครื่องที่รันแอป** โดยใช้บัญชีที่ล็อกอินผ่าน `codex login` ไม่ใช้ Gemini key และไม่ส่งเข้าแชทเดิมด้วย ID ใช้โควตาตามบัญชีของเครื่องนั้น")
    st.markdown("เครื่องอื่นติดตั้งแอปและ Codex แล้วล็อกอินเองได้ หรือเชื่อมต่อเว็บแอปที่โฮสต์ในเครือข่ายส่วนตัว ดู README สำหรับการตั้งค่า ไม่ควรเปิด Codex ให้คนทั่วไปเรียกโดยไม่มีระบบล็อกอิน")

st.session_state.setdefault("editor", '{"summary": "", "worksheets": []}')
st.session_state.setdefault("theme", dict(DEFAULT_THEME))
st.session_state.setdefault("archive", None)
st.session_state.setdefault("archive_signature", None)
process_pending()

st.subheader("1. อัปโหลดภาพเนื้อหา")
uploaded = st.file_uploader("ภาพ JPG / PNG", type=["jpg", "jpeg", "png"])
if uploaded:
    st.image(uploaded, width=360)

st.subheader("2. สร้างใบงาน")
col_grade, col_versions = st.columns(2)
grade = col_grade.text_input("ระดับชั้น / กลุ่มผู้เรียน", value="Grade 4–5", key="scope_grade")
versions = col_versions.number_input("จำนวนชุด", min_value=1, max_value=10, value=5, key="scope_versions")
selected_kinds = st.multiselect("รูปแบบโจทย์ (ลำดับที่เลือกคือลำดับส่วนในชีท)", list(LABELS),
                                default=["fill_in_the_blanks", "multiple_choices"],
                                format_func=lambda key: LABELS[key], key="scope_kinds")
sections = []
for index, kind in enumerate(selected_kinds, 1):
    count_col, title_col = st.columns([1, 2])
    count = count_col.number_input(f"จำนวนข้อ — {LABELS[kind]}", min_value=1, max_value=50,
                                  value=15 if kind in ("fill_in_the_blanks", "multiple_choices") else 5,
                                  key=f"count_{kind}")
    title = title_col.text_input(f"ชื่อส่วนที่ {index} บนชีท", value=TITLES[kind], key=f"title_{kind}")
    defaults = {'fill_in_the_blanks':'Complete each sentence.',
                'multiple_choices':'Select the best answer for each question.',
                'true_false':'Mark each statement True or False.',
                'short_answers':'Write your answers in the space provided.'}
    instruction = st.text_area(f"คำสั่งสำหรับนักเรียน — ส่วนที่ {index}", value=defaults[kind],
                               key=f"instruction_{kind}", max_chars=600, height=75)
    sections.append({"kind": kind, "count": count, "title": title, 'student_instruction': instruction})
answer_lines = st.number_input("บรรทัดเว้นให้เขียนตอบต่อข้อ", min_value=1, max_value=6, value=3,
                               key="scope_lines", disabled="short_answers" not in selected_kinds)
minimum_pages = 1
total = sum(section["count"] for section in sections)
maximum_pages = min(20, max(minimum_pages, total))
default_pages = min(maximum_pages, max(4, minimum_pages))
if "scope_pages" not in st.session_state:
    st.session_state.scope_pages = default_pages
else:
    st.session_state.scope_pages = min(maximum_pages, max(minimum_pages, st.session_state.scope_pages))
pages_per_version = st.number_input("จำนวนหน้าต่อชุด (ตายตัว)", min_value=minimum_pages,
                                    max_value=maximum_pages, key="scope_pages")
st.caption("ทุกพาร์ตต้องจบในจำนวนหน้าที่เลือก ระบบปรับระยะและขนาดตัวอักษรให้พอดีโดยไม่เพิ่มหน้า เฉลยแยกไฟล์ หากยังล้นจะให้ปรับจำนวนข้อหรือเลือกหน้าใหม่")
scope_prompt = st.text_area("ขอบเขตและรูปแบบโจทย์เพิ่มเติม", key="scope_prompt", height=110,
    placeholder="เช่น เน้น present simple ใช้สถานการณ์ในโรงเรียน หลีกเลี่ยงศัพท์ยาก / ส่วนเขียนตอบให้เรียงคำเป็นประโยค / ไม่ใช้คำถามเชิงปฏิเสธ")
st.caption("ตัวเลขและลำดับใช้ค่าจากช่องด้านบน ช่องรายละเอียดกำหนดเนื้อหาและวิธีถาม การแก้รายละเอียดไม่เปลี่ยนโจทย์เดิมจนกด Start ใหม่")
scope = None
try:
    scope = WorksheetScope(grade=grade, versions=versions, sections=sections,
                           instructions=scope_prompt, answer_lines=answer_lines,
                           pages_per_version=pages_per_version)
except ValueError as exc:
    st.warning(str(exc))
st.caption(f"{versions} ชุด × {total} ข้อ = {versions * total} ข้อ · {pages_per_version} หน้าต่อชุดตายตัว · สูงสุด 100 ข้อต่อชุด / 300 ข้อต่อครั้ง")
if st.button("▶ Start — อ่านภาพและสร้างโจทย์", disabled=uploaded is None or scope is None, type="primary", key="start_generation"):
    with st.spinner(f"Codex กำลังอ่านภาพและสร้าง {versions * total} ข้อ อาจใช้เวลาหลายนาที..."):
        try:
            if uploaded.size > 20 * 1024 * 1024:
                raise ValueError("กรุณาใช้ภาพขนาดไม่เกิน 20 MB")
            data = generate_worksheets_from_image(uploaded, scope)
            st.session_state.editor = json.dumps(data, indent=2, ensure_ascii=False)
            st.session_state.archive = None
            try:
                validate_package(data, scope)
                st.success(f"สร้างครบ {versions} ชุดแล้ว กรุณาตรวจความถูกต้องของเนื้อหาและเฉลย")
            except ValueError as exc:
                st.warning(f"ได้รับฉบับร่างแล้ว แต่ยังต้องแก้ JSON ก่อนสร้าง PDF: {exc}")
        except Exception as exc:
            st.error(str(exc))

st.subheader("3. ตรวจสอบและแก้ไข JSON")
st.caption("ตรวจจำนวนและชนิดข้อให้ตรงกับค่าที่เลือกในขั้นตอนที่ 2 รวมถึงเมื่อวาง JSON จากงานเก่า")
st.caption("แก้อัตโนมัติจะซ่อมรูปแบบบนเครื่องก่อน ถ้าต้องเติมหรือแก้โจทย์จะเรียก Codex และใช้โควตา กรุณาตรวจเนื้อหาและเฉลยหลังแก้")
if st.button("🛠 แก้ JSON อัตโนมัติ", key="repair_json", disabled=scope is None or not st.session_state.editor.strip()):
    with st.spinner("กำลังซ่อม JSON และตรวจโครงสร้าง..."):
        try:
            repaired, used_ai = repair_package_json(st.session_state.editor, scope)
            st.session_state.editor_before_repair = st.session_state.editor
            st.session_state.editor = json.dumps(repaired, indent=2, ensure_ascii=False)
            st.session_state.archive = None
            st.success("แก้แล้วและผ่านการตรวจโครงสร้าง " + ("โดย Codex กรุณาตรวจโจทย์และเฉลยอีกครั้ง" if used_ai else "โดยไม่เรียก AI"))
        except Exception as exc:
            st.error(f"แก้ JSON ไม่สำเร็จ ข้อมูลเดิมยังอยู่: {exc}")
st.caption('JSON เป็นข้อมูลหลักของเนื้อหา การวาง JSON ที่มี scope จะโหลดตัวเลือกด้านบนให้ตรงกันเมื่อแก้เสร็จ')
st.text_area("แก้ไขโจทย์และเฉลย หรือวาง JSON ที่เตรียมไว้", key="editor", height=400,
             on_change=read_editor_scope)
data = None
validation_error = None
try:
    if scope is None:
        raise ValueError("กรุณากำหนดรูปแบบใบงานในขั้นตอนที่ 2 ให้ครบ")
    data = validate_package(json.loads(st.session_state.editor), scope).model_dump()
except (ValueError, TypeError) as exc:
    validation_error = str(exc)
if st.button("ตรวจสอบ JSON", key="validate_json"):
    if data:
        st.success(f"โครงสร้างครบ {versions} × {total} ข้อ ไม่มีข้อความโจทย์ซ้ำตรงกัน โปรดตรวจความหมายและเฉลยด้วยตนเอง")
    else:
        st.error(validation_error)
st.download_button("บันทึก JSON", json.dumps(data, ensure_ascii=False, indent=2) if data else st.session_state.editor, "worksheets.json", "application/json")
if "editor_before_repair" in st.session_state:
    st.download_button("บันทึก JSON ก่อนแก้ล่าสุด", st.session_state.editor_before_repair,
                       "worksheets_before_repair.json", "application/json")
if data is None and st.session_state.editor != '{"summary": "", "worksheets": []}':
    st.warning("JSON ยังไม่ผ่านการตรวจ ใช้ปุ่มแก้อัตโนมัติหรือแก้ในช่องด้านบน")
    with st.expander("ดูสาเหตุที่ JSON ไม่ผ่าน"):
        st.text(validation_error)

content_flows(data)

st.subheader("4. ออกแบบธีมใบงาน")
if 'theme_notice' in st.session_state:
    st.success(st.session_state.pop('theme_notice'))
with st.expander('คลังธีม / นำเข้า / จัดการธีม', expanded=False):
    theme_library_picker()
design_prompt = st.text_area("อยากได้ดีไซน์แบบไหน?", placeholder="เช่น นักสำรวจอวกาศ โทนม่วงพาสเทล หัวข้อเหมือนป้ายภารกิจ กรอบมน พิมพ์อ่านง่าย", height=100, key="design_prompt")
creativity = st.slider("ระดับจินตนาการในการสร้างธีม", 0, 100, 60, step=5, key="theme_creativity")
st.caption("0 = เรียบและเป็นทางการ · 50 = สดใสเป็นกันเอง · 100 = จินตนาการเต็มที่สำหรับเด็ก มีลวดลายและภาพตกแต่งเวกเตอร์ · กดสร้างธีมใหม่เพื่อใช้ระดับนี้")
background_grid = st.checkbox("พื้นหลังกริดบาง ๆ (Grid)", key="background_grid")
st.caption("เปิด/ปิดกริดได้ทันทีโดยไม่เรียก AI เส้นกริดอยู่ด้านหลังสุด และช่องโจทย์ทับเส้นกริดเพื่อให้อ่านชัด")
if st.button("🎨 สร้างธีมใหม่จากคำอธิบาย", disabled=not design_prompt.strip(), key="generate_theme"):
    with st.spinner("Codex กำลังออกแบบสไตล์ใหม่..."):
        try:
            new_theme = generate_theme(design_prompt, creativity=creativity)
            st.session_state.pending_theme = dict(new_theme, background_grid=background_grid,
                heading_font=st.session_state.get('heading_font'), body_font=st.session_state.get('body_font'),
                lesson_layout=st.session_state.get('lesson_layout', 'single'))
            st.session_state.pop('active_theme_id', None)
            st.rerun()
        except Exception as exc:
            st.error(str(exc))
if st.button("ใช้ธีมเริ่มต้น", key="reset_theme"):
    st.session_state.pending_theme = dict(DEFAULT_THEME)
    st.session_state.pop('active_theme_id', None)
    st.rerun()
if data:
    lesson_layout = st.session_state.get('lesson_layout', 'single')
else:
    lesson_layout = st.selectbox('การจัดวางกล่องทบทวนบทเรียน', ['single', 'two_columns', 'cards'],
        format_func=lambda v: {'single':'หนึ่งคอลัมน์', 'two_columns':'สองคอลัมน์', 'cards':'การ์ดแยกหัวข้อ'}[v],
        key='lesson_layout')
font_options = [None, *FONTS]
# Imported themes may name fonts unavailable on this machine. Keep the selection
# and let the existing font preview/PDF fallback warn rather than silently replace it.
for imported_font in [st.session_state.get('heading_font'), st.session_state.get('body_font')]:
    if imported_font and imported_font not in font_options:
        font_options.append(imported_font)
heading_col, body_col = st.columns(2)
font_label = lambda name: "ตามธีมที่ออกแบบ" if name is None else f"{name} — {FONTS.get(name, ('ฟอนต์จากธีมที่นำเข้า',))[0]}"
heading_font = heading_col.selectbox("ฟอนต์หัวข้อ", font_options, format_func=font_label, key="heading_font")
body_font = body_col.selectbox("ฟอนต์เนื้อหา", font_options, format_func=font_label, key="body_font")
st.caption("เปลี่ยนฟอนต์ได้ทันทีโดยไม่เรียก AI ฟอนต์ที่เลือกมีผลเหนือธีม ใช้กับทั้งตัวอย่างและ PDF")
for name in dict.fromkeys(font for font in [heading_font, body_font] if font):
    preview = font_preview(name)
    if preview:
        st.image(preview, caption=f"ตัวอย่างจากฟอนต์จริงบนเครื่อง: {name}", width=650)
    else:
        st.warning(f"เครื่องที่รันแอปยังไม่มี {name} PDF อาจใช้ฟอนต์สำรอง กรุณาติดตั้งฟอนต์หรือเลือกฟอนต์อื่น")
with st.expander("ดูตัวอย่างฟอนต์ทั้งหมด — ทางการและเป็นกันเอง"):
    st.caption("ตัวอย่างเป็นภาพจากฟอนต์บนเครื่องที่สร้าง PDF; ตัวอย่าง HTML บนเครื่องอื่นอาจต่างหากไม่มีฟอนต์เดียวกัน")
    for name, (description, _) in FONTS.items():
        preview = font_preview(name)
        if preview:
            st.image(preview, caption=f"{name} · {description}", width=650)
        else:
            st.write(f"{name} · {description} — ยังไม่ได้ติดตั้งบนเครื่องนี้")
theme = Theme.model_validate(dict(st.session_state.theme, heading_font=heading_font,
                                  body_font=body_font, background_grid=background_grid,
                                  lesson_layout=lesson_layout)).model_dump()
theme_library_save(theme)
theme_id = hashlib.sha256(json.dumps(theme, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
st.write(f"**{theme['name']}** — {theme['description']}")
st.caption(f"ระดับจินตนาการของธีมที่ใช้อยู่: {theme['creativity']}/100 · กริด: {'เปิด' if background_grid else 'ปิด'}")
st.caption(f"รหัสธีมที่ใช้กับตัวอย่างและ PDF: {theme_id} · AI ออกแบบสี ฟอนต์ กรอบ และลวดลาย; เลือกฟอนต์และกำหนดจำนวนหน้าได้แยกต่างหาก")
with st.expander("ตรวจ CSS ของธีมที่จะใส่ใน PDF"):
    st.code(theme["css"], language="css")
if data:
    version = st.selectbox("ดูตัวอย่างชุด", [ws["version"] for ws in data["worksheets"]])
    worksheet = next(ws for ws in data["worksheets"] if ws["version"] == version)
    html = render_worksheet(worksheet, data["summary"], theme, scope=data["scope"],
                            compact=1 if total / pages_per_version >= 12 else 0,
                            lesson=data['lesson'], lesson_visibility=data['lesson_visibility'])
    with st.expander("ตัวอย่างใบงานก่อนสร้าง PDF", expanded=True):
        st.caption(f"ธีม {theme_id} · PDF ต้องจบใน {pages_per_version} หน้า ระบบจะปรับความกระชับตอนตรวจการล้นจริง")
        components.html(html, height=650, scrolling=True)
else:
    st.info("เมื่อ JSON ครบตามรูปแบบ จะแสดงตัวอย่างธีมบนใบงานที่นี่")

st.subheader("5. สร้าง PDF ขนาด US Letter")
st.caption(f"ZIP ประกอบด้วยใบงานนักเรียน {versions} ไฟล์ และเฉลยแยกอีก {versions} ไฟล์ พร้อม JSON และธีมที่ใช้")
signature = hashlib.sha256(("structured-lesson-v2" + st.session_state.editor + json.dumps(theme, sort_keys=True) +
                            (scope.model_dump_json() if scope else "invalid-scope")).encode()).hexdigest()
if st.session_state.archive_signature != signature:
    st.session_state.archive = None
if st.button("📄 สร้าง PDF และ ZIP", disabled=data is None, key="create_pdf"):
    with st.spinner("กำลังจัดหน้าและตรวจว่าข้อความไม่ล้นกระดาษ..."):
        try:
            pdfs = create_pdf(data, theme)
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                for pdf in pdfs:
                    archive.writestr(pdf["filename"], pdf["data"])
                archive.writestr("worksheets.json", json.dumps(data, ensure_ascii=False, indent=2))
                archive.writestr("theme.json", json.dumps(theme, ensure_ascii=False, indent=2))
            st.session_state.archive = buffer.getvalue()
            st.session_state.archive_signature = signature
            st.success("สร้างเรียบร้อยแล้ว")
        except Exception as exc:
            st.error(f"สร้าง PDF ไม่สำเร็จ: {exc}")
            st.caption("หากไม่พบ Chromium ให้รัน python -m playwright install chromium")
if st.session_state.archive:
    st.download_button("📥 ดาวน์โหลด ZIP", st.session_state.archive, "Worksheets_Package.zip", "application/zip")
