# Ready Actions (A / B / C / D)

After the user chooses an option in Step 6, execute only the selected branch.

## Option A — Pitch Deck (Marp)

1. Create `<LIBRARY_DIR>/shelf/<idea-slug>/pitch-deck.md` from `_templates/pitch-deck.md` (in `LANGUAGE`).
2. Populate slides strictly from evidence in `spark.md`, `decisions.md`, `research/`, and `interviews.md` (if present). Do not invent unsupported market figures.
3. Follow this exact slide sequence:
   1. Cover
   2. **Problem**
   3. **Solution**
   4. **Target Audience / Market**
   5. **Business Model**
   6. **Competitors**
   7. **Risks & Kill Criteria**
   8. **Roadmap**
   9. **Ask / Needs**
4. Export a draft preview into `_exports/` (gitignored) when reviewing:
   ```bash
   ./spark export <LIBRARY_DIR>/shelf/<idea-slug>/pitch-deck.md pdf
   ./spark export <LIBRARY_DIR>/shelf/<idea-slug>/pitch-deck.md pptx
   ```
5. **Approved final deck rule:** Only after the user explicitly approves the deck, export the final PDF on the shelf (overwriting any previous approved version, max 15 MB) and prepare the Notion-only PPTX in `_exports/` (PPTX is never committed to GitHub):
   ```bash
   ./spark export <LIBRARY_DIR>/shelf/<idea-slug>/pitch-deck.md pdf --approve
   ```
   Then commit in `<LIBRARY_DIR>/`: `spark(<idea-slug>): Ready — approved pitch deck published` (when Notion is enabled, `post-commit` or `./spark notion sync <idea-slug>` uploads both approved `pitch-deck.pdf` and `pitch-deck.pptx` — plus selected/deck-referenced non-Notion images — to `Spark Files`, replacing earlier versions).

## Option B — Convert to a Project (`Ready` → `Graduated`)

**Prerequisite:** Obtain explicit user approval before creating any folder outside this workspace. If `PROJECTS_DIR` in `spark.config` is empty, ask the user for the destination path first.

1. Verify `<PROJECTS_DIR>/<idea-slug>/` does not already exist; if it does, stop and ask for another folder name rather than overwriting.
2. Create the approved project folder and write expanded starting documents **strictly inside the new project folder**:
   - `<PROJECTS_DIR>/<idea-slug>/handoff.md` — project entry document linking to the docs below.
   - `<PROJECTS_DIR>/<idea-slug>/docs/vision-prd.md` — lean PRD expanded from `spark.md` vision, IN/OUT boundaries, growth ceiling, and `decisions.md`.
   - `<PROJECTS_DIR>/<idea-slug>/docs/business-model.md` — validated Lean Canvas and evidence notes.
   - `<PROJECTS_DIR>/<idea-slug>/docs/research-summary.md` — cited synthesis of `research/` and `interviews.md`.
   - `<PROJECTS_DIR>/<idea-slug>/docs/milestones.md` — initial milestones, remaining risks, and open questions.
3. **Single-maintenance rule on the library side (no parallel duplication):**
   - Keep `<LIBRARY_DIR>/shelf/<idea-slug>/` as a frozen archive; never copy project files back into `<LIBRARY_DIR>/`.
   - Update only `<LIBRARY_DIR>/shelf/<idea-slug>/spark.md`:
     - Frontmatter: status → `Graduated`, project path → `<PROJECTS_DIR>/<idea-slug>/`
     - Directly below the `# <Idea Name>` heading: `Project: <PROJECTS_DIR>/<idea-slug>/` (or `Proje: ...` in Turkish)
     - Status history: append `Ready → Graduated`
4. Run `./spark index` and commit in `<LIBRARY_DIR>/`:
   `spark(<idea-slug>): Ready → Graduated — project initialized`

## Option C — Both

Complete **Option A** first (`pitch-deck.md`, and approved `pitch-deck.pdf` if approved), then run **Option B** with explicit user approval. On the library side, update only `Graduated` + project path to avoid maintaining docs in two places.

## Option D — Park (`Parked`)

1. Set status to `Parked` in `<LIBRARY_DIR>/shelf/<idea-slug>/spark.md` and log the brief reason in Status History (never delete the idea).
2. Run `./spark index` and commit in `<LIBRARY_DIR>/`:
   `spark(<idea-slug>): Ready → Parked — <short reason>`
