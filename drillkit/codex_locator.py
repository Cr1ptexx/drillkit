"""Find Codex even when Streamlit was launched without the desktop app's PATH."""
import os
from pathlib import Path
import shutil


class GenerationError(RuntimeError):
    pass


def codex_executable():
    configured = os.environ.get("CODEX_BIN", "").strip().strip('"')
    if configured:
        candidate = Path(os.path.expandvars(configured)).expanduser()
        if candidate.is_file():
            return str(candidate.resolve())
        executable = shutil.which(configured)
        if executable:
            return executable
        raise GenerationError("CODEX_BIN ชี้ไปยังไฟล์ที่ไม่พบ กรุณาแก้พาธหรือลบค่านี้เพื่อให้ค้นหาอัตโนมัติ")

    executable = shutil.which("codex")
    if executable:
        return executable

    # Desktop installations have versioned bin folders; don't hard-code a build ID.
    roots = [Path.home() / "AppData" / "Local"]
    if os.environ.get("LOCALAPPDATA"):
        roots.insert(0, Path(os.environ["LOCALAPPDATA"]))
    candidates = []
    for root in dict.fromkeys(roots):
        try:
            bin_dir = root / "OpenAI" / "Codex" / "bin"
            for path in [bin_dir / "codex.exe", *bin_dir.glob("*/codex.exe")]:
                if path.is_file():
                    candidates.append((path.stat().st_mtime, str(path.resolve())))
        except OSError:
            continue
    if candidates:
        return max(candidates)[1]
    raise GenerationError(
        "ไม่พบ Codex CLI บนเครื่องที่รันแอป: ติดตั้ง Codex หรือกำหนด CODEX_BIN "
        "เป็นพาธไฟล์ codex.exe แล้วเปิดแอปใหม่"
    )
