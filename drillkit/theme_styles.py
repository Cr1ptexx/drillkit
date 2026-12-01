"""Allow cosmetic CSS only; AI never supplies executable templates."""
import re
import tinycss2

DEFAULT_THEME = {
    "name": "Ocean classroom", "description": "Clean blue print theme",
    "title": "English Adventure",
    "css": ".header { border-bottom: 3px solid #236878; } .title { color: #164b59; } .section-title { background-color: #eaf5f6; color: #164b59; border-left: 4px solid #236878; } .number { color: #236878; }",
}
SELECTORS = {".sheet", ".header", ".eyebrow", ".title", ".topic", ".student-info",
             ".section-title", ".question", ".number", ".options", ".option",
             ".footer", ".answer", ".answer-grid", ".theme-motif", ".lesson-review",
             ".lesson-block", ".lesson-heading", ".lesson-example", ".section-instruction"}
PROPERTIES = set("color background-color background-image background-size background-position background-repeat border border-top border-bottom border-left border-right border-color border-style border-width border-radius box-shadow font-family font-weight font-style font-size letter-spacing text-align text-transform padding padding-top padding-bottom padding-left padding-right margin-bottom".split())
FUNCTIONS = {"rgb", "rgba", "hsl", "hsla", "linear-gradient", "radial-gradient", "repeating-linear-gradient", "repeating-radial-gradient"}


def validate_css(css):
    if re.search(r"[<>\\]|url\s*\(|expression\s*\(|@", css, re.I):
        raise ValueError("ธีมมี CSS ที่ไม่รองรับ (ลิงก์ภายนอก / import / markup)")
    rules = tinycss2.parse_stylesheet(css, skip_comments=True, skip_whitespace=True)
    if not rules:
        raise ValueError("ธีมไม่มี CSS")

    def check_tokens(tokens):
        for token in tokens:
            if token.type in {"error", "url", "{} block", "[] block"}:
                raise ValueError("CSS ไม่ถูกต้อง")
            if token.type == "function":
                if token.lower_name not in FUNCTIONS:
                    raise ValueError("ธีมใช้ CSS function ที่ไม่รองรับ")
                check_tokens(token.arguments)

    for rule in rules:
        if rule.type != "qualified-rule" or tinycss2.serialize(rule.prelude).strip() not in SELECTORS:
            raise ValueError("ธีมใช้ selector ที่ไม่รองรับ กรุณาสร้างธีมใหม่")
        for declaration in tinycss2.parse_declaration_list(rule.content, skip_comments=True, skip_whitespace=True):
            if declaration.type != "declaration" or declaration.lower_name not in PROPERTIES or declaration.important:
                raise ValueError("ธีมมี style ที่อาจเปลี่ยนโครงสร้างใบงาน กรุณาสร้างธีมใหม่")
            check_tokens(declaration.value)
            if declaration.lower_name == "font-size":
                values = [t for t in declaration.value if t.type != "whitespace"]
                if (len(values) != 1 or values[0].type != "dimension"
                        or values[0].lower_unit not in {"pt", "px"}):
                    raise ValueError("ขนาดฟอนต์ต้องเป็น pt หรือ px")
                points = values[0].value * (0.75 if values[0].lower_unit == "px" else 1)
                selector = tinycss2.serialize(rule.prelude).strip()
                minimum = 10 if selector in {".question", ".option", ".sheet"} else 8
                maximum = 30 if selector == ".title" else 16
                if not minimum <= points <= maximum:
                    raise ValueError("ขนาดฟอนต์ในธีมเล็กหรือใหญ่เกินไปสำหรับใบงาน")
            for token in declaration.value:
                if token.type in {"dimension", "number", "percentage"} and token.value < 0:
                    raise ValueError("ธีมต้องไม่ใช้ระยะติดลบ")
    return css


def make_theme_prominent(css):
    """Require visible theme changes on the same classes printed in the PDF."""
    validate_css(css)
    rules = tinycss2.parse_stylesheet(css, skip_comments=True, skip_whitespace=True)
    styles = {}
    palette = []
    for rule in rules:
        selector = tinycss2.serialize(rule.prelude).strip()
        declarations = tinycss2.parse_declaration_list(rule.content, skip_comments=True, skip_whitespace=True)
        styles.setdefault(selector, set()).update(d.lower_name for d in declarations if d.type == "declaration")
        palette.extend(re.findall(r"#[0-9a-fA-F]{3,6}\b", tinycss2.serialize(rule.content)))

    def color_stats(hex_color):
        value = hex_color.lstrip("#")
        if len(value) == 3:
            value = "".join(char * 2 for char in value)
        rgb = tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))
        hi, lo = max(rgb), min(rgb)
        saturation = 0 if hi == 0 else (hi - lo) / hi
        luminance = sum(channel * weight for channel, weight in zip(rgb, (.2126, .7152, .0722)))
        return saturation, luminance

    palette = [color for color in palette if len(color.lstrip("#")) in {3, 6}]
    usable = [color for color in palette if color_stats(color)[1] < 225]
    accent = max(usable, key=lambda color: color_stats(color)[0]) if usable else "#5B46A5"
    pale = next((color for color in palette if color_stats(color)[1] > 235), "#F2EEFA")
    additions = []
    needed = {
        ".header": ("background-color", "border-bottom"),
        ".title": ("color",),
        ".section-title": ("background-color", "border-left"),
        ".question": ("background-color", "border-bottom", "border-left"),
        ".number": ("color", "background-color", "border"),
    }
    fallbacks = {
        ".header": f"background-color: {pale}; border-bottom: 3px solid {accent}",
        ".title": f"color: {accent}",
        ".section-title": f"background-color: {pale}; border-left: 5px solid {accent}",
        ".question": f"border-bottom: 1px solid {accent}",
        ".number": f"color: {accent}",
    }
    for selector, indicators in needed.items():
        if not styles.get(selector, set()).intersection(indicators):
            additions.append(f"{selector} {{ {fallbacks[selector]}; }}")
    result = css.rstrip() + "\n" + "\n".join(additions)
    validate_css(result)
    return result

