# SPARK Guided Setup

Run this flow whenever `spark.config` does not exist at the workspace root.
Ask **one question per step** and wait for the user's answer before moving to the next step.

## Hard Secret Rule (Always Active)

- **Never** ask the user to paste a Notion API key or any secret into the chat.
- **Never** print, echo, or log API keys anywhere.
- API keys are entered strictly by the user via a hidden terminal prompt (`read -s` in `./install.sh`) and stored only in local `.env` (gitignored, mode `600`).
- Check only whether a key is present (`grep -q '^NOTION_API_KEY=.\+' .env`); never read or display its value.
- **If the user pastes an API key into the chat anyway:** do **not** use or save it. Immediately warn them to revoke/rotate that token in Notion (`notion.so/profile/integrations`) and enter the fresh token via `./install.sh --notion-secret` in their terminal.

---

## Step a — Language

Ask **only this question** first:

> Which language should we work in? (e.g. English, Türkçe, Deutsch, Español)

Wait for the answer. Record it as `LANGUAGE` (ISO code such as `en`, `tr`, `de`, `es`) and conduct every remaining step in that language.

## Step b — Private Idea Library Repository

Explain in one sentence that ideas live in `library/` as a **separate private Git repository** (gitignored by SPARK).

Ask one question:

> Do you already have a **private** GitHub repository for your idea library? If yes, share its URL. If not, tell me the repo name you want to create (or say "local only" to skip a remote for now).

Branch on the answer:

1. **User wants to create a new private repo:**
   - Check whether `gh` CLI is installed and authenticated (`gh auth status`).
   - If `gh` is ready: ask explicit confirmation for the repo name, then run `gh repo create <name> --private` and capture its URL.
   - If `gh` is not available: explain in 3 short steps:
     1. Open `https://github.com/new` and enter a repository name.
     2. Select **Private** and click **Create repository**.
     3. Paste the repository URL here.
     Wait for the URL.
2. **User provides an existing repo URL:**
   - Verify repository visibility (`gh repo view <owner/repo> --json visibility` if `gh` is available; otherwise ask the user to confirm it is private).
   - **If the repository is PUBLIC:** stop, warn clearly that personal ideas would be publicly visible, and do **not** continue unless the user switches to a private repo or explicitly confirms proceeding anyway.
3. **Local only:** leave `LIBRARY_REMOTE` empty.

## Step c — Notion (Optional)

Ask one question:

> Do you also keep your ideas in Notion and want to connect it? (Yes / No)

- **No:** skip Notion (`NOTION_ENABLED="false"`) and proceed to Step d.
- **Yes:**
  1. Ask which mode they prefer (one question):
     - **(1) Connect an existing Notion database**
     - **(2) Create a new SPARK idea gallery from template**
  2. Give concise setup instructions for Notion permissions:
     1. Open `https://www.notion.so/profile/integrations` and create an **Internal Integration**.
     2. Recommended capabilities: enable **Read content** and **Update content**; keep **Comments** and **User information** OFF (enable **Insert content** if creating a new gallery or uploading files to `Spark Files` via Notion File Upload API).
     3. Copy its Integration Secret, **do not paste it in chat** — run `./install.sh --notion-secret` in your terminal to save it via a hidden prompt into local `.env` (`chmod 600`).
     4. Open your target Notion database (or parent page for option 2), click `...` → **Connections**, and connect **only** that database/page (never share unrelated pages).
  3. If **(1) existing database**:
     - Ask for the database ID (or link), write `NOTION_DATABASE_ID` into `spark.config`, and once `.env` has `NOTION_API_KEY`, run `./spark notion inspect` (read-only) to show the database's existing properties and card count.
     - Ask **which existing property holds the idea title** (`NOTION_TITLE_PROP`) and **which holds the description** (`NOTION_DESC_PROP`).
     - State clearly: existing cards, titles, descriptions, files, links, views, and existing properties are **never** modified or deleted; add the 6 SPARK tracking properties (`Spark Status`, `Shelf Link`, `Pitch Deck`, `Spark Updated`, `Spark Summary`, `Spark Files` — or localized equivalents) **only** after explicit user approval using `./spark notion init-schema --confirm`.

## Step d — Run `./install.sh`

1. Run `./install.sh` non-interactively with the collected non-secret settings (never pass secrets on the command line):
   ```bash
   ./install.sh \
     --non-interactive \
     --language "<LANGUAGE>" \
     --library-dir "library" \
     --library-remote "<LIBRARY_REMOTE>" \
     --notion-enabled "<true|false>" \
     --notion-db-id "<NOTION_DATABASE_ID>" \
     --notion-title-prop "<NOTION_TITLE_PROP>" \
     --notion-desc-prop "<NOTION_DESC_PROP>"
   ```
   *(Omit empty optional flags.)*
2. If Notion was enabled and `.env` does not yet contain `NOTION_API_KEY`:
   - Instruct the user to run `./install.sh --notion-secret` directly in their terminal to enter the token via hidden prompt (`read -s`), saved only to `.env`.
   - After they confirm, verify presence only (`grep -q '^NOTION_API_KEY=.\+' .env`) without printing the file.

## Step e — Ready for the First Idea

Confirm that `spark.config` exists and `library/INDEX.md` is ready, then tell the user (in their chosen `LANGUAGE`):

> We're ready. Write your first idea (or run `./spark inbox` to pick a card from Notion).

When they share their first idea (or pick a Notion card), immediately follow `.agents/skills/spark/SKILL.md` Step 1 (ask 5–7 relentless `grilling` questions before writing Vision or Business Model).
