"""Opt-in live connectivity check. Uses the signed-in account's Codex quota."""
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageDraw
from drillkit.ai_processing import _run_json, generate_theme

if __name__ == "__main__":
    picture = Image.new("RGB", (700, 180), "white")
    ImageDraw.Draw(picture).text((30, 50), "English lesson: The cat sleeps on the mat.", fill="black", font_size=24)
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    schema = {"type": "object", "properties": {"animal": {"type": "string"}},
              "required": ["animal"], "additionalProperties": False}
    answer = _run_json("Read the attached image. Return the animal mentioned, lowercase English. Do not use any tools or commands.", schema, buffer.getvalue())
    assert answer["animal"] == "cat", answer
    print("PASS: signed-in Codex read the attached image and returned schema JSON", flush=True)
    theme = generate_theme("Space explorers, soft lavender, clean readable type, rounded mission headers")
    output = Path(__file__).resolve().parents[1] / "tmp" / "live-theme.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(theme, indent=2, ensure_ascii=False), encoding="utf-8")
    print("PASS: generated a new theme and validated CSS", flush=True)
