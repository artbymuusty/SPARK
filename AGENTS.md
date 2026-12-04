# SPARK — Local Idea Workshop Constitution

> **First-Run Setup Gate:** Before doing anything else, check whether `spark.config` exists in the workspace root. If `spark.config` does **not** exist, immediately run the guided setup flow in [`SETUP.md`](SETUP.md) and do nothing else until setup finishes. Never ask for or accept API keys in chat (if a user pastes one, do not use it and tell them to rotate it in Notion).

This workspace is split into two strictly separated layers:

1. **SPARK System (this root directory):** `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `SETUP.md`, `.agents/skills/`, `.claude/skills`, `_templates/`, `.githooks/`, `install.sh`, and `spark.config.example`.
2. **Private Idea Library (`<LIBRARY_DIR>/`, default `library/`):** A separate local (and optionally private-remote) Git repository holding `README.md`, `INDEX.md`, and `<idea-slug>/` folders. `<LIBRARY_DIR>/` is gitignored by SPARK and never committed to the SPARK repository.

## Local Configuration (`spark.config` & `.env`)

Read `spark.config` at the workspace root (gitignored; defaults live in `spark.config.example`). Secrets such as `NOTION_API_KEY` live **only** in local `.env` (gitignored, written via `./install.sh` hidden prompt) — never read or print secret values in chat:

- `LIBRARY_DIR`: Idea library path (default: `library`).
- `PROJECTS_DIR`: Target directory for graduated projects (default: empty — ask the user before creating any project directory).
- `LANGUAGE`: Preferred language for conversation and generated idea docs (default: `en`, or match the user's prompt language).
- `ADDRESS_STYLE`: Preferred tone/address style (default: `neutral`).
- `NOTION_ENABLED`, `NOTION_DATABASE_ID`, `NOTION_TITLE_PROP`, `NOTION_DESC_PROP`: Optional non-secret Notion database mapping.

## Core Guardrails

- **No code in this workspace.** Produce only Markdown vision, decision, research, and interview documents; never write application code, prototype code, or install app dependencies here.
- **Markdown is the single source of truth.** Never keep permanent PDF or PPTX files in the library. When the user explicitly requests a shareable export, generate it on demand into `<LIBRARY_DIR>/<idea-slug>/_exports/` (gitignored) via `.agents/skills/spark/scripts/export-doc.sh`.
- **Assets limit:** Store visual or supporting attachments only under `<LIBRARY_DIR>/<idea-slug>/assets/`, maximum **5 MB per file**. Refuse files above 5 MB and inform the user.
- **Boundary protection:** Do not modify sibling or external directories outside this workspace. The sole exception is Step 6 (`Ready` → Option B/C), creating `<PROJECTS_DIR>/<idea-slug>/` only after explicit user approval.
- **`<LIBRARY_DIR>/INDEX.md` is auto-generated.** Never edit it by hand. Run `python3 .agents/skills/spark/scripts/sync-index.py` whenever a new idea is created or any `spark.md` status changes.

## Library & Privacy Rules

- **Never delete an idea.** `Killed` and `Parked` ideas stay in `<LIBRARY_DIR>/` because knowing why an idea was stopped is high-value institutional memory.
- **`Killed` summary:** When marking an idea `Killed`, add a 2–3 sentence `## Why It Died` (or localized equivalent) summary immediately below the title in `spark.md`.
- **`Graduated` archive:** When an idea graduates into `<PROJECTS_DIR>/<idea-slug>/`, keep `<LIBRARY_DIR>/<idea-slug>/` as a frozen archive. On the library side, update only `status: Graduated` (or `durum: Graduated`) and add a `Project: <path>` line; never copy project code back or maintain duplicate living docs in two places.
- **Copyright discipline (`research/`):** Never paste full articles or source text; summarize in your own words and link to primary sources.
- **Anonymity & zero PII (`interviews.md`):** Never record real interviewee names — anonymize as `P1`, `P2`, ... (or `K1`, `K2`, ... in Turkish); role and context are allowed, while phone numbers, emails, and addresses are strictly excluded.

## Git, Commit & Push Rules (`<LIBRARY_DIR>/` repo)

- **Single branch:** `main` (no branching strategy). Run git commands for ideas inside `<LIBRARY_DIR>/` (`git -C <LIBRARY_DIR> ...`).
- **Stage-end commits:** Commit once per completed workflow stage rather than on every file edit. Never add agent names or co-author trailers.
  - Idea stages: `spark(<idea-slug>): <stage> — <one-line summary>`
  - Library housekeeping: `library: <summary>`
- **Hooks (`<LIBRARY_DIR>/.git/hooks/`):** `pre-commit` blocks SPARK system files, forbidden exports/secrets, and files > 5 MB, and regenerates `INDEX.md`. `post-commit` pushes `main` to `origin` in a detached background process when a remote is configured (silent if offline, never blocks, never force-pushes).

## Directory Layout

```text
<SPARK_ROOT>/
├── AGENTS.md                       # This constitution
├── CLAUDE.md -> AGENTS.md          # Claude Code pointer
├── GEMINI.md -> AGENTS.md          # Gemini CLI pointer
├── SETUP.md                        # First-run guided setup instructions
├── spark.config.example            # Config template (spark.config and .env are gitignored)
├── install.sh                      # Sets up library/, git hooks, and spark.config
├── _templates/                     # Markdown templates for ideas and decks
├── .githooks/                      # Hook templates installed into library/.git/hooks/
├── .agents/skills/                 # Selected upstream skills + spark workflow skill
├── .claude/skills -> ../.agents/skills
└── <LIBRARY_DIR>/                  # Separate private Git repo (gitignored by SPARK)
    ├── README.md                   # Short library overview
    ├── INDEX.md                    # Auto-generated status table
    ├── .gitignore
    └── <idea-slug>/
        ├── spark.md                # Vision · Lean Canvas · RAT/Pre-Mortem · Queue · Kill Criteria
        ├── decisions.md            # Settled decisions only (never full chat logs)
        ├── research/               # Own-words summaries + primary source links
        ├── interviews.md           # Created when needed (Mom Test, anonymized)
        ├── assets/                 # Optional attachments (<= 5 MB each)
        ├── _exports/               # On-demand PDF/PPTX exports (gitignored)
        ├── handoff.md              # Generated only at Ready
        └── pitch-deck.md           # Generated only if Ready → Option A/C (Marp)
```

## Status Flow

`Spark` → `Grilling` → `Researching` → `Ready` → `Graduated` / `Parked` / `Killed`

## Skills Map (`.agents/skills/`)

- **`spark`**: Load whenever a new raw idea is pitched, an existing idea advances a stage, or an idea reaches `Ready` (`.agents/skills/spark/SKILL.md`). For any new idea, the first response is **always** 5–7 relentless grilling questions — never draft Vision or Business Model before answers arrive.
- **`grilling`** (`grill-me` is a manual shortcut): Relentlessly interrogate a raw idea or open decision in rounds; `spark` Step 1 invokes `grilling` directly.
- **`research`**: Verify desk-research questions against primary sources and write cited summaries to `<LIBRARY_DIR>/<idea-slug>/research/<topic>.md`.
- **`to-questionnaire`**: Draft a structured async questionnaire for decisions that require input from another person.
- **`handoff`**: Summarize a long chat session for agent-to-agent continuation (distinct from `<LIBRARY_DIR>/<idea-slug>/handoff.md`).
- **`writing-for-agents`**: Follow when editing `AGENTS.md` or skill files.

## On-Demand Export (Single Command)

Outputs are written to `<LIBRARY_DIR>/<idea-slug>/_exports/` (gitignored):

```bash
.agents/skills/spark/scripts/export-doc.sh library/<idea-slug>/pitch-deck.md pdf
.agents/skills/spark/scripts/export-doc.sh library/<idea-slug>/pitch-deck.md pptx
.agents/skills/spark/scripts/export-doc.sh library/<idea-slug>/spark.md pdf
```
