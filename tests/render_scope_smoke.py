"""Visual QA fixtures for configurable structure and installed fonts; no AI."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PIL import Image, ImageDraw
from test_scope_fonts import custom_package
from drillkit.models import GeneratedPackage
from drillkit.pdf_generator import create_pdf
from drillkit.theme_styles import DEFAULT_THEME
from drillkit.worksheet_fonts import FONTS, font_preview
import io

if __name__ == "__main__":
    output = ROOT / "tmp" / "pdfs"
    output.mkdir(parents=True, exist_ok=True)
    theme = dict(DEFAULT_THEME, heading_font="Georgia", body_font="Comic Sans MS")
    for file in create_pdf(custom_package(), theme):
        if "Version_1" in file["filename"]:
            (output / ("scope-" + file["filename"])).write_bytes(file["data"])
    sheet = Image.new("RGB", (1000, 175 * len(FONTS)), "#eeeeee")
    for index, name in enumerate(FONTS):
        data = font_preview(name)
        if data:
            sheet.paste(Image.open(io.BytesIO(data)), (0, 175 * index))
    sheet.save(output / "font-gallery.png")
    schema = GeneratedPackage.model_json_schema()
    required = schema["$defs"]["GeneratedWorksheet"]["required"]
    assert set(required) == {"version", "fill_in_the_blanks", "multiple_choices", "true_false", "short_answers"}
    print("Saved visual fixtures; generation schema requires every question array.")
