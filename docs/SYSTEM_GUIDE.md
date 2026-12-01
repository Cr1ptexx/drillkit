# หลักการทำงานของ drillkit

แอปเป็นโปรแกรม Python ที่ใช้ Streamlit แสดงหน้าเว็บ เครื่องที่รัน Streamlit
เป็นผู้เรียก Codex CLI และสร้าง PDF ผู้ใช้กรอกค่าผ่านหน้าเว็บ แล้วดาวน์โหลด ZIP
จาก session ของตนเอง การเรียก AI ใช้บัญชีที่ล็อกอิน Codex CLI บนเครื่องเซิร์ฟเวอร์
แอปไม่มี Gemini API key และไม่ได้ส่งคำสั่งเข้าแชท Codex นี้ผ่าน chat ID

## ภาพรวม

### Flow ย่อยสำหรับเนื้อหาและธีม

หลังตรวจ JSON มี 3A สำหรับจัดบทเรียน และ 3B สำหรับตรวจคำสั่งซ้ำ
ทั้งคู่ทำงานกับฉบับร่างก่อน commit และคืนฉบับก่อนแก้ล่าสุดได้
`flow_ui.py` จัดการ editor และ pending state ก่อนสร้าง widget ใน rerun ถัดไป
`content_flows.py` เรียก AI เฉพาะส่วนและตรวจข้อเสนอ รวมถึง fingerprint ป้องกันใช้ draft เก่า
เนื้อหาทั้งหมดมี worksheets.json เป็นข้อมูลหลัก ส่วนหน้าฟอร์ม commit ลง JSON เดียวกัน
เมื่อแก้ JSON ที่มี scope จะโหลด scope กลับเข้าฟอร์มผ่าน on_change
การเปลี่ยนตัวเลือก scope ในฟอร์มมีผลเหนือ scope เก่าใน editor จน export/commit ถัดไป

`WorksheetPackage` รุ่น 2 มี lesson (title, intro, blocks) และ lesson_visibility
blocks รองรับ paragraph, bullets, rule, table พร้อม heading/text/items/rows
แถว rule/table มี label, explanation, example; ไม่มี raw HTML
summary เดิมแปลงเป็น paragraph โดยไม่ใช้ AI ถ้าไม่มี lesson
เมื่อมี lesson แล้ว renderer ใช้ lesson เป็นหลัก ไม่ดึง summary มาแทน
title ของ lesson เป็นหัวกระดาษจริง ใช้ theme.title เฉพาะ fallback ของข้อมูลเก่า
ฟอนต์ในธีมครอบคลุม lesson-heading, lesson-review และ section-instruction ด้วย

`SectionSpec.student_instruction` เป็นคำสั่งนักเรียน แยกจาก WorksheetScope.instructions
ที่เป็นข้อกำหนดสำหรับ AI หัวพาร์ตที่ต่อหน้ามี continued และคำสั่งหนึ่งครั้งต่อหน้า
ระบบตรวจคำขึ้นต้นบนเครื่องเป็นเพียงข้อสังเกต ส่วน AI ส่ง QuestionReview ที่อ้าง version/kind/index
ข้อเสนอมี q, options, answer และ reason; apply_review ตรวจทั้งชุดที่เลือกก่อนแทนข้อมูล
หากตรวจไม่ผ่านหรือ AI ล้มเหลวข้อมูลเดิมยังอยู่ การตรวจไม่รับประกันความถูกต้องเชิงความหมาย

Theme.lesson_layout กำหนด single/two_columns/cards ส่วน lesson_visibility อยู่กับใบงาน
เครื่องจัดหน้าประมาณน้ำหนักคำอธิบาย/คำสั่งพาร์ตเพื่อกระจายข้อ และ Chromium ตรวจ overflow จริง
จำนวนหน้าคงเดิมทุก candidate คำอธิบายยาวเกินจะถูกบล็อกพร้อมข้อความแนะนำให้ย่อ/เปลี่ยน layout

`theme_library.py` ใช้ SQLite transaction และปิด connection หลังแต่ละ operation
ค่าเริ่มต้น data/themes.sqlite3 ปรับได้ด้วย WORKSHEET_THEME_DB คลังใช้ร่วมกันทั้งเซิร์ฟเวอร์
SavedTheme มี schema_version=1, UUID, name, description, tags, timestamps (UTC) และ Theme
บันทึกเฉพาะค่าธีมที่ใช้จริง ไม่มีเนื้อหาใบงาน รองรับ theme.json รุ่นเดิมและ export แบบ SavedTheme
ตรวจ schema/CSS/font allowlist ก่อนใช้ รายการเสียแสดง error เฉพาะรายการและลบตาม ID ได้
การโหลดธีมใช้ pending_theme เพื่อ sync ฟอนต์ กริด creativity และ layout ก่อนสร้าง widget
แก้ธีมที่โหลดมาแล้วต้องกดอัปเดตจึงบันทึกทับ หรือกดบันทึกใหม่เพื่อทำสำเนา

ทดสอบเพิ่มใน tests/test_content_flows.py และ tests/render_flow_smoke.py (PDF จริง ไม่ใช้ AI)

```mermaid
flowchart TD
    A[อัปโหลดภาพและกำหนด scope] --> B[Pillow เตรียมภาพ]
    B --> C[Codex อ่านภาพและสร้างโจทย์]
    C --> D[JSON ฉบับร่าง]
    D --> E[ตรวจโครงสร้างและแก้เนื้อหา]
    E --> F[ข้อมูลที่ผ่าน validation]
    G[Prompt ดีไซน์และระดับจินตนาการ] --> H[Codex สร้าง CSS และเลือก motif]
    H --> I[ตรวจ CSS ของธีม]
    J[เลือกฟอนต์และเปิดกริด] --> K[ธีมที่ใช้จริง]
    I --> K
    F --> L[Jinja สร้าง HTML ใบงานและเฉลย]
    K --> L
    L --> M[Chromium ตรวจการล้นและสร้าง PDF US Letter]
    M --> N[รวม PDF, JSON และธีมลง ZIP]
```

## ไฟล์หลักทำหน้าที่อะไร

| ไฟล์ | หน้าที่ |
| --- | --- |
| `app.py` | หน้าเว็บ 5 ขั้นตอน รับค่าผู้ใช้ เก็บ session แสดง JSON/preview เรียกงาน AI และ PDF รวม ZIP ให้ดาวน์โหลด |
| `drillkit/models.py` | กำหนดชนิดข้อมูลและกฎด้วย Pydantic เช่น WorksheetScope, WorksheetPackage, DesignTheme และ Theme รวมถึง `validate_package()` |
| `drillkit/ai_processing.py` | เตรียมภาพและ prompt เรียก Codex CLI อ่านผล JSON และแยกสาเหตุ error |
| `drillkit/codex_locator.py` | หา executable ของ Codex จาก CODEX_BIN, PATH หรือโฟลเดอร์ติดตั้ง Desktop |
| `drillkit/json_repair.py` | ซ่อม JSON บนเครื่องก่อน แล้วเรียก AI เฉพาะเมื่อยังต้องแก้เนื้อหาหรือโครงสร้าง |
| `drillkit/theme_styles.py` | ตรวจ CSS ว่าใช้ selector/property ที่รองรับ และเติมสี/กรอบให้ส่วนสำคัญเมื่อธีมตกแต่งส่วนนั้นไม่ครบ |
| `drillkit/worksheet_fonts.py` | รายการฟอนต์ 16 แบบ หาไฟล์ฟอนต์ สร้างภาพตัวอย่าง และสร้าง CSS สำหรับฟอนต์ที่ผู้ใช้เลือก |
| `drillkit/pdf_generator.py` | แบ่งโจทย์เป็นหน้า สร้าง HTML เรียก Chromium ตรวจการล้น และสร้าง PDF นักเรียน/เฉลย |
| `drillkit/flow_ui.py` | editor บทเรียน ตรวจคำสั่งซ้ำ และ UI คลังธีม |
| `drillkit/content_flows.py` | ตรวจโจทย์ซ้ำ ข้อเสนอจาก AI และ fingerprint ป้องกันใช้ draft เก่า |
| `drillkit/theme_library.py` | คลังธีม SQLite นำเข้า/ส่งออก JSON |
| `drillkit/templates/worksheet.html` | โครง HTML/CSS กลาง: หัวกระดาษ โจทย์ ตัวเลือก ช่องเขียนตอบ กริด เลเยอร์ และท้ายหน้า |
| `drillkit/templates/motifs.html` | SVG ที่ระบบเตรียมไว้สำหรับดาว ฟอง อวกาศ ขนม และดอกไม้ |
| `README.md` | ภาพรวม pipeline และวิธีติดตั้ง |
| `docs/USAGE.th.md` | คู่มือการใช้งานแต่ละขั้นตอนและข้อจำกัด |
| `check_setup.py` | ตรวจว่าพบ CLI หรือไม่ และแสดงคำสั่งตรวจ login โดยไม่เรียก AI |
| `tests/` | Regression tests ของ CLI, validation, UI, ธีม, ฟอนต์, JSON repair และ PDF บน Windows |

## 1. อัปโหลดภาพและกำหนด scope

`app.py` รับ JPG/PNG แล้วเก็บไฟล์อัปโหลดใน session เมื่อกด Start จะตรวจขนาดไม่เกิน
20 MB `generate_worksheets_from_image()` ใช้ Pillow แก้ทิศภาพตาม EXIF แปลงเป็น RGB
ย่อด้านยาวให้ไม่เกิน 2,400 พิกเซล และเตรียม PNG เพื่อส่งให้ AI

ไม่มี Tesseract หรือขั้นตอน OCR แยก แอปส่งภาพให้โมเดลผ่าน `codex exec --image`
โมเดลอ่านทั้งข้อความและบริบทของภาพเพื่อสร้างโจทย์ ภาพเบลอ/ตัวหนังสือเล็กยังอ่านผิดได้

`WorksheetScope` เก็บระดับชั้น จำนวนชุด ลำดับส่วน จำนวนข้อ ชื่อส่วน คำสั่งเพิ่มเติม
จำนวนบรรทัดเขียนตอบ และจำนวนหน้าตายตัว ปัจจุบันรองรับ 1–10 ชุด ไม่เกิน 100 ข้อต่อชุด
และรวมไม่เกิน 300 ข้อต่อคำขอ จำนวนหน้าเลือกได้ 1–20 และไม่เกินจำนวนข้อ
ทุกพาร์ตต้องจบในจำนวนหน้าที่เลือก ส่วนเฉลยแยกไฟล์และไม่รวมในจำนวนนี้

## 2. เรียก AI และรับ JSON

`codex_executable()` หา CLI จากค่าที่ผู้ใช้กำหนดก่อน แล้วลอง PATH และโฟลเดอร์ Desktop
`_run_json()` สร้างโฟลเดอร์ชั่วคราวสำหรับ schema, ภาพ และไฟล์คำตอบ แล้วเรียก subprocess
ด้วย `codex exec` โหมด read-only, ephemeral และ ignore-user-config
โฟลเดอร์ชั่วคราวถูกลบเมื่อจบคำขอหรือเกิด exception

schema มาจาก Pydantic `_strict_output_schema()` ทำสำเนา schema ลบ default
กำหนดทุก property เป็น required และปิด additionalProperties ก่อนส่งให้ Codex
`required` คือชื่อช่องที่โมเดลต้องส่งกลับ ไม่ใช่ค่าที่ผู้ใช้ต้องใส่ใน JSON ใบงาน

`generate_worksheets_from_image()` ใช้ prompt สำหรับเนื้อหาและ scope
แล้วรับ `summary`, `lesson` และ `worksheets` แต่ละชุดมี `version` และ array ทั้ง 4 ชนิด
ส่วนที่ไม่ได้เลือกเป็น array ว่าง `scope` ถูกแนบโดยแอปเอง

คำขอ AI แต่ละครั้งเป็นงานใหม่ ไม่ต่อประวัติในแชทนี้ โมเดลใช้ค่าเริ่มต้นของ CLI
หรือค่าจาก `WORKSHEET_MODEL` หากตั้งไว้ บัญชีที่ใช้คือบัญชี CLI ของเครื่องที่รันแอป
เครื่องอื่นที่เข้าเว็บเดียวกันก็เรียกผ่านเครื่องเซิร์ฟเวอร์นั้น

`_cli_error_message()` แยก error เช่น schema, quota, rate-limit, authentication,
model, CLI arguments และ connection โดยไม่แสดง log ดิบที่อาจมี prompt/ข้อมูลบัญชี

## 3. ตรวจและแก้ JSON

`validate_package()` ตรวจจำนวนชุดและ version ต่อเนื่อง จำนวนข้อแต่ละชนิด
ช่องว่าง ___ ในโจทย์เติมคำ ตัวเลือกปรนัย 4 ข้อที่ไม่ว่างและไม่ซ้ำ
ตัวอักษรเฉลย A/B/C/D ชนิดข้อมูล และความยาวข้อความ

โจทย์ทั่วไปตรวจข้อความซ้ำแบบ normalize ส่วนปรนัยตรวจทั้งคำถามและชุดตัวเลือก
โดยเรียงตัวเลือกก่อนเปรียบเทียบ การสลับลำดับตัวเลือกจึงไม่ทำให้โจทย์ซ้ำผ่านตรวจ
คำถามกว้าง ๆ เหมือนกันได้หากตัวเลือกเป็นโจทย์คนละชุดจริง

validation นี้ไม่ใช่เครื่องตรวจความหมายของภาษา โครงสร้างผ่านได้แม้เฉลยหรือ
ข้อสรุปทางไวยากรณ์จะผิด จึงยังต้องตรวจเนื้อหา AI ได้รับคำสั่งให้ตรวจความถูกต้อง
แต่ไม่ได้รับประกันว่าทุกข้อถูกโดยอัตโนมัติ

ปุ่มแก้ JSON ใช้ `repair_package_json()` ลบ code fence/comma ท้ายรายการ
เติม array ที่ไม่ได้เลือกซึ่งขาดอยู่ และปรับชนิดคำตอบที่แปลงได้แน่นอนก่อน
ถ้าข้อมูลผ่าน validation ก็ไม่เรียก AI ถ้ายังผิด จะส่ง draft และ scope ปัจจุบัน
ให้ Codex แก้ แล้วตรวจผลอีกครั้งก่อนแทนข้อมูลเดิม แอปเก็บฉบับก่อนแก้ล่าสุดให้ดาวน์โหลด

การซ่อมโดย AI ใช้เนื้อหาใน draft ไม่ได้แนบภาพต้นฉบับซ้ำ หากต้องเติมโจทย์จะอิง
หัวข้อเดิม จึงควรตรวจเทียบภาพเองหลังซ่อม

## 4. ธีม จินตนาการ ฟอนต์ และกริด

`generate_theme()` เป็นคำขอ AI แยกจากการสร้างโจทย์ รับ prompt ดีไซน์และ creativity
แล้วสร้าง name, description, title, css และ motif โจทย์ใน JSON ไม่ถูกสร้างใหม่

- `creativity` 0–100 เปลี่ยนคำสั่งใน prompt: ต่ำเน้นเรียบทางการ สูงเน้นธีมเด็ก
  เป็นการกำหนดแนวทางออกแบบ ไม่ใช่การตั้ง temperature ของ API
- `motif` คือชนิดรูปตกแต่ง: none, stars, bubbles, space, candy หรือ flowers
  AI เลือกประเภท แต่ SVG จริงมาจาก `motifs.html` ไม่ใช่รูปวาดใหม่ที่ AI สร้างขึ้น
- `background_grid` คือสวิตช์ของระบบ เปิด/ปิดได้ทันทีโดยไม่เรียก AI
- `heading_font` และ `body_font` คือฟอนต์ที่ผู้ใช้เลือก มีผลเหนือฟอนต์ใน CSS ของ AI

`validate_css()` อนุญาตเฉพาะ selector/property ที่กำหนด ไม่รับ scripts, URLs,
imports หรือ CSS ที่ซ่อน/เปลี่ยนโครงสร้างเอกสาร `make_theme_prominent()` เติมการตกแต่ง
พื้นฐานในองค์ประกอบสำคัญที่ AI ไม่ได้ตกแต่ง แต่ไม่ได้แทนทั้งธีมด้วยธีมคงที่

หัวกระดาษและเลเยอร์อยู่ใน `worksheet.html` กริดวาดด้วย gradient ซ้ำบน pseudo-element
หลังเนื้อหา ช่องโจทย์มีพื้นขาวคั่นเพื่อบังกริดและให้ตัวหนังสือชัด ฟอนต์และกริดถูกเก็บ
ลง `theme.json` เช่นเดียวกับ CSS, motif และระดับจินตนาการของธีมที่สร้างแล้ว

แถว motif ใช้ความสูงอัตโนมัติและจัดไอคอนกึ่งกลาง จึงไม่ล้นกรอบเมื่อธีมเพิ่ม padding
โครงหน้าเป็น template กลาง ความสร้างสรรค์จึงอยู่ในขอบเขตการตกแต่งและ motif ที่รองรับ
ยังไม่ใช่การให้ AI ออกแบบ layout เอกสารอิสระหรือสร้างภาพประกอบทุกแบบ

## 5. HTML, การแบ่งหน้า, PDF และ ZIP

`render_worksheet()` ใช้ Jinja เติมข้อมูลลง template โดย escape ข้อความโจทย์
จึงไม่ตีความข้อความผู้ใช้เป็น HTML executable CSS ที่ผ่านการตรวจจึงถูกใส่แบบ safe

`_student_pages()` เรียงโจทย์ตามพาร์ต ประมาณความสูงจากข้อความ ตัวเลือก และบรรทัดตอบ
แล้วแบ่งเป็นจำนวนหน้าที่กำหนดด้วย dynamic programming เพื่อกระจายภาระเนื้อหาสมดุล
หนึ่งหน้ามีหลายพาร์ตได้และหมายเลขข้อของแต่ละพาร์ตต่อเนื่อง ช่องโจทย์ใช้ flex
กระจายพื้นที่แนวตั้งถึงช่วงล่างของหน้า โดยเว้น footer

`_render_documents_async()` เปิด Chromium ผ่าน Playwright วัดความกว้าง/สูง
และการล้นจริง `_worksheet_candidates()` ลองความกระชับ 4 ระดับ ทุกระดับมีจำนวนหน้า
เท่าที่ผู้ใช้กำหนด ย่อหัวกระดาษและระยะก่อน ลดฟอนต์โจทย์ถึงขั้นต่ำ 10pt
และจัดตัวเลือกสั้นเป็น 4 คอลัมน์ หากยังไม่พอดีจะแจ้งให้ลดข้อ/ความยาว/บรรทัดตอบ
หรือเลือกหน้าใหม่ ไม่เพิ่มหน้าและไม่ตัดข้อทิ้ง
เฉลยใช้โหมด answers แยกและลดจำนวนคำตอบต่อ block เมื่อจำเป็น

PDF ใช้ US Letter 8.5 × 11 นิ้ว พร้อมพิมพ์สีพื้นหลัง Chromium ไม่โหลดเครือข่าย
และเปิด context แบบปิด JavaScript ของเอกสาร การวัด layout ทำจาก renderer ของแอป
บน Windows งานนี้ใช้ thread แยกกับ ProactorEventLoop เพื่อรองรับ subprocess ของ Playwright

preview และ PDF ใช้ HTML/CSS กลางเดียวกันและมีจำนวนหน้าตายตัว แต่ preview
ใช้ระดับความกระชับเบื้องต้น PDF ตรวจ overflow จริงและอาจย่อระยะ/ตัวอักษรเพิ่มเติม
จึงควรตรวจ PDF ที่ได้
ก่อนนำไปใช้ ฟอนต์ preview บนอุปกรณ์อื่นอาจ fallback แต่ PDF ใช้ฟอนต์บนเครื่องเซิร์ฟเวอร์

`create_pdf()` คืน bytes ของ PDF นักเรียนและเฉลยชุดละ 2 ไฟล์ `app.py` รวมด้วย zipfile
เพิ่ม `worksheets.json` และ `theme.json` เช่น 5 ชุดจะได้ 10 PDF และ 2 JSON
version ยังอยู่ในข้อมูลและชื่อไฟล์เพื่อระบุชุด แต่ไม่มีป้าย version ในหัว/ท้ายหน้า

## Session และการป้องกันดาวน์โหลด ZIP เก่า

Streamlit rerun โค้ดเมื่อผู้ใช้เปลี่ยน widget ข้อมูล editor, theme และ ZIP อยู่ใน
`st.session_state` ซึ่งไม่ได้เป็นฐานข้อมูลถาวร แอปคำนวณ SHA-256 จาก JSON, scope และธีม
เมื่อค่าใดเปลี่ยน รวมถึง lesson/คำสั่งพาร์ต/layout จะล้าง ZIP เก่าและให้สร้างใหม่ ส่วนรหัสธีมที่แสดงเป็น hash ย่อสำหรับ
เปรียบเทียบดีไซน์ ไม่ใช่ chat ID หรือข้อมูลยืนยันตัวตน

แอปยังไม่มีระบบบัญชีผู้ใช้หรือคิวงานของตัวเอง การเปิดใช้จากเครื่องอื่นผ่านเว็บ
ยังใช้บัญชี Codex และโควตาของเครื่องเซิร์ฟเวอร์ ควรเก็บ JSON/ZIP ที่ต้องการไว้ด้วยการดาวน์โหลด
คลังธีมที่กดบันทึกเป็นข้อมูลถาวรบนเซิร์ฟเวอร์ใน SQLite แยกจาก session ของใบงาน
