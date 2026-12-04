---
name: spark
description: Run the SPARK 6-step idea-incubation workflow (storing ideas under <LIBRARY_DIR>/shelf/). Use whenever a new raw idea is pitched or pulled from Notion inbox, an existing idea advances through grilling, Lean Canvas, Riskiest Assumption / pre-mortem, primary-source research, Mom Test interviews, or Ready graduation / pitch deck decisions.
---

# SPARK Workflow

A 6-stage discipline that stress-tests a raw idea's vision, business model, evidence, and kill criteria before any code is written.

**Invariants:**
- Check `spark.config` at the workspace root: use `LIBRARY_DIR` (default `library`), `PROJECTS_DIR` (default empty), `LANGUAGE` (default match user's language / `en`), and `ADDRESS_STYLE` (default `neutral`).
- Store every idea under `<LIBRARY_DIR>/shelf/<idea-slug>/`. Never copy SPARK system files (`AGENTS.md`, `.agents/`, `_templates/`, etc.) into `<LIBRARY_DIR>/`.
- Write Markdown decision and research documents only; never write application or prototype code in this workspace.
- Never delete an idea (`Killed`, `Parked`, and `Graduated` ideas remain on the shelf).
- Record only settled decisions in `<LIBRARY_DIR>/shelf/<idea-slug>/decisions.md`; never dump raw chat transcripts.
- Run `./spark index` (`python3 .agents/skills/spark/scripts/sync-index.py`) whenever creating an idea, publishing an approved `pitch-deck.pdf`, or changing status in `spark.md`.
- Commit once at the end of each completed stage inside `<LIBRARY_DIR>/`:
  `git -C <LIBRARY_DIR> add -A && git -C <LIBRARY_DIR> commit -m "spark(<idea-slug>): <stage> — <one-line summary>"`
  (never add agent co-author trailers).
- Place attachments only under `<LIBRARY_DIR>/shelf/<idea-slug>/assets/` (max 5 MB per file; link only if larger).
- Do not write outside this workspace except in Step 6 Option B/C with explicit user approval.

## Step 1 — Grill (`Spark` → `Grilling`)

**Hard gate — on a new idea (whether typed directly or pulled via `./spark inbox --pull`), your first reply is ALWAYS only grilling questions:**
- Do **not** fill in the **Vision** or **Business Model** sections of `spark.md` before the user answers.
- If pulled from Notion inbox (`./spark inbox --pull <selector>`), `spark.md` starts in `Spark` with only frontmatter + raw spark description; Vision and Business Model remain empty until grilling answers arrive.

1. Apply the **`grilling`** skill directly (use `grilling`, not the manual-only `grill-me` shortcut) and ask **5–7 tough, numbered questions**, each paired with a concrete recommendation or counter-argument covering:
   - Real pain and current workarounds (how do people solve this today?)
   - Narrowest initial segment (who are the first 10–50 users?)
   - Hard boundaries: what is IN scope and what is explicitly OUT of scope (anti-goals)
   - Growth ceiling (how big should this get, and where do we intentionally stop?)
   - Why now, and why existing tools are insufficient
2. After receiving answers, run at most one short follow-up round only if a critical gap remains.
3. Choose a short lowercase hyphenated slug (`<idea-slug>`). Initialize `<LIBRARY_DIR>/shelf/<idea-slug>/` from `_templates/spark.md` and `_templates/decisions.md` (localized to `LANGUAGE`) if not already created from inbox.
4. Fill **Section 1 (Vision)** of `spark.md` from the user's answers, set status to `Grilling`, log the status transition, capture settled choices in `decisions.md`, run `./spark index`, and commit in `<LIBRARY_DIR>/`:
   `spark(<idea-slug>): Spark → Grilling — vision and scope boundaries settled`

**Done when:** 5–7 tough questions were asked first with no premature draft, Vision is populated from answers, settled decisions are in `decisions.md`, `INDEX.md` is updated, and the stage is committed.

## Step 2 — Expand (Lean Canvas)

1. Fill all 9 boxes of **Section 2 (Business Model — Lean Canvas Hypotheses)** in `spark.md`: Problem, Customer Segments, Unique Value Proposition, Solution, Channels, Revenue Streams, Cost Structure, Key Metrics, Unfair Advantage.
2. Phrase every box as a lean, falsifiable **hypothesis** and leave its status as `Hypothesis` (or localized equivalent). Do not build detailed financial spreadsheets or multi-year projections.
3. Confirm key business-model trade-offs with the user and record settled choices in `decisions.md`.

**Done when:** All 9 Lean Canvas boxes are written as distinct, testable hypotheses.

## Step 3 — Research Map (RAT + Pre-Mortem)

1. Extract every critical assumption from Vision and Lean Canvas and rank them by **Riskiest Assumption Test (RAT)** order — the assumption whose falsification kills the idea alone goes at `[R1]`.
2. Run a concrete **Pre-Mortem**: *"12 months from now this project has failed — why?"* Write the top 3–5 realistic failure modes.
3. Write the outputs into `spark.md`:
   - **Section 3:** Riskiest Assumptions (RAT) + Pre-Mortem
   - **Section 4 (Research Queue):** Ordered concrete questions linked to `[R1]`, `[R2]`, ..., tagged `[Desk]` or `[Field]` (or localized `[Masa başı]` / `[Saha]`).
   - **Section 5 (Kill Criteria):** Observable, falsifiable stop conditions (*"If X proves true, we kill or fundamentally pivot"*).
4. Summarize the queue and kill criteria for user confirmation, record any decision in `decisions.md`, run `./spark index`, and commit in `<LIBRARY_DIR>/`:
   `spark(<idea-slug>): Grilling — Lean Canvas, RAT, and kill criteria added`

**Done when:** Risks are ranked by lethality, pre-mortem is written, every queue question maps to a risk, kill criteria are falsifiable, and the stage is committed.

## Step 4 — Desk Research (`Grilling` → `Researching`)

1. Set `spark.md` status to `Researching`, update status history, and run `./spark index`.
2. Run the `research` skill on `[Desk]` queue items against primary sources.
3. Save findings to `<LIBRARY_DIR>/shelf/<idea-slug>/research/<topic-slug>.md`: **never copy article or source body text** — write concise summaries in your own words with primary-source URLs.
4. Update `spark.md`:
   - Update Lean Canvas hypothesis rows with evidence status (`Validated` / `Disproved` / `Uncertain`) and links to `research/` notes.
   - Check off answered Research Queue items (`[x]`) with note links.
   - Log newly settled decisions in `decisions.md`.
5. **Kill check:** If any Kill Criterion triggers, pause immediately, present the evidence plainly, and ask whether to mark `Killed`, `Parked`, or pivot.
   - If `Killed`, do not delete the folder: set status to `Killed`, add a 2–3 sentence `## Why It Died` (or localized equivalent) summary right beneath the `# <Idea Name>` heading in `spark.md`, run `./spark index`, and commit (`spark(<idea-slug>): Researching → Killed — ...`).
6. Commit the completed desk-research stage in `<LIBRARY_DIR>/`:
   `spark(<idea-slug>): Grilling → Researching — ...`

**Done when:** Critical `[Desk]` questions are answered with own-words cited `research/` notes, `spark.md` reflects the evidence, any triggered kill criterion is surfaced honestly, and the stage is committed.

## Step 5 — Field Validation (Mom Test + `to-questionnaire`)

Run only when queue items cannot be answered at a desk or require input from someone else:

1. For `[Field]` queue items, create `<LIBRARY_DIR>/shelf/<idea-slug>/interviews.md` from `_templates/interviews.md`.
   - **Mom Test rules:** Talk about their life and current workflow without pitching the idea; ask for concrete past examples and real spend/workarounds rather than hypotheticals; talk less and listen more.
   - **Privacy rule:** Never write real names (`P1`, `P2`, ... or `K1`, `K2`, ...; role and context only). Never record phones, emails, or addresses.
   - As interview notes arrive, log them in `interviews.md` and update `spark.md` evidence.
2. For decisions the user cannot make alone, invoke `to-questionnaire` and save the document inside `<LIBRARY_DIR>/shelf/<idea-slug>/`.
3. Commit the field stage in `<LIBRARY_DIR>/`:
   `spark(<idea-slug>): Researching — field validation notes recorded`

**Done when:** Field questions have anonymized Mom Test guides or targeted questionnaires, findings are reflected in `spark.md` and `decisions.md`, and the stage is committed.

## Step 6 — Ready Gate (`Researching` → `Ready`)

Enter this step **only** when every Kill Criterion has been survived and every critical item in the Research Queue is answered with evidence:

1. Set `spark.md` status to `Ready`, update status history, and run `./spark index`.
2. Generate `<LIBRARY_DIR>/shelf/<idea-slug>/handoff.md` from `_templates/handoff.md`.
3. Commit in `<LIBRARY_DIR>/`: `spark(<idea-slug>): Researching → Ready — handoff prepared`.
4. Ask the user with these exact four options (in `LANGUAGE`) and wait:

   > **What should we do with this idea?**
   > - **A) Pitch deck:** Generate a Marp Markdown presentation from `spark.md` + `research/` (drafts export to `_exports/`; once approved, final `pitch-deck.pdf` is committed on the shelf).
   > - **B) Convert to a project:** With your approval, create `<PROJECTS_DIR>/<idea-slug>/`, expand and carry over the docs with `handoff.md` as the starter doc, and mark this shelf record `Graduated` with the project path.
   > - **C) Both.**
   > - **D) Park it (`Parked`).**

5. Once the user chooses, read [`references/ready-actions.md`](references/ready-actions.md) and execute only the chosen branch.

**Done when:** `handoff.md` exists, `INDEX.md` is synced, the Ready stage is committed, and the chosen A/B/C/D action is completed within approval boundaries.
