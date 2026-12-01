"""Curated installed fonts: no font downloads or redistribution required."""
import io
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

FONTS = {
    "Arial": ("ทางการ · เรียบง่าย", "arial.ttf"),
    "Calibri": ("ทางการ · เอกสารสมัยใหม่", "calibri.ttf"),
    "Cambria": ("ทางการ · แบบหนังสือ", "cambria.ttc"),
    "Candara": ("ทางการ · โปร่ง อ่านง่าย", "Candara.ttf"),
    "Corbel": ("ทางการ · Sans serif", "corbel.ttf"),
    "Century Gothic": ("ทางการ · ทรงเรขาคณิต", "GOTHIC.TTF"),
    "Georgia": ("ทางการ · มีเชิง", "georgia.ttf"),
    "Gadugi": ("ทางการ · รองรับหลายภาษา", "gadugi.ttf"),
    "Segoe UI": ("ทางการ · ร่วมสมัย", "segoeui.ttf"),
    "Times New Roman": ("ทางการ · แบบตำรา", "times.ttf"),
    "Verdana": ("ทางการ · ตัวกว้าง", "verdana.ttf"),
    "Bahnschrift": ("ร่วมสมัย · ตัวพาดหัว", "bahnschrift.ttf"),
    "Consolas": ("เป็นกันเอง · ตัวอักษรคงที่", "consola.ttf"),
    "Trebuchet MS": ("เป็นกันเอง · เรียบสะอาด", "trebuc.ttf"),
    "Comic Sans MS": ("เป็นกันเอง · คล้ายตัวเขียน", "comic.ttf"),
    "Segoe Print": ("เป็นกันเอง · ลายมือ เหมาะกับหัวข้อ", "segoepr.ttf"),
}


def font_path(name):
    if name not in FONTS:
        raise ValueError("ฟอนต์ที่เลือกไม่อยู่ในรายการ")
    path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / FONTS[name][1]
    return path if path.is_file() else None


def font_preview(name):
    path = font_path(name)
    if path is None:
        return None
    image = Image.new("RGB", (1000, 175), "#ffffff")
    draw = ImageDraw.Draw(image)
    draw.text((18, 12), name, fill="#164b59", font=ImageFont.truetype(str(path), 30))
    draw.text((18, 58), "English Adventure!  Aa Bb Gg  0123456789", fill="#202c37", font=ImageFont.truetype(str(path), 27))
    draw.text((18, 112), "1. The curious fox jumps over the fence.", fill="#202c37", font=ImageFont.truetype(str(path), 25))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def font_css(theme):
    css = []
    for key, selector in [("body_font", ".sheet, .sheet .eyebrow, .sheet .topic, .sheet .student-info, .sheet .question, .sheet .number, .sheet .options, .sheet .option, .sheet .answer, .sheet .footer, .sheet .lesson-review, .sheet .lesson-block, .sheet .section-instruction"),
                          ("heading_font", ".sheet .title, .sheet .section-title, .sheet .lesson-heading")]:
        name = theme.get(key)
        if name:
            if name not in FONTS:
                raise ValueError("ฟอนต์ที่เลือกไม่อยู่ในรายการ")
            css.append(f'{selector} {{ font-family: "{name}", Arial, sans-serif !important; }}')
    return "\n".join(css)
