"""Shared print/preview HTML with escaped content and deterministic pagination."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from math import ceil

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.async_api import async_playwright

from drillkit.models import Lesson, Theme, WorksheetScope, legacy_lesson, validate_package
from drillkit.theme_styles import DEFAULT_THEME, validate_css
from drillkit.worksheet_fonts import font_css

ENV = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                  autoescape=select_autoescape(["html"]))


def _student_pages(worksheet, scope, target, compact, lesson=None, visibility="first", layout="single"):
    """Partition ordered tasks into exactly N pages, balancing estimated height.

    A page may contain multiple parts; no part boundary forces an extra page.
    """
    tasks, weights = [], []
    for part, section in enumerate(scope.sections, 1):
        for index, item in enumerate(worksheet.get(section.kind, [])):
            task = dict(kind=section.kind, title=section.title, instruction=section.student_instruction,
                        part=part, item=item, start=index)
            tasks.append(task)
            weight = 1 + ceil(len(item['q'].replace('___', '_______________')) / 85)
            if section.kind == 'multiple_choices':
                short = compact > 0 and all(len(option) <= 18 for option in item['options'])
                weight += 1 if short else 2 * ceil(max(map(len, item['options'])) / 42)
            elif section.kind == 'true_false':
                weight += 1
            elif section.kind == 'short_answers':
                weight += scope.answer_lines
            weights.append(weight)
    n = len(tasks)
    if not 1 <= target <= n:
        raise ValueError('จำนวนหน้าต้องอยู่ระหว่าง 1 และจำนวนข้อทั้งหมด')
    prefix = [0]
    for weight in weights:
        prefix.append(prefix[-1] + weight)
    direction_prefix = [0]
    for i, task in enumerate(tasks):
        extra = ceil(len(task['instruction']) / 70) if i == 0 or task['kind'] != tasks[i-1]['kind'] else 0
        direction_prefix.append(direction_prefix[-1] + extra)
    breaks = [0] * (n + 1)
    for i in range(1, n):
        breaks[i + 1] = breaks[i] + (tasks[i]['kind'] != tasks[i - 1]['kind'])

    def cost(start, end):
        return prefix[end] - prefix[start] + 2 * (1 + breaks[end] - breaks[start + 1])

    dp = [[float('inf')] * (n + 1) for _ in range(target + 1)]
    back = [[0] * (n + 1) for _ in range(target + 1)]
    dp[0][0] = 0
    review_weight = 0
    if lesson and visibility != 'hidden':
        review_weight = ceil(len(lesson.intro) / 85)
        for block in lesson.blocks:
            review_weight += 2 + ceil(len(block.text) / 85) + sum(ceil(len(i) / 85) for i in block.items)
            review_weight += sum(1 + ceil((len(r.label) + len(r.explanation) + len(r.example)) / 70) for r in block.rows)
        if layout == 'two_columns':
            review_weight = ceil(review_weight * .7)
    for count in range(1, target + 1):
        for end in range(count, n + 1):
            for start in range(count - 1, end):
                heading_weight = review_weight if count == 1 or visibility == 'all' else 0
                instruction_weight = direction_prefix[end] - direction_prefix[start]
                if start and tasks[start]['kind'] == tasks[start-1]['kind']:
                    instruction_weight += ceil(len(tasks[start]['instruction']) / 70)
                score = max(dp[count - 1][start], cost(start, end) + heading_weight + instruction_weight)
                if score < dp[count][end]:
                    dp[count][end], back[count][end] = score, start
    ranges, end = [], n
    for count in range(target, 0, -1):
        start = back[count][end]
        ranges.append((start, end))
        end = start
    pages = []
    for start, end in reversed(ranges):
        blocks = []
        for task in tasks[start:end]:
            if not blocks or blocks[-1]['kind'] != task['kind']:
                blocks.append(dict(kind=task['kind'], title=task['title'], part=task['part'],
                                   instruction=task['instruction'], continued=task['start'] > 0,
                                   start=task['start'], items=[]))
            blocks[-1]['items'].append(task['item'])
        pages.append(dict(kind='worksheet', blocks=blocks))
    return pages


def render_worksheet(worksheet, summary, theme=None, answers=False, per_page=8, scope=None, page_target=None, compact=0,
                     lesson=None, lesson_visibility="first"):
    theme = Theme.model_validate(theme or DEFAULT_THEME).model_dump()
    validate_css(theme["css"])
    scope = WorksheetScope.model_validate(scope) if scope is not None else WorksheetScope()
    lesson = Lesson.model_validate(lesson) if lesson is not None else legacy_lesson(summary)
    pages = []
    if answers:
        blocks = []
        for part, section in enumerate(scope.sections, 1):
            items = worksheet.get(section.kind, [])
            size = min(15, per_page * 2) if section.kind != "short_answers" else min(4, per_page)
            for start in range(0, len(items), size):
                blocks.append({"title": section.title, "part": part, "items": items[start:start + size], "start": start})
        pages = [{"kind": "answers", "blocks": blocks[i:i + 2]} for i in range(0, len(blocks), 2)]
    else:
        pages = _student_pages(worksheet, scope, page_target or scope.pages_per_version, compact,
                               lesson, lesson_visibility, theme['lesson_layout'])
    return ENV.get_template("worksheet.html").render(
        worksheet=worksheet, summary=summary, theme=theme, pages=pages,
        answers=answers, scope=scope, font_css=font_css(theme), compact=compact,
        lesson=lesson, lesson_visibility=lesson_visibility,
    )


def _render_documents(documents):
    import asyncio
    import sys
    # Sync Playwright creates its own loop from the process-wide policy, ignoring
    # set_event_loop() in this thread. Run Async Playwright on our explicit loop
    # instead, without changing Streamlit's global SelectorEventLoopPolicy.
    loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_render_documents_async(documents))
    finally:
        try:
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.run_until_complete(loop.shutdown_default_executor())
        finally:
            loop.close()


async def _render_documents_async(documents):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            context = await browser.new_context(java_script_enabled=False, offline=True)

            async def block_request(route):
                await route.abort()

            await context.route("**/*", block_request)
            page = await context.new_page()
            files = []
            for filename, candidates in documents:
                iterator = iter(candidates)
                html = next(iterator, None)
                while html is not None:
                    await page.set_content(html, wait_until="load")
                    await page.evaluate("document.fonts.ready")
                    overflow = await page.locator(".sheet").evaluate_all("""els => els.filter(e => {
                        const footer = e.querySelector('.footer').getBoundingClientRect();
                        const list = e.querySelector('.question-list');
                        return e.scrollHeight > e.clientHeight + 2 || e.scrollWidth > e.clientWidth + 2 ||
                          (list && list.scrollHeight > list.clientHeight + 2) ||
                          [...e.querySelectorAll('.lesson-block, .lesson-review, .section-instruction, td')].some(c =>
                            c.scrollWidth > c.clientWidth + 2 || c.getBoundingClientRect().bottom > footer.top - 8) ||
                          [...e.children].filter(c => !c.classList.contains('footer')).some(c =>
                            c.getBoundingClientRect().bottom > footer.top - 8);
                    }).map(e => e.dataset.kind)""")
                    if not overflow:
                        break
                    try:
                        html = iterator.send(set(overflow)) if hasattr(iterator, "send") else next(iterator)
                    except StopIteration:
                        html = None
                if html is None:
                    count = await page.locator('.sheet').count()
                    raise ValueError(f"จัด {filename} ภายใน {count} หน้าที่กำหนดไม่ได้โดยให้อ่านชัด กรุณาย่อคำอธิบาย ลดบล็อก เปลี่ยน layout หรือลดจำนวนข้อ/ความยาว/บรรทัดเขียนตอบ หรือเลือกจำนวนหน้าใหม่ ระบบไม่ได้เพิ่มหน้าให้อัตโนมัติ")
                files.append({"filename": filename, "data": await page.pdf(
                    format="Letter", print_background=True, prefer_css_page_size=True,
                    margin={"top": "0in", "bottom": "0in", "left": "0in", "right": "0in"},
                )})
            return files
        finally:
            await browser.close()


def _worksheet_candidates(ws, summary, theme, scope, answers=False, lesson=None, lesson_visibility="first"):
    scope = WorksheetScope.model_validate(scope)
    if answers:
        # Answer keys use denser rows, but long answers may need a smaller
        # block size. Try progressively more pages until the content fits.
        for per_page in range(8, 0, -1):
            yield render_worksheet(ws, summary, theme, answers=True,
                                   per_page=per_page, scope=scope, lesson=lesson, lesson_visibility=lesson_visibility)
        return
    # All candidates have the exact requested count. Only spacing/typography
    # and the placement of part boundaries may change, never the page count.
    for compact in range(4):
        yield render_worksheet(ws, summary, theme, scope=scope, compact=compact,
                               lesson=lesson, lesson_visibility=lesson_visibility)


def create_pdf(json_data, theme=None):
    data = validate_package(json_data).model_dump()
    documents = []
    for ws in data["worksheets"]:
        documents.append((f"Worksheet_Version_{ws['version']}.pdf",
                          _worksheet_candidates(ws, data["summary"], theme, data["scope"],
                                                lesson=data['lesson'], lesson_visibility=data['lesson_visibility'])))
        documents.append((f"Answer_Key_Version_{ws['version']}.pdf",
                          _worksheet_candidates(ws, data["summary"], theme, data["scope"], answers=True,
                                                lesson=data['lesson'], lesson_visibility=data['lesson_visibility'])))
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(_render_documents, documents).result()

