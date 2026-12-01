"""Server-wide theme library: one atomic SQLite transaction per mutation."""
from datetime import datetime, timezone
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4

from pydantic import Field
from drillkit.models import Record, Theme
from drillkit.theme_styles import validate_css


class SavedTheme(Record):
    schema_version: int = 1
    id: str
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=20)
    created_at: str
    updated_at: str
    theme: Theme


def checked_theme(value):
    theme = Theme.model_validate(value)
    validate_css(theme.css)
    from drillkit.worksheet_fonts import FONTS
    if any(name and name not in FONTS for name in (theme.heading_font, theme.body_font)):
        raise ValueError("ฟอนต์ในธีมไม่อยู่ในรายการที่รองรับ กรุณาเลือกฟอนต์ในแอปก่อนนำเข้า")
    return theme.model_dump()


def import_theme(text):
    if len(text.encode('utf-8')) > 200_000:
        raise ValueError("ไฟล์ธีมใหญ่เกิน 200 KB")
    data = json.loads(text)
    if isinstance(data, dict) and 'schema_version' in data:
        saved = SavedTheme.model_validate(data)
        if saved.schema_version != 1:
            raise ValueError("ไม่รองรับเวอร์ชันไฟล์ธีมนี้")
        checked_theme(saved.theme)
        return saved
    theme = Theme.model_validate(checked_theme(data))
    now = datetime.now(timezone.utc).isoformat()
    return SavedTheme(id=str(uuid4()), name=theme.name, description=theme.description,
                      created_at=now, updated_at=now, theme=theme)


class ThemeLibrary:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get('WORKSHEET_THEME_DB')
                         or Path(__file__).resolve().parents[1] / 'data' / 'themes.sqlite3')

    @contextmanager
    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                db.execute('CREATE TABLE IF NOT EXISTS themes (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
                yield db
        finally:
            db.close()

    def list(self):
        with self._connect() as db:
            rows = db.execute('SELECT id, payload FROM themes ORDER BY rowid DESC').fetchall()
        themes, errors = [], []
        for identity, payload in rows:
            try:
                saved = import_theme(payload)
                if saved.id != identity:
                    raise ValueError("ID ไม่ตรงกับรายการในคลัง")
                themes.append(saved)
            except (ValueError, TypeError):
                errors.append(f"ธีม {identity} เสียหรือไม่รองรับ สามารถลบรายการนี้ได้")
        return themes, errors

    def save(self, theme, name, description='', tags=None, identity=None):
        theme = Theme.model_validate(checked_theme(theme))
        now = datetime.now(timezone.utc).isoformat()
        identity = str(UUID(identity)) if identity else str(uuid4())
        with self._connect() as db:
            row = db.execute('SELECT payload FROM themes WHERE id=?', (identity,)).fetchone()
            created_at = import_theme(row[0]).created_at if row else now
            theme.name = name.strip()
            theme.description = description.strip() or theme.description
            saved = SavedTheme(id=identity, name=name, description=description, tags=tags or [],
                               created_at=created_at, updated_at=now, theme=theme)
            checked_theme(saved.theme)
            if any(not tag.strip() or len(tag) > 60 for tag in saved.tags):
                raise ValueError("แท็กต้องไม่ว่างและไม่เกิน 60 ตัวอักษร")
            db.execute('INSERT INTO themes(id,payload) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                       (saved.id, saved.model_dump_json()))
        return saved

    def delete(self, identity):
        with self._connect() as db:
            db.execute('DELETE FROM themes WHERE id=?', (identity,))
