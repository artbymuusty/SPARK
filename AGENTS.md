# SPARK — Local Idea Workshop Constitution

> **First-Run Setup Gate:** Before doing anything else, check whether `spark.config` exists in the workspace root. If `spark.config` does **not** exist, immediately run the guided setup flow in [`SETUP.md`](SETUP.md) and do nothing else until setup finishes. Never ask for or accept API keys in chat (if a user pastes one, do not use it and tell them to rotate it in Notion).

> **Session-Start Notion Inbox Check:** If `spark.config` has `NOTION_ENABLED="true"`, run `./spark inbox` at session start to list unshelved Notion cards (title + first sentence). Never bulk-pull cards; pull only a single card explicitly selected by the user (`./spark inbox --pull <selector>`).

This workspace is split into two strictly separated layers:

1. **SPARK System (this root directory):** `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `SETUP.md`, `spark`, `.agents/skills/`, `.claude/skills`, `_templates/`, `.githooks/`, `install.sh`, and `spark.config.example`.
2. **Private Idea Library (`<LIBRARY_DIR>/`, default `library/`):** A separate local (and optionally private-remote) Git repository holding `README.md`, `INDEX.md`, and `shelf/<idea-slug>/` folders. `<LIBRARY_DIR>/` is gitignored by SPARK and never committed to the SPARK repository.

## Local Configuration (`spark.config` & `.env`)

Read `spark.config` at the workspace root (gitignored; defaults live in `spark.config.example`). Secrets such as `NOTION_API_KEY` live in local `.env` (gitignored, written via `./install.sh` hidden prompt) — never read or print secret values in chat:

- `LIBRARY_DIR`: Idea library path (default: `library`).
- `PROJECTS_DIR`: Target directory for graduated projects (default: empty — ask the user before creating any project directory).
- `LANGUAGE`: Preferred language for conversation and generated idea docs (default: `en`, or match the user's prompt language).
- `ADDRESS_STYLE`: Preferred tone/address style (default: `neutral`).
- `NOTION_ENABLED`, `NOTION_DATABASE_ID`, `NOTION_TITLE_PROP`, `NOTION_DESC_PROP`, `NOTION_MAX_FILE_MB`, `NOTION_PROP_STATUS`, `NOTION_PROP_LINK`, `NOTION_PROP_DECK`, `NOTION_PROP_UPDATED`, `NOTION_PROP_SUMMARY`, `NOTION_PROP_FILES`: Optional non-secret Notion database mapping.

## Core Guardrails

- **No code in this workspace.** Produce only Markdown vision, decision, research, and interview documents; never write application code, prototype code, or install app dependencies here.
- **Markdown is the single source of truth.** Draft exports (PDF/PPTX) stay in `<LIBRARY_DIR>/shelf/<idea-slug>/_exports/` (gitignored).
- **Approved Pitch Deck PDF exception:** Only when the user explicitly approves a pitch deck, export the final version to `<LIBRARY_DIR>/shelf/<idea-slug>/pitch-deck.pdf` (`./spark export <path>/pitch-deck.md pdf --approve`, overwriting any earlier approved PDF, max **15 MB**). All other PDFs and all PPTX files remain excluded from Git.
- **Assets limit:** Store visual or supporting attachments under `<LIBRARY_DIR>/shelf/<idea-slug>/assets/`, maximum **5 MB per file**. For files over 5 MB, store only a link and inform the user.
- **Boundary protection:** Do not modify sibling or external directories outside this workspace. The sole exception is Step 6 (`Ready` → Option B/C), creating `<PROJECTS_DIR>/<idea-slug>/` only after explicit user approval.
- **`<LIBRARY_DIR>/INDEX.md` is auto-generated.** Never edit it by hand. Run `./spark index` (`python3 .agents/skills/spark/scripts/sync-index.py`) whenever creating an idea, publishing an approved `pitch-deck.pdf`, or changing any `spark.md` status.

## Library, Privacy & Notion Rules

- **Never delete an idea.** `Killed` and `Parked` ideas stay in `<LIBRARY_DIR>/shelf/` because knowing why an idea was stopped is high-value institutional memory.
- **`Killed` summary:** When marking an idea `Killed`, add a 2–3 sentence `## Why It Died` (or localized equivalent) summary immediately below the title in `spark.md`.
- **`Graduated` archive:** When an idea graduates into `<PROJECTS_DIR>/<idea-slug>/`, keep `<LIBRARY_DIR>/shelf/<idea-slug>/` as a frozen archive. On the library side, update only `status: Graduated` (or `durum: Graduated`) and add a `Project: <path>` line; never copy project code back or maintain duplicate living docs in two places.
- **Copyright discipline (`research/`):** Never paste full articles or source text; summarize in your own words and link to primary sources.
- **Anonymity & zero PII (`interviews.md`):** Never record real interviewee names — anonymize as `P1`, `P2`, ... (or `K1`, `K2`, ... in Turkish); role and context are allowed, while phone numbers, emails, and addresses are strictly excluded.
- **Notion invariants (when enabled):**
  - Never modify, delete, or move existing user cards, titles, descriptions, text fields, `Files & media`, existing URLs/dates/status/checkbox fields, page body notes, or database views/filters.
  - Only SPARK's own 6 tracking properties (`Spark Status`, `Shelf Link`, `Pitch Deck`, `Spark Updated`, `Spark Summary`, `Spark Files` — or localized equivalents configured in `spark.config`) are added (once, with explicit approval) and updated by SPARK.
  - `Spark Summary` is derived strictly from `spark.md` (Problem → Audience → Revenue) on stage-end commits — never fabricated.
  - `Spark Files` receives approved `pitch-deck.pdf` (also on GitHub), approved `pitch-deck.pptx` (Notion-only, never committed to GitHub), and user-selected or pitch-deck-referenced images from `assets/` — excluding images that originally came from Notion. New approved versions replace old ones by name (no accumulation). Files exceeding `NOTION_MAX_FILE_MB` fall back to a GitHub link appended to `Spark Summary`.
  - If Notion file upload returns a permission error (HTTP 403), stop and surface the error clearly (the integration may need `Insert content` enabled). If Notion is offline/unreachable, queue quietly and retry on the next commit.
  - Local Markdown in `<LIBRARY_DIR>/shelf/` is the source of truth: never auto-overwrite local notes if a Notion description is edited later; pull changes only when the user explicitly runs `./spark inbox --refresh <idea-slug>`.

## Git, Commit & Push Rules (`<LIBRARY_DIR>/` repo)

- **Single branch:** `main` (no branching strategy). Run git commands for ideas inside `<LIBRARY_DIR>/` (`git -C <LIBRARY_DIR> ...`).
- **Stage-end commits:** Commit once per completed workflow stage rather than on every file edit. Never add agent names or co-author trailers.
  - Idea stages: `spark(<idea-slug>): <stage> — <one-line summary>`
  - Library housekeeping: `library: <summary>`
- **Hooks (`<LIBRARY_DIR>/.git/hooks/`):** `pre-commit` blocks SPARK system files, non-approved PDFs, PPTX, secrets/Notion keys, enforces 15 MB on `shelf/*/pitch-deck.pdf` and 5 MB on all other files, and regenerates `INDEX.md`. `post-commit` pushes `main` to `origin` in a detached background process and then syncs only the 4 SPARK showcase properties to Notion (silent if offline or unreachable, retrying pending ideas on the next commit; never force-pushes).

## Directory Layout

```text
<SPARK_ROOT>/
├── AGENTS.md                       # This constitution
├── CLAUDE.md -> AGENTS.md          # Claude Code pointer
├── GEMINI.md -> AGENTS.md          # Gemini CLI pointer
├── SETUP.md                        # First-run guided setup instructions
├── spark                           # CLI wrapper (inbox, index, export, notion)
├── spark.config.example            # Config template (spark.config and .env are gitignored)
├── install.sh                      # Sets up library/shelf/, git hooks, and spark.config
├── _templates/                     # Markdown templates for ideas and decks
├── .githooks/                      # Hook templates installed into library/.git/hooks/
├── .agents/skills/                 # Selected upstream skills + spark workflow skill
├── .claude/skills -> ../.agents/skills
└── <LIBRARY_DIR>/                  # Separate private Git repo (gitignored by SPARK)
    ├── README.md                   # Short library overview
    ├── INDEX.md                    # Auto-generated grouped clickable table
    ├── .gitignore                  # Ignores _exports/, *.pdf except !shelf/*/pitch-deck.pdf, *.pptx, secrets
    └── shelf/
        └── <idea-slug>/
            ├── spark.md            # Vision · Lean Canvas · RAT/Pre-Mortem · Queue · Kill Criteria
            ├── decisions.md        # Settled decisions only (never full chat logs)
            ├── research/           # Own-words summaries + primary source links
            ├── interviews.md       # Created when needed (Mom Test, anonymized)
            ├── assets/             # Optional attachments (<= 5 MB each)
            ├── _exports/           # Draft PDF/PPTX exports (gitignored)
            ├── handoff.md          # Generated only at Ready
            ├── pitch-deck.md       # Generated only if Ready → Option A/C (Marp)
            └── pitch-deck.pdf      # Committed ONLY after explicit user approval (<= 15 MB)
```

## Status Flow

`Spark` → `Grilling` → `Researching` → `Ready` → `Graduated` / `Parked` / `Killed`

## Skills Map (`.agents/skills/`)

- **`spark`**: Load whenever a new raw idea is pitched (or pulled from Notion inbox), an existing idea advances a stage, or an idea reaches `Ready` (`.agents/skills/spark/SKILL.md`). For any new idea, the first response is **always** 5–7 relentless grilling questions — never draft Vision or Business Model before answers arrive.
- **`grilling`** (`grill-me` is a manual shortcut): Relentlessly interrogate a raw idea or open decision in rounds; `spark` Step 1 invokes `grilling` directly.
- **`research`**: Verify desk-research questions against primary sources and write cited summaries to `<LIBRARY_DIR>/shelf/<idea-slug>/research/<topic>.md`.
- **`to-questionnaire`**: Draft a structured async questionnaire for decisions that require input from another person.
- **`handoff`**: Summarize a long chat session for agent-to-agent continuation (distinct from `<LIBRARY_DIR>/shelf/<idea-slug>/handoff.md`).
- **`writing-for-agents`**: Follow when editing `AGENTS.md` or skill files.

## CLI Shortcuts

```bash
./spark inbox                                                         # List unshelved Notion cards
./spark inbox --pull <#|id|title>                                     # Pull ONE selected card to shelf/
./spark inbox --refresh <idea-slug>                                   # Manually refresh Notion description
./spark index                                                         # Regenerate library/INDEX.md
./spark export library/shelf/<idea-slug>/pitch-deck.md pdf            # Draft PDF -> _exports/ (gitignored)
./spark export library/shelf/<idea-slug>/pitch-deck.md pdf --approve  # Approved PDF -> shelf/ + PPTX -> _exports/ for Notion
./spark notion sync <idea-slug>                                       # Manually sync an idea's SPARK showcase fields to Notion
```
