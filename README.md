# SPARK

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**A terminal-native AI idea workshop for stress-testing ideas before you write a single line of code.**

SPARK turns your AI coding agent (Claude Code, Codex, or Gemini CLI) into a relentless sparring partner that interrogates raw ideas, locks down scope boundaries, maps lean business-model hypotheses, runs primary-source research, and defines explicit kill criteria — all in lightweight Markdown files inside your own private library.

---

## How It Works

### Status Flow

```text
Spark → Grilling → Researching → Ready → Graduated / Parked / Killed
```

No idea is ever deleted. `Killed` ideas keep a 2–3 sentence post-mortem at the top of `spark.md`; `Graduated` ideas stay archived with a pointer to the project directory.

### 6-Step Workflow

1. **Grill (`Spark` → `Grilling`):** You pitch a raw idea. The agent **never writes a draft first** — it runs `grilling` and hits you with 5–7 tough questions on real pain, narrowest segment, IN/OUT scope boundaries, growth ceiling, and why now. Answers populate `spark.md` (Vision) and settled choices go into `decisions.md`.
2. **Expand (Lean Canvas):** Maps all 9 Lean Canvas boxes strictly as testable, lean hypotheses (no bloated financial projections).
3. **Research Map (RAT + Pre-Mortem):** Ranks assumptions by **Riskiest Assumption Test** (most lethal first) and runs a 12-month **Pre-Mortem**, producing an ordered **Research Queue** and falsifiable **Kill Criteria**.
4. **Desk Research (`Grilling` → `Researching`):** Uses the `research` skill to verify queue items against primary sources, saving own-words summaries with citations under `research/` and updating hypotheses with evidence.
5. **Field Validation (Optional):** For questions that cannot be answered at a desk, generates **Mom Test** interview guides (`interviews.md`, strictly anonymized `P1`, `P2`, ...) and async questionnaires (`to-questionnaire`) for decisions requiring outside expertise.
6. **Ready Gate (`Researching` → `Ready`):** Once kill criteria survive and critical questions have evidence, SPARK writes `handoff.md` and asks:
   - **A) Pitch deck** — generates a Marp Markdown slide deck (Problem → Solution → Target Audience/Market → Business Model → Competitors → Risks & Kill Criteria → Roadmap → Ask/Needs), exportable on demand to PDF or PPTX in one command.
   - **B) Convert to a project** — with your explicit approval, creates `<PROJECTS_DIR>/<idea-slug>/` with expanded starter docs (`handoff.md` + `docs/`) and marks the library entry `Graduated`.
   - **C) Both.**
   - **D) Park (`Parked`).**

---

## Supported AI Agents

SPARK uses the open `AGENTS.md` + `.agents/skills/` layout with symlinks so every major terminal agent works out of the box from the same folder:

| Agent | Instructions File | Skills Discovery |
| :--- | :--- | :--- |
| **Claude Code** | `CLAUDE.md` → `AGENTS.md` | `.claude/skills` → `../.agents/skills` |
| **OpenAI Codex** | `AGENTS.md` | `.agents/skills/` |
| **Gemini CLI** | `GEMINI.md` → `AGENTS.md` | `.agents/skills/` |

---

## Quickstart

```bash
git clone https://github.com/artbymuusty/SPARK.git
cd SPARK
```

## Guided setup

1. Clone SPARK and open the folder in your AI agent (Claude Code, Codex, or Gemini CLI).
2. The agent notices there is no `spark.config` and starts the setup in [`SETUP.md`](SETUP.md).
3. It asks you, one step at a time, for: your language, your **private** GitHub repo for your idea library, and (optionally) your Notion database.
4. Secrets never go through the chat: you paste your Notion key into a hidden terminal prompt.
5. When setup is done, the agent says "Write your first idea" — and starts grilling you.

No agent? Run `./install.sh` and answer the same questions in your terminal.

---

## Folder Structure

```text
SPARK/
├── AGENTS.md                       # Workshop rules (CLAUDE.md and GEMINI.md symlink here)
├── SETUP.md                        # Agent-guided first-run setup flow
├── spark                           # CLI helper (inbox, index, export, notion)
├── install.sh                      # Non-destructive local installer (interactive or --defaults)
├── spark.config.example            # Config template (spark.config and .env are gitignored)
├── _templates/                     # Markdown templates (spark, decisions, interviews, handoff, pitch-deck)
├── .githooks/                      # Pre-commit / post-commit hooks installed into library/
├── .agents/skills/                 # Selected Matt Pocock skills + custom spark workflow skill
└── library/                        # YOUR PRIVATE IDEA LIBRARY (gitignored — NEVER enters SPARK)
    ├── README.md
    ├── INDEX.md                    # Auto-generated grouped clickable table
    └── shelf/
        └── <idea-slug>/
            ├── spark.md
            ├── decisions.md
            ├── research/
            ├── interviews.md
            ├── assets/             # Optional attachments (<= 5 MB each)
            ├── _exports/           # Draft PDF/PPTX exports (gitignored)
            ├── handoff.md
            ├── pitch-deck.md
            └── pitch-deck.pdf      # Committed only after explicit approval (<= 15 MB)
```

> **Privacy Boundary:** `library/` is your separate private Git repository and is listed in `.gitignore`. Your ideas, `spark.config`, `.env`, and `_exports/` never enter the public `SPARK` repository.

### Optional Notion Integration

Put your Notion database ID in `spark.config` and your integration secret in local `.env` (via `./install.sh --notion-secret`). Existing Notion cards, titles, descriptions, files, page body notes, and views are never modified: `./spark inbox` lists unshelved cards one at a time without bulk-pulling, and `library`'s `post-commit` hook (or `./spark notion sync <idea-slug>`) syncs only SPARK's 6 tracking properties (status, shelf link, approved pitch deck link, updated date, 2–3 sentence summary derived from `spark.md`, and approved PDF/PPTX + selected non-Notion images via the Notion File Upload API).

---

## Trust & Safety

- **Open & auditable:** MIT-licensed plain Markdown, Bash, and stdlib Python — no compiled binaries or hidden dependencies.
- **Zero telemetry:** SPARK collects nothing and phones home nowhere.
- **Minimal network surface:** The included Git hooks use the network **only** to push commits inside `library/` to your own configured private Git remote (silently skipping if offline). On-demand PDF/PPTX export uses locally installed `marp`/`pandoc` when available.
- **Private by default:** Your ideas live locally in `library/` and optionally in your own private Git repo.
- **Strict no-code guardrail:** The workspace rules keep agents focused purely on vision, validation, and decisions — never drifting into premature code.

---

## Licenses & Attributions

- **SPARK** — [MIT License](LICENSE), Copyright (c) 2026 artbymuusty.
- **Included Agent Skills** (`grill-me`, `grilling`, `research`, `to-questionnaire`, `handoff`, `writing-for-agents`) — [MIT License](.agents/skills/THIRD_PARTY_LICENSES.md), Copyright (c) 2026 Matt Pocock, sourced from [mattpocock/skills](https://github.com/mattpocock/skills) (commit `58af1d77`).
- **Lean Canvas Template Section** (in [`_templates/spark.md`](_templates/spark.md)) — adapted from **Lean Canvas** by [Ash Maurya](https://leanstack.com/lean-canvas) (adapted from the Business Model Canvas by Alexander Osterwalder), licensed under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).

### Methodology References

- **Lean Canvas** — Ash Maurya ([leanstack.com/lean-canvas](https://leanstack.com/lean-canvas))
- **Riskiest Assumption Test (RAT)** — Rik Higham ([hackernoon.com/the-mvp-is-dead-long-live-the-rat](https://hackernoon.com/the-mvp-is-dead-long-live-the-rat-233d5d16ab02))
- **Pre-Mortem** — Gary Klein, *Performing a Project Premortem*, Harvard Business Review ([hbr.org/2007/09/performing-a-project-premortem](https://hbr.org/2007/09/performing-a-project-premortem))
- **The Mom Test** — Rob Fitzpatrick ([momtestbook.com](https://www.momtestbook.com/))

---

## Türkçe Özet

**SPARK**, kod yazmaya başlamadan önce ham fikirleri terminaldeki yapay zekâ ajanına (Claude Code, Codex veya Gemini CLI) acımasızca sorgulatan, kapsam sınırlarını, yalın iş modelini (Lean Canvas), en riskli varsayımları (RAT / Pre-Mortem) ve öldürme kriterlerini netleştiren Markdown tabanlı bir fikir atölyesidir.

- **Ajan rehberli kurulum:** Repoyu clone edip klasörü ajanında açtığında `spark.config` yoksa ajan [`SETUP.md`](SETUP.md) akışını başlatır; dilini, özel fikir reponu ve istersen Notion bağlantını tek tek sorarak kurar. Gizli anahtarlar sohbetten geçmez, terminalde gizli girişle yalnızca yerel `.env` dosyasına yazılır; ajansız kurmak istersen doğrudan `./install.sh` çalıştırabilirsin.
- **Özel kütüphane:** Fikirlerin `library/` altında ayrı bir yerel (ve istersen kendi private GitHub) deposunda tutulur; bu klasör `.gitignore` içindedir ve `SPARK` reposuna asla girmez.
- **Güven ve lisans:** Telemetri yoktur, MIT lisanslıdır; ağ bağlantısı yalnızca kendi özel Git repona push için kullanılır.
