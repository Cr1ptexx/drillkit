<div align="center">

# 📝 drillkit

**Turn a photo of a textbook page into printable drill worksheets and answer keys.**

Streamlit app that turns images into printable drill worksheets with AI: generate, validate JSON, theme, export PDF.<br/>
Versioned JSON schema + SQLite theme library for reusable content.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-app-FF4B4B?logo=streamlit&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063?logo=pydantic&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-theme%20library-003B57?logo=sqlite&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-PDF-2EAD33?logo=playwright&logoColor=white)
![Tests](https://img.shields.io/badge/tests-46%20passing-brightgreen)
![Use](https://img.shields.io/badge/use-personal-lightgrey)

[Pipeline](#pipeline) · [Highlights](#highlights) · [Quick start](#quick-start) · [Development story](#development-story) · [Docs](#docs)

</div>

---

## At a glance

| | |
| --- | --- |
| **Input** | JPG / PNG of source material, grade level, number of sets, question types and counts |
| **Output** | ZIP with student PDFs, answer-key PDFs, `worksheets.json` and `theme.json` |
| **Question types** | Fill in the blanks · Multiple choice · True / False · Short answer |
| **AI** | Codex CLI, called locally with strict JSON output. No API keys in the code |
| **Storage** | Session state for worksheets, SQLite for saved themes |

## Pipeline

```mermaid
flowchart LR
    subgraph content["Content"]
        A["Images<br/>JPG / PNG"] --> B["Preprocess<br/>Pillow"]
        B --> C["LLM extraction<br/>Codex CLI → JSON"]
        C --> D["Repair<br/>json_repair.py"]
        D --> E{"Validate<br/>Pydantic schema v2<br/>+ quality checks"}
        E -- fail --> R["Review & edit<br/>JSON editor"]
        R --> D
    end

    subgraph design["Design"]
        T["Design prompt"] --> U["LLM theme<br/>CSS + motif"]
        U --> V["CSS allowlist check"]
        L[("Theme library<br/>SQLite")] <--> V
    end

    E -- pass --> W["Render<br/>Jinja HTML"]
    V --> W
    W --> X["Layout & overflow check<br/>Chromium"]
    X --> Y["Export<br/>PDF + JSON + theme → ZIP"]
```

| Stage | What happens | Code |
| --- | --- | --- |
| Ingest | Fix EXIF rotation, convert to RGB, resize to ≤ 2,400 px | `drillkit/ai_processing.py` |
| Extract | LLM reads the image and returns JSON constrained by a strict output schema | `drillkit/ai_processing.py` |
| Repair | Fix trailing commas, code fences, missing arrays and safe type casts locally; call the LLM only if still invalid | `drillkit/json_repair.py` |
| Validate | Pydantic models check structure and counts per scope; normalized duplicate detection; older JSON is upgraded to schema v2 without data loss | `drillkit/models.py`, `drillkit/content_flows.py` |
| Theme | LLM proposes CSS, restricted to an allowlist; themes can be saved, searched and exported from a SQLite library | `drillkit/theme_styles.py`, `drillkit/theme_library.py` |
| Render | Jinja builds worksheet and answer-key HTML; Chromium measures overflow and adjusts spacing without changing page count | `drillkit/pdf_generator.py` |
| Export | One ZIP per run with student PDFs, answer keys, `worksheets.json` and `theme.json` | `app.py` |

Nothing reaches the PDF until it passes validation, and a failed AI call keeps the previous data intact.

## Highlights

- 🧱 **Schema first.** Every AI response is parsed into Pydantic models (schema v2). Older JSON is upgraded automatically without losing content.
- 🩹 **Repair before retry.** Broken JSON is fixed locally first. The LLM is called again only when local repair isn't enough, which saves quota.
- 🚦 **Validation gate.** Question counts, blanks, choices and normalized duplicates are checked. PDF export stays blocked until everything passes.
- 🎨 **On-demand themes.** Describe a style and pick a creativity level (0–100). Generated CSS is limited to a safe allowlist; good themes go into a searchable SQLite library.
- 📐 **Fixed page count.** Chromium measures real overflow and tightens spacing and type down to 10 pt. It never cuts questions or adds pages.
- 🧪 **Tested without quota.** 46 unit tests mock the AI calls; smoke tests render real PDFs offline.

## Tech stack

| Layer | Tools |
| --- | --- |
| UI | Streamlit, pandas (`st.data_editor`) |
| AI | Codex CLI (`codex exec`), strict output schema |
| Data | Pydantic v2, JSON, SQLite |
| Rendering | Jinja2, Playwright (Chromium), tinycss2, Pillow |
| Testing | unittest, offline render smoke tests |

## Quick start

Requires Python 3.11+ and [Codex CLI](https://learn.chatgpt.com/docs/cli) signed in on the machine that runs the app (Windows).

```powershell
codex login
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Optional environment variables:

| Variable | Purpose |
| --- | --- |
| `CODEX_BIN` | Path to `codex.exe` if it isn't found automatically |
| `WORKSHEET_MODEL` | Model name to use instead of the CLI default |
| `WORKSHEET_THEME_DB` | Location of the SQLite theme library (default `data/themes.sqlite3`) |

### Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v   # mocked AI, no quota
.\.venv\Scripts\python.exe tests/render_smoke.py              # real PDF, no AI
```

## Project structure

```text
drillkit/
├── app.py                  # Streamlit entry point: 5-step flow, session state, ZIP export
├── check_setup.py          # Checks that Codex CLI is found (no AI call)
├── requirements.txt
├── drillkit/               # Application package
│   ├── ai_processing.py    # Image prep + Codex CLI calls with strict JSON schema
│   ├── codex_locator.py    # Finds the Codex executable
│   ├── json_repair.py      # Local JSON repair before any AI retry
│   ├── models.py           # Pydantic data models + validate_package()
│   ├── content_flows.py    # Duplicate checks, AI review proposals, fingerprints
│   ├── flow_ui.py          # Lesson editor, instruction review, theme library UI
│   ├── theme_styles.py     # CSS allowlist validation
│   ├── theme_library.py    # SQLite theme library, import/export
│   ├── worksheet_fonts.py  # Font catalog and previews
│   ├── pdf_generator.py    # Pagination, Chromium overflow checks, PDF output
│   └── templates/          # worksheet.html + motifs.html (Jinja)
├── tests/                  # Unit tests (test_*.py) and render smoke tests (*_smoke.py)
└── docs/                   # System guide and full usage manual (Thai)
```

## Development story

**Why I built it.** I regularly needed drill worksheets for teaching, and most of the time went into
reformatting material I found online by hand, not into the questions themselves. drillkit started
(September 2025) as a way to automate that busywork for personal use. At the time I had just learned
Streamlit basics, how to call LLM services with an API key, and some FastAPI.

**v1: Gemini free tier over HTTP.** The first version had roughly the same flow as today, but sent raw
HTTP requests to the free Gemini API. It did not hold up:
- Requests failed often because the free tier was overloaded, so some runs produced no questions at all.
- The questions that did come back had grammar mistakes.
- The worksheet designs looked generic and unpolished.

**v2: Codex CLI and a real pipeline.** I moved generation to Codex CLI, which gave noticeably
better output. More importantly, I stopped treating the model's answer as final
and designed a pipeline around it: strict output schema → local JSON repair → Pydantic validation and
duplicate checks → render only what passes. Designing that pipeline until it ran reliably is the part
I'm proudest of.

**What I dropped.** Earlier, themes were fixed templates prepared in advance (`theme_1`, `theme_2`).
I replaced them with themes generated on demand from a design prompt, checked against a CSS allowlist,
and saved to a SQLite library only when worth keeping.

**How it was built.** I made about 70% of the design and architecture decisions; most of the code was
written with AI coding assistants, which I directed and checked with tests.

**Where it stands.** It saves me roughly 40% of the time a worksheet used to take. Most of the remaining
time goes into refining the generated questions and wording.

**What I learned.** How to design a workflow: break a fuzzy task into stages, give each stage a clear
input/output contract, and put checks between stages so bad data stops early instead of reaching the output.

**Next.** Make it more autonomous: let the pipeline review and fix its own output so less
manual refining is needed, from image upload to a finished ZIP.

## Docs

- [System guide](docs/SYSTEM_GUIDE.md): data model, file responsibilities and the full flow (Thai)
- [Usage manual](docs/USAGE.th.md): every step, limits, fonts and deployment notes (Thai)

> [!NOTE]
> drillkit is built for personal use. It has no user accounts, job queue or rate limiting, so it should not be exposed directly to the internet.
