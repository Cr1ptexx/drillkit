"""Local setup check; does not send requests or consume AI quota."""
from drillkit.ai_processing import codex_executable

if __name__ == "__main__":
    print("Codex:", codex_executable())
    print("Check sign-in: codex login status")
    print("Run tests: python -m unittest discover -s tests -v")

