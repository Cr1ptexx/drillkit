"""Manual integration check using real Chromium; no AI call or quota use."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_workflow import sample_package
from drillkit.pdf_generator import create_pdf
from drillkit.theme_styles import DEFAULT_THEME

if __name__ == "__main__":
    output = ROOT / "tmp" / "pdfs"
    output.mkdir(parents=True, exist_ok=True)
    data = sample_package()
    for file in create_pdf(data):
        (output / file["filename"]).write_bytes(file["data"])
    theme = dict(DEFAULT_THEME, name="Space Mission", title="Grammar Galaxy", css='''
    .header { background-image: linear-gradient(120deg, #eef0ff, #faf1ff); border: 2px solid #6555a0; border-radius: 12px; padding: 12px; }
    .title { color: #453679; font-family: Georgia; font-size: 25pt; }
    .eyebrow { color: #6555a0; letter-spacing: 2px; }
    .section-title { color: #453679; background-color: #f3edff; border-left: 4px solid #8973bd; border-radius: 6px; }
    .question { border-bottom: 1px solid #ddd5eb; }
    .number { color: #6555a0; }
    ''')
    # Export a second independent design to test stylesheet substitution.
    for file in create_pdf(data, theme):
        if file["filename"] in {"Worksheet_Version_1.pdf", "Answer_Key_Version_1.pdf"}:
            (output / ("Space_" + file["filename"])).write_bytes(file["data"])
    print(json.dumps({"pdf_count": len(list(output.glob('*.pdf'))), "output": str(output)}))
