"""The same data contract is used for generation and user-edited JSON."""
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

KINDS = ("fill_in_the_blanks", "multiple_choices", "true_false", "short_answers")
LABELS = dict(zip(KINDS, ("เติมคำ", "ปรนัย", "ถูก / ผิด", "เขียนตอบ / รูปแบบกำหนดเอง")))
TITLES = dict(zip(KINDS, ("Fill in the blanks", "Choose the correct answer", "True or false", "Written response")))


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Blank(Record):
    q: str = Field(min_length=1, max_length=220)
    a: str = Field(min_length=1, max_length=100)


class Choice(Record):
    q: str = Field(min_length=1, max_length=220)
    options: list[str]
    answer: Literal["A", "B", "C", "D"]


class TrueFalse(Record):
    q: str = Field(min_length=1, max_length=220)
    answer: Literal["True", "False"]


class WrittenAnswer(Record):
    q: str = Field(min_length=1, max_length=500)
    a: str = Field(min_length=1, max_length=800)


class SectionSpec(Record):
    kind: Literal["fill_in_the_blanks", "multiple_choices", "true_false", "short_answers"]
    count: int = Field(ge=1, le=50)
    title: str = Field(min_length=1, max_length=100)
    student_instruction: str = Field(default="", max_length=600)


class LessonRow(Record):
    label: str = Field(default="", max_length=200)
    explanation: str = Field(default="", max_length=800)
    example: str = Field(default="", max_length=500)


class LessonBlock(Record):
    kind: Literal["paragraph", "bullets", "rule", "table"] = "paragraph"
    title: str = Field(default="", max_length=150)
    text: str = Field(default="", max_length=2000)
    items: list[str] = Field(default_factory=list, max_length=20)
    rows: list[LessonRow] = Field(default_factory=list, max_length=15)

    @model_validator(mode="after")
    def check_content(self):
        if any(not item.strip() or len(item) > 800 for item in self.items):
            raise ValueError("แต่ละ bullet ต้องไม่ว่างและยาวไม่เกิน 800 ตัวอักษร")
        if self.kind == "bullets" and not self.items:
            raise ValueError("บล็อกรายการต้องมีอย่างน้อยหนึ่ง bullet")
        if self.kind in {"rule", "table"} and (not self.rows or any(
                not (r.label or r.explanation or r.example) for r in self.rows)):
            raise ValueError("บล็อกกฎ/ตารางต้องมีแถวข้อมูลที่ไม่ว่าง")
        return self


class Lesson(Record):
    title: str = Field(default="", max_length=150)
    intro: str = Field(default="", max_length=1200)
    blocks: list[LessonBlock] = Field(default_factory=list, max_length=12)


def legacy_lesson(summary):
    return Lesson(blocks=[LessonBlock(text=summary)])


class WorksheetScope(Record):
    grade: str = Field(default="Grade 4–5", min_length=1, max_length=100)
    versions: int = Field(default=5, ge=1, le=10)
    sections: list[SectionSpec] = Field(default_factory=lambda: [
        SectionSpec(kind="fill_in_the_blanks", count=15, title=TITLES["fill_in_the_blanks"]),
        SectionSpec(kind="multiple_choices", count=15, title=TITLES["multiple_choices"]),
    ])
    instructions: str = Field(default="", max_length=4000)
    answer_lines: int = Field(default=3, ge=1, le=6)
    pages_per_version: int = Field(default=4, ge=1, le=20)

    @model_validator(mode="after")
    def check_structure(self):
        kinds = [s.kind for s in self.sections]
        if not kinds or len(kinds) != len(set(kinds)):
            raise ValueError("เลือกอย่างน้อย 1 รูปแบบ และไม่เลือกรูปแบบซ้ำ")
        total = sum(s.count for s in self.sections)
        if self.pages_per_version > total:
            raise ValueError("จำนวนหน้าต้องไม่มากกว่าจำนวนข้อในชุด")
        if total > 100 or total * self.versions > 300:
            raise ValueError("รองรับไม่เกิน 100 ข้อต่อชุด และรวมไม่เกิน 300 ข้อต่อครั้ง")
        return self


class Worksheet(Record):
    version: int
    fill_in_the_blanks: list[Blank]
    multiple_choices: list[Choice]
    true_false: list[TrueFalse] = Field(default_factory=list)
    short_answers: list[WrittenAnswer] = Field(default_factory=list)


class WorksheetPackage(Record):
    schema_version: Literal[2] = 2
    summary: str = Field(min_length=1, max_length=800)
    worksheets: list[Worksheet]
    scope: WorksheetScope | None = None
    lesson: Lesson | None = None
    lesson_visibility: Literal["first", "all", "hidden"] = "first"

    @model_validator(mode="after")
    def migrate_lesson(self):
        # Structured lesson is authoritative once present; summary is legacy metadata.
        if self.lesson is None:
            self.lesson = legacy_lesson(self.summary)
        return self


class GeneratedWorksheet(Worksheet):
    true_false: list[TrueFalse]
    short_answers: list[WrittenAnswer]


class GeneratedPackage(Record):
    summary: str = Field(min_length=1, max_length=800)
    worksheets: list[GeneratedWorksheet]
    lesson: Lesson | None = None


class DesignTheme(Record):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=500)
    title: str = Field(min_length=1, max_length=60)
    css: str = Field(min_length=1, max_length=16000)
    motif: Literal["none", "stars", "bubbles", "space", "candy", "flowers"] = "none"


class Theme(DesignTheme):
    heading_font: str | None = None
    body_font: str | None = None
    background_grid: bool = False
    creativity: int = Field(default=50, ge=0, le=100)
    lesson_layout: Literal["single", "two_columns", "cards"] = "single"


def validate_package(data, scope=None):
    package = WorksheetPackage.model_validate(data)
    expected = WorksheetScope.model_validate(scope) if scope is not None else (package.scope or WorksheetScope())
    if len(package.worksheets) != expected.versions or sorted(w.version for w in package.worksheets) != list(range(1, expected.versions + 1)):
        raise ValueError(f"ต้องมีใบงาน {expected.versions} ชุด โดย version เป็น 1–{expected.versions} ไม่ซ้ำกัน")
    counts = {s.kind: s.count for s in expected.sections}
    seen = set()
    for ws in package.worksheets:
        for kind in KINDS:
            if len(getattr(ws, kind)) != counts.get(kind, 0):
                raise ValueError(f"Version {ws.version}: {LABELS[kind]} ต้องมี {counts.get(kind, 0)} ข้อ")
        for kind in KINDS:
            for item in getattr(ws, kind):
                normalized = re.sub(r"[\W_]+", "", item.q.casefold())
                # Choices are part of a multiple-choice task: generic stems such
                # as "Which sentence is correct?" can be reused when the choices
                # create genuinely different questions. Sort them so reordering
                # the same choices does not evade duplicate detection.
                if kind == "multiple_choices":
                    options = tuple(sorted(re.sub(r"[\W_]+", "", option.casefold())
                                           for option in item.options))
                    key = (kind, normalized, options)
                else:
                    key = ("question", normalized)
                if key in seen:
                    raise ValueError(f"พบโจทย์ซ้ำ: {item.q}")
                seen.add(key)
        for item in ws.fill_in_the_blanks:
            if "___" not in item.q:
                raise ValueError(f"Version {ws.version}: โจทย์เติมคำต้องมี ___")
        for item in ws.multiple_choices:
            values = [o.strip().casefold() for o in item.options]
            if (len(values) != 4 or len(set(values)) != 4
                    or any(not o.strip() or len(o) > 90 for o in item.options)):
                raise ValueError(f"Version {ws.version}: ตัวเลือกต้องมี 4 ข้อ ไม่ว่าง ไม่ซ้ำ และยาวไม่เกิน 90 ตัวอักษร")
    package.scope = expected
    return package

