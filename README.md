# ResumeIt (`resume it`)

A local-first, read-only-safe automated LaTeX resume builder with a clean monochrome editorial workspace. Every technical bullet on your resume is anchored to your actual GitHub or local source code (or your profile credentials), and every company preference in `requirements.md` is verified against a retrievable public source quote—never fabricated.

---

## Core Capabilities

- **Strictly Read-Only Source Access:** Connects to GitHub (fine-grained read-only PAT or optional `gh` CLI) and user-specified local directories with zero write, push, or execution access.
- **Grounded JD Parsing & Company Research (Module 1):** Parses job descriptions from PDF (with filename indicator & in-browser PDF preview), URL, or raw text; shows an **Important Summary** and full **Parsed Details** breakdown; researches engineering preferences from retrievable public sources with a deterministic pure-Python quote/URL verifier; and compiles an editable `requirements.md`.
- **Incremental Projects DB & Deep Code Verification (Module 2):** Uses SHA/Merkle fingerprinting so unchanged repos are skipped. Scans `README.md` + manifests, inspects source code via **Tree-sitter AST** (Go, Rust, Python, JS/TS) with code-first discovery and 2-pass self-critiqued bullet generation, supports manual project creation & editing of any project card, and tags bullets by domain (`Backend`, `Frontend`, `AI`, `DevOps`, `Cloud`, `Systems`, `Data`, `Game`).
- **LaTeX Assembly, Live Toggle & Side Agent (Module 3):** Cross-validates `requirements.md` against your Projects DB and Profile, populates a selected `.tex` template, compiles PDFs locally in a sandboxed TeX Live runner, toggles between **Resume Preview** (PDF.js canvas) and **LaTeX Code** (CodeMirror 6 with error markers), and includes a **Resume Agent** chat that dry-run-compiles proposed edits before showing `Apply to LaTeX` diff cards.
- **Immutable Resumes Archive:** Saves every generated or edited version (`v1.0`, `v1.1`, ...) alongside its frozen JD and `requirements.md` snapshot.

---

## Prerequisites

- **Python 3.12 or 3.13** and [`uv`](https://docs.astral.sh/uv/) (for the backend virtualenv)
- **Node.js 20+** and `npm` (for the React + Vite frontend)
- **TeX Live** with `pdflatex` (and `xelatex` if using custom `fontspec` templates)
- **At least one LLM provider** (or run in heuristic/offline mode for basic parsing and manual LaTeX editing):
  - Google Gemini API key (**recommended** — also enables Google Search Grounding for Module 1)
  - NVIDIA NIM API key
  - Local [Ollama](https://ollama.com/) instance

---

## Setup

### 1. Configure Environment Variables

Copy `.env.example` to `.env` in the repository root and fill in the keys you use:

```bash
cp .env.example .env
```

| Variable | Required | Purpose |
| :--- | :---: | :--- |
| `GEMINI_API_KEY` | Optional (Primary) | Google Gemini LLM calls and built-in **Google Search Grounding** for Module 1 company research. |
| `NVIDIA_API_KEY` | Optional (Secondary) | NVIDIA NIM OpenAI-compatible endpoint fallback. |
| `OLLAMA_HOST` | Optional (Fallback) | Local Ollama server URL (default: `http://localhost:11434`). |
| `OLLAMA_MODEL` | Optional | Specific Ollama model name (auto-selects the first installed model if omitted). |
| `TAVILY_API_KEY` | Optional | Standalone web search provider for Module 1 when Gemini Grounding is unavailable. |
| `BRAVE_SEARCH_API_KEY` | Optional | Alternative standalone web search provider for Module 1. |
| `GITHUB_TOKEN` | Optional | Fine-grained **read-only** GitHub PAT (`Contents: Read-only`, `Metadata: Read-only`). You can also connect via the UI. |

> Never commit `.env` or tokens. `.gitignore` already excludes `.env`, SQLite databases (`backend/storage/*.db`), uploaded JD PDFs, and compiled outputs.

### 2. Backend Setup

```bash
uv venv --python 3.13 backend/.venv
uv pip install --python backend/.venv/bin/python -e "backend[dev]"
```

> Use Python 3.12 or 3.13 inside `backend/.venv` for clean prebuilt wheels across `tree-sitter`, `pydantic-core`, and PDF dependencies (your system Python is left untouched).

### 3. Frontend Setup

```bash
npm --prefix frontend install
```

The frontend is built with React 19, TypeScript, Vite, and **modern vanilla CSS** (`@layer` + global `:root` custom properties under `frontend/src/styles/`)—no Tailwind.

---

## Running Locally

Start both servers in separate terminals:

**Terminal 1 — Backend API (`http://127.0.0.1:8000`)**
```bash
backend/.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — Frontend UI (`http://localhost:5173`)**
```bash
npm --prefix frontend run dev
```

Open **`http://localhost:5173`**. Vite proxies all `/api/*` requests to the local FastAPI backend.

### Running Tests & Production Build

```bash
# Backend pytest suite (security guards, quote verifier, AST indexer, LaTeX compile of all 3 templates, API round-trip)
backend/.venv/bin/pytest -v backend/tests/test_backend.py

# Frontend TypeScript check + Vite build
npm --prefix frontend run build
```

---

## How to Use ResumeIt (Step-by-Step)

The top navigation bar mirrors the natural workflow across 5 screens.

### 1. `Profile & Sources`
1. **Read-Only Data Sources:**
   - Click **Connect** next to GitHub and supply a fine-grained PAT with `Contents: Read-only` and `Metadata: Read-only` (or opt in to your existing `gh` CLI login). The token is stored locally outside SQLite and masked in API responses.
   - Click **+ Add directory** to register local project roots (e.g., `/home/you/Code/systems`). Both single repos and parent folders containing multiple repos are detected automatically.
2. **Contact & Socials:** Enter your name, email, phone, location, GitHub, LinkedIn, **Portfolio Site**, and **LeetCode** link. Contact PII stays local and is only injected during LaTeX rendering.
3. **Education, Work Experience & Technical Skills:** Maintain separate cards for **Education**, **Work Experience**, and **8 granular Technical Skills** categories (*Languages*, *Frameworks & Libraries*, *Databases & Storage*, *Cloud Platforms*, *DevOps & Infrastructure*, *AI / ML & Data*, *Game & Graphics*, *Developer Tools & Protocols*) used for JD-aware prioritization.
4. **Achievements & Other Credentials:** Add **Achievements** (`Scholastic`, `Co-curricular`, `Non-scholastic`, `Hackathon`) and **Other Credentials** (`Patent`, `Research Paper`, `Certification`, `Other`).
5. **LaTeX Templates:** Three built-in TeX Live templates are ready out of the box—`jakes-resume.tex` (default), `deedy-minimal.tex`, and `academic-systems.tex`. Upload custom `.tex` files via **+ Add Template**, switch defaults with **Set default**, or use the **Rename**, **Delete**, and **Preview** icons. Template previews populate with your saved profile details, cache until the template or profile changes, and toggle between **Preview** and editable **LaTeX Code**.
6. Click **Save Profile Changes** to persist updates.

### 2. `Projects DB`
1. Click **Scan Changed Repos** to index your connected GitHub and local sources (live progress streams over SSE), or click **+ Add Project** to add closed-source/custom projects manually.
   - Unchanged repos are skipped via SHA / Merkle fingerprinting.
   - New or modified repos go through Stage 1 (`README.md` + manifest scan), Stage 2 (read-only Tree-sitter AST verification + code-first discovery), and Stage 3 (evidence-rich 2-pass self-critiqued bullets).
2. Use the search bar (powered by SQLite FTS5) and domain filter chips (`All`, `Backend`, `Frontend`, `AI`, `DevOps`, `Cloud`, `Game`) to browse projects.
3. Click any domain tag chip on a project card to filter that card's bullets to only that domain.
4. Use the top-right **`⋮`** menu on any card to **Edit** (pinning edits so rescans won't overwrite them), **Rescan & Verify** (with an inline progress bar on the card header divider), **Inspect Verified Files**, or **Delete**.

### 3. `JD & Research`
1. **Target Job Description:** Drag-and-drop or upload a **JD PDF** (displays filename + **Preview** modal), paste a **JD Source URL** (supports public ATS APIs like Greenhouse/Lever plus safe HTML extraction), or paste **Raw JD Text**, then click **Parse JD**. Review the **Important Summary** and **Parsed Details** breakdown right in the card.
2. **Company Research:** Click **Re-run Research** to search public engineering blogs, docs, and hiring guides. Every card (`What they prefer`, `Why they prefer it`, `Profiles that succeed`) links to its source URL with an expandable **Verified quote**. Claims lacking a verified quote match inside a fetched page are automatically dropped.
3. **`requirements.md`:** Click **Generate requirements.md** (or edit the Markdown directly and click **Save Edits**). Changes stay synced with the Resume Builder.
4. Click **Assemble Resume** to cross-validate `requirements.md` against your Projects DB and Profile and jump directly into the builder.

### 4. `Resume Builder`
- **Template Switcher:** Pick any built-in or uploaded template from the toolbar dropdown. If you have manual LaTeX edits, you'll be prompted before regenerating.
- **Live Toggle (`Resume Preview` ↔ `LaTeX Code`):**
  - **Resume Preview** renders the actual compiled PDF via PDF.js for true WYSIWYG parity with exports and shows a page-count badge (`1 Page` or overflow warning).
  - **LaTeX Code** opens a CodeMirror 6 editor with line-level compiler error markers. Edit freely and click **Recompile Preview**.
- **Selection Modals:** Click **Projects (N)** or **Achievements (N)** in the right-hand pane header to manually include or exclude items—manual selections override automatic scoring.
- **Resume Agent Chat:** Ask the side agent to tighten bullets, swap a project for another verified repo, or fit the resume onto 1 page. When proposing an edit, the agent **dry-run compiles** the modified `.tex` first and shows a **Proposed LaTeX diff** card with **Inspect LaTeX diff**, **Dismiss**, and **Apply to LaTeX**.
- **Export:** Use **Copy LaTeX**, **Download .tex**, or the top-bar **Export PDF** button at any time.

### 5. `Resumes Archive`
- Browse and filter every assembled resume by company or role.
- Click **View JD** to inspect the immutable `requirements.md` and raw JD snapshot captured at assembly time.
- Click **Download PDF** or **Open in Builder** to restore any archived resume and keep iterating.

---

## Security, Read-Only & Grounding Guarantees

- **GitHub Client (`backend/security/http_guard.py`):** Dedicated wrapper raises `ReadOnlyViolationError` on any HTTP method other than `GET` or `HEAD`. Tokens are never stored in SQLite or returned in API responses.
- **Local Directory Guard (`backend/security/path_guard.py`):** Canonical `realpath()` allowlisting rejects broad system roots and bare `$HOME`, blocks symlink escapes outside allowed roots, opens files read-only, and invokes `git` with `--no-optional-locks -c core.fsmonitor=false -c core.hooksPath=/dev/null`.
- **Secret Protection (`backend/security/secret_scrubber.py`):** Blocklists `.env*`, `*.pem`, `*.key`, `id_rsa*`, `credentials.json`, `.git/config`, and scrubs token/key regexes before content is sent to any LLM.
- **SSRF & Anti-Bot Rules:** Public URL fetches validate `http`/`https` schemes and block loopback/private/link-local IPs. Access-restricted or CAPTCHA-gated job sites are never bypassed—ResumeIt asks you to paste the JD text or upload a PDF.
- **Sandboxed LaTeX Compilation (`backend/modules/m3_assembly/latex_compiler.py`):** Rejects `\write18`, `\directlua`, `\openout`, and absolute `\input{/…}` paths; runs TeX Live inside an isolated temporary directory with `-no-shell-escape`, `openin_any=p`, `openout_any=p`, and a 15-second timeout.
- **Anti-Hallucination Quote Verifier (`backend/modules/m1_jd_research/verifier.py`):** Pure-Python post-processor verifies every company research claim's `source_id` and verbatim quote against retrieved text; unverified claims are dropped.
- **Local Binding:** FastAPI binds to `127.0.0.1` with CORS restricted to local Vite origins.

---

## Troubleshooting

- **`Research` shows "Unresearched / Insufficient":** Ensure `GEMINI_API_KEY`, `TAVILY_API_KEY`, or `BRAVE_SEARCH_API_KEY` is set in `.env` (not left as the placeholder string), or check the top-bar provider button (tune icon) to inspect active LLM and search status.
- **JD URL returns 401/403 or extracts too little text:** Some job boards block automated fetches or rely on client-side JS. Save the page as PDF or copy/paste the JD text into **Raw JD Text**.
- **Scanned PDF warning:** Image-only PDFs contain no embedded text; paste the raw JD text instead.
- **Custom `.tex` template fails to compile:** Uploaded templates are checked with `kpsewhich` on upload. Ensure required `.sty` packages and fonts exist in your TeX Live installation.
