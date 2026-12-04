#!/usr/bin/env bash
set -euo pipefail

# Safe, idempotent setup script for SPARK.
# Works interactively (standalone, mirroring SETUP.md), non-interactively via CLI flags
# (driven by an AI agent), or with --defaults (local library, Notion disabled).
# Secrets are NEVER accepted on CLI arguments — only via hidden terminal input (read -s) into .env.

SPARK_ROOT="$(cd "$(dirname "$0")" && pwd)"
NON_INTERACTIVE=0
DEFAULTS_MODE=0
NOTION_SECRET_ONLY=0

CLI_LANGUAGE=""
CLI_LIBRARY_DIR=""
CLI_PROJECTS_DIR=""
CLI_LIBRARY_REMOTE=""
CLI_ADDRESS_STYLE=""
CLI_NOTION_ENABLED=""
CLI_NOTION_DB_ID=""
CLI_NOTION_TITLE_PROP=""
CLI_NOTION_DESC_PROP=""

usage() {
  cat <<'EOF'
Usage: ./install.sh [OPTIONS]

Sets up your local SPARK workspace safely (never deletes or overwrites existing data silently):
  1. Configures spark.config (language, private library path/remote, optional Notion mapping)
  2. Collects optional NOTION_API_KEY strictly via hidden terminal input (read -s) into .env (chmod 600)
  3. Verifies CLAUDE.md, GEMINI.md, and .claude/skills symlinks
  4. Initializes your private idea library as a separate Git repo (branch: main)
  5. Installs pre-commit and post-commit hooks into the library repository
  6. Generates the initial library INDEX.md

Options:
  --defaults, -y                Accept safe defaults (local library, Notion disabled, no prompts)
  --non-interactive             Apply provided flags without prompting (missing fields keep existing/defaults)
  --notion-secret               Prompt only for NOTION_API_KEY via hidden terminal input and save to .env
  --language <code|name>        Set LANGUAGE (e.g. en, tr, de)
  --library-dir <path>          Set LIBRARY_DIR (default: library)
  --projects-dir <path>         Set PROJECTS_DIR
  --library-remote <url>        Set private LIBRARY_REMOTE URL
  --address-style <style>       Set ADDRESS_STYLE (default: neutral)
  --notion-enabled <true|false> Enable or disable Notion mapping in spark.config
  --notion-db-id <id>           Set NOTION_DATABASE_ID
  --notion-title-prop <name>    Set NOTION_TITLE_PROP
  --notion-desc-prop <name>     Set NOTION_DESC_PROP
  -h, --help                    Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --defaults|-y)
      DEFAULTS_MODE=1
      NON_INTERACTIVE=1
      shift
      ;;
    --non-interactive)
      NON_INTERACTIVE=1
      shift
      ;;
    --notion-secret)
      NOTION_SECRET_ONLY=1
      shift
      ;;
    --language)
      CLI_LANGUAGE="${2:?missing value for --language}"
      shift 2
      ;;
    --library-dir)
      CLI_LIBRARY_DIR="${2:?missing value for --library-dir}"
      shift 2
      ;;
    --projects-dir)
      CLI_PROJECTS_DIR="${2:?missing value for --projects-dir}"
      shift 2
      ;;
    --library-remote)
      CLI_LIBRARY_REMOTE="${2:?missing value for --library-remote}"
      shift 2
      ;;
    --address-style)
      CLI_ADDRESS_STYLE="${2:?missing value for --address-style}"
      shift 2
      ;;
    --notion-enabled)
      CLI_NOTION_ENABLED="${2:?missing value for --notion-enabled}"
      shift 2
      ;;
    --notion-db-id)
      CLI_NOTION_DB_ID="${2:?missing value for --notion-db-id}"
      shift 2
      ;;
    --notion-title-prop)
      CLI_NOTION_TITLE_PROP="${2:?missing value for --notion-title-prop}"
      shift 2
      ;;
    --notion-desc-prop)
      CLI_NOTION_DESC_PROP="${2:?missing value for --notion-desc-prop}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "ERROR: Unknown option: $1 (use --help)" >&2
      exit 1
      ;;
  esac
done

prompt_value() {
  local label="$1"
  local default_val="$2"
  local answer=""
  if [[ "$NON_INTERACTIVE" -eq 1 ]]; then
    printf '%s' "$default_val"
    return
  fi
  if [[ -n "$default_val" ]]; then
    read -r -p "${label} [${default_val}]: " answer || true
  else
    read -r -p "${label} (optional, Enter to skip): " answer || true
  fi
  if [[ -z "$answer" ]]; then
    printf '%s' "$default_val"
  else
    printf '%s' "$answer"
  fi
}

confirm_yes() {
  local question="$1"
  local reply=""
  if [[ "$NON_INTERACTIVE" -eq 1 ]]; then
    return 1
  fi
  read -r -p "${question} [y/N]: " reply || true
  [[ "$reply" =~ ^[Yy]$ ]]
}

read_config_key() {
  local cfg="$1"
  local target_key="$2"
  local fallback="$3"
  local expand_flag="${4:-1}"
  python3 - "$cfg" "$target_key" "$fallback" "$expand_flag" <<'PY'
import os, re, sys
from pathlib import Path

cfg_path, target, fallback, expand_flag = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4] == "1"
if not cfg_path.is_file():
    print(fallback)
    raise SystemExit(0)
for raw in cfg_path.read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    if k.strip() == target:
        v = v.strip()
        if v.startswith(('"', "'")) and len(v) >= 2 and v[-1] == v[0]:
            v = v[1:-1]
        else:
            v = re.sub(r"\s+#.*$", "", v).strip()
        if expand_flag:
            v = os.path.expandvars(os.path.expanduser(v))
        print(v)
        raise SystemExit(0)
print(fallback)
PY
}

has_config_key() {
  local cfg="$1"
  local target_key="$2"
  [[ -f "$cfg" ]] && grep -qE "^[[:space:]]*${target_key}=" "$cfg"
}

upsert_env_secret() {
  local env_file="${SPARK_ROOT}/.env"
  local key_name="$1"
  local secret_val="$2"
  SPARK_SECRET_VALUE="$secret_val" python3 - "$env_file" "$key_name" <<'PY'
import os, sys
from pathlib import Path

env_path = Path(sys.argv[1])
key = sys.argv[2]
val = os.environ["SPARK_SECRET_VALUE"]

lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
out = []
replaced = False
for line in lines:
    if line.strip().startswith(f"{key}="):
        out.append(f'{key}="{val}"')
        replaced = True
    else:
        out.append(line)
if not replaced:
    out.append(f'{key}="{val}"')

env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
os.chmod(env_path, 0o600)
PY
}

has_notion_key_in_env() {
  local env_file="${SPARK_ROOT}/.env"
  [[ -f "$env_file" ]] && grep -qE '^NOTION_API_KEY="?.+"?$' "$env_file"
}

prompt_notion_secret() {
  if [[ "$NON_INTERACTIVE" -eq 1 && "$NOTION_SECRET_ONLY" -eq 0 ]]; then
    return 0
  fi
  if [[ ! -t 0 ]]; then
    echo "NOTE: Run './install.sh --notion-secret' in an interactive terminal to enter NOTION_API_KEY safely."
    return 0
  fi
  local secret_input=""
  echo "Paste your Notion Internal Integration Secret (input is hidden, saved only to local .env):"
  read -r -s -p "NOTION_API_KEY: " secret_input || true
  echo ""
  if [[ -z "$secret_input" ]]; then
    echo "Skipped NOTION_API_KEY (empty input)."
    return 0
  fi
  upsert_env_secret "NOTION_API_KEY" "$secret_input"
  unset secret_input
  echo "Saved NOTION_API_KEY to ${SPARK_ROOT}/.env (chmod 600, gitignored)."
}

extract_github_slug() {
  local url="$1"
  python3 - "$url" <<'PY'
import re, sys
url = sys.argv[1].strip()
m = re.match(r"^(?:https?://github\.com/|git@github\.com:)([^/]+/[^/]+?)(?:\.git)?/?$", url)
if m:
    print(m.group(1))
PY
}

check_remote_privacy() {
  local remote_url="$1"
  local slug
  slug="$(extract_github_slug "$remote_url")"
  if [[ -z "$slug" ]] || ! command -v gh >/dev/null 2>&1; then
    return 0
  fi
  local vis=""
  vis="$(gh repo view "$slug" --json visibility --jq '.visibility' 2>/dev/null || true)"
  if [[ "$vis" == "PUBLIC" ]]; then
    echo "WARNING: ${slug} is PUBLIC. Your personal ideas would be publicly visible!" >&2
    if [[ "$NON_INTERACTIVE" -eq 1 ]]; then
      echo "ERROR: Refusing to attach a PUBLIC repository in non-interactive mode." >&2
      exit 1
    fi
    if ! confirm_yes "Are you sure you want to use this PUBLIC repository?"; then
      return 1
    fi
  fi
  return 0
}

write_spark_config() {
  local cfg_file="$1"
  cat > "$cfg_file" <<EOF
# Local SPARK configuration (gitignored).
# Secrets such as NOTION_API_KEY belong strictly in .env (never in this file).
LIBRARY_DIR="${CFG_LIBRARY_DIR}"
PROJECTS_DIR="${CFG_PROJECTS_DIR}"
LIBRARY_REMOTE="${CFG_LIBRARY_REMOTE}"
LANGUAGE="${CFG_LANGUAGE}"
ADDRESS_STYLE="${CFG_ADDRESS_STYLE}"
NOTION_ENABLED="${CFG_NOTION_ENABLED}"
NOTION_DATABASE_ID="${CFG_NOTION_DB_ID}"
NOTION_TITLE_PROP="${CFG_NOTION_TITLE_PROP}"
NOTION_DESC_PROP="${CFG_NOTION_DESC_PROP}"
EOF
}

if [[ "$NOTION_SECRET_ONLY" -eq 1 ]]; then
  prompt_notion_secret
  exit 0
fi

echo "== SPARK Setup =="

CFG_FILE="${SPARK_ROOT}/spark.config"
CFG_EXITED_BEFORE=0
if [[ -f "$CFG_FILE" ]]; then
  CFG_EXITED_BEFORE=1
fi

# Load existing values (unexpanded so $HOME stays portable in spark.config)
CFG_LIBRARY_DIR="$(read_config_key "$CFG_FILE" "LIBRARY_DIR" "library" 0)"
CFG_PROJECTS_DIR="$(read_config_key "$CFG_FILE" "PROJECTS_DIR" "" 0)"
CFG_LIBRARY_REMOTE="$(read_config_key "$CFG_FILE" "LIBRARY_REMOTE" "" 0)"
CFG_LANGUAGE="$(read_config_key "$CFG_FILE" "LANGUAGE" "en" 0)"
CFG_ADDRESS_STYLE="$(read_config_key "$CFG_FILE" "ADDRESS_STYLE" "neutral" 0)"
CFG_NOTION_ENABLED="$(read_config_key "$CFG_FILE" "NOTION_ENABLED" "false" 0)"
CFG_NOTION_DB_ID="$(read_config_key "$CFG_FILE" "NOTION_DATABASE_ID" "" 0)"
CFG_NOTION_TITLE_PROP="$(read_config_key "$CFG_FILE" "NOTION_TITLE_PROP" "" 0)"
CFG_NOTION_DESC_PROP="$(read_config_key "$CFG_FILE" "NOTION_DESC_PROP" "" 0)"

# Apply explicit CLI overrides if passed
[[ -n "$CLI_LANGUAGE" ]] && CFG_LANGUAGE="$CLI_LANGUAGE"
[[ -n "$CLI_LIBRARY_DIR" ]] && CFG_LIBRARY_DIR="$CLI_LIBRARY_DIR"
[[ -n "$CLI_PROJECTS_DIR" ]] && CFG_PROJECTS_DIR="$CLI_PROJECTS_DIR"
[[ -n "$CLI_LIBRARY_REMOTE" ]] && CFG_LIBRARY_REMOTE="$CLI_LIBRARY_REMOTE"
[[ -n "$CLI_ADDRESS_STYLE" ]] && CFG_ADDRESS_STYLE="$CLI_ADDRESS_STYLE"
[[ -n "$CLI_NOTION_ENABLED" ]] && CFG_NOTION_ENABLED="$CLI_NOTION_ENABLED"
[[ -n "$CLI_NOTION_DB_ID" ]] && CFG_NOTION_DB_ID="$CLI_NOTION_DB_ID"
[[ -n "$CLI_NOTION_TITLE_PROP" ]] && CFG_NOTION_TITLE_PROP="$CLI_NOTION_TITLE_PROP"
[[ -n "$CLI_NOTION_DESC_PROP" ]] && CFG_NOTION_DESC_PROP="$CLI_NOTION_DESC_PROP"

if [[ "$DEFAULTS_MODE" -eq 1 && "$CFG_EXITED_BEFORE" -eq 1 ]]; then
  echo "Found existing spark.config (kept untouched)."
elif [[ "$DEFAULTS_MODE" -eq 1 ]]; then
  cp "${SPARK_ROOT}/spark.config.example" "$CFG_FILE"
  echo "Created spark.config from spark.config.example."
elif [[ "$NON_INTERACTIVE" -eq 1 ]]; then
  if [[ -n "$CFG_LIBRARY_REMOTE" ]]; then
    check_remote_privacy "$CFG_LIBRARY_REMOTE"
  fi
  write_spark_config "$CFG_FILE"
  echo "Wrote spark.config."
else
  # Interactive guided setup: ask only for missing settings on re-run.
  if [[ "$CFG_EXITED_BEFORE" -eq 1 ]]; then
    echo "Existing spark.config found — keeping current values and asking only for missing items."
  fi

  # Step a: Language
  if [[ "$CFG_EXITED_BEFORE" -eq 0 ]] || ! has_config_key "$CFG_FILE" "LANGUAGE"; then
    CFG_LANGUAGE="$(prompt_value "1) Working language (e.g. en, tr, de, es)" "$CFG_LANGUAGE")"
  fi

  # Step b: Library directory, projects dir, private GitHub remote
  if [[ "$CFG_EXITED_BEFORE" -eq 0 ]] || ! has_config_key "$CFG_FILE" "LIBRARY_DIR"; then
    CFG_LIBRARY_DIR="$(prompt_value "2) Idea library directory" "$CFG_LIBRARY_DIR")"
  fi
  if [[ "$CFG_EXITED_BEFORE" -eq 0 ]]; then
    CFG_PROJECTS_DIR="$(prompt_value "   Graduated projects directory (e.g. \$HOME/Projects)" "$CFG_PROJECTS_DIR")"
  fi
  if [[ -z "$CFG_LIBRARY_REMOTE" ]]; then
    echo "3) Private GitHub repository for your idea library:"
    remote_input="$(prompt_value "   Paste existing PRIVATE repo URL, type 'create' to create one, or Enter for local only" "")"
    if [[ "$remote_input" == "create" ]]; then
      if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
        repo_name="$(prompt_value "   New private repository name" "IDEAS")"
        if confirm_yes "   Create PRIVATE GitHub repository '${repo_name}' via gh CLI?"; then
          CFG_LIBRARY_REMOTE="$(gh repo create "$repo_name" --private --json url --jq '.url' 2>/dev/null || true)"
          if [[ -n "$CFG_LIBRARY_REMOTE" && "$CFG_LIBRARY_REMOTE" != *.git ]]; then
            CFG_LIBRARY_REMOTE="${CFG_LIBRARY_REMOTE}.git"
          fi
          echo "   Created private repo: ${CFG_LIBRARY_REMOTE}"
        fi
      else
        echo "   gh CLI is not configured. Create a private repo manually:"
        echo "     1. Open https://github.com/new and enter a repository name."
        echo "     2. Choose 'Private' and click 'Create repository'."
        echo "     3. Paste the repository URL below (or Enter to skip)."
        remote_input="$(prompt_value "   Private repo URL" "")"
        if [[ -n "$remote_input" ]] && check_remote_privacy "$remote_input"; then
          CFG_LIBRARY_REMOTE="$remote_input"
        fi
      fi
    elif [[ -n "$remote_input" ]]; then
      if check_remote_privacy "$remote_input"; then
        CFG_LIBRARY_REMOTE="$remote_input"
      else
        echo "   Skipped public repository."
      fi
    fi
  fi

  # Step c: Optional Notion
  if [[ "$CFG_EXITED_BEFORE" -eq 0 ]] || ! has_config_key "$CFG_FILE" "NOTION_ENABLED"; then
    if confirm_yes "4) Do you also keep ideas in Notion and want to connect it?"; then
      CFG_NOTION_ENABLED="true"
    else
      CFG_NOTION_ENABLED="false"
    fi
  fi

  if [[ "$CFG_NOTION_ENABLED" == "true" ]]; then
    if [[ -z "$CFG_NOTION_DB_ID" ]]; then
      echo "   Notion setup: create an Internal Integration at https://www.notion.so/profile/integrations"
      echo "   Recommended capabilities: Read + Update content ON; Comments & User info OFF (+ Insert content only for a new gallery)."
      echo "   Share ONLY your idea database with it (... -> Connections)."
      CFG_NOTION_DB_ID="$(prompt_value "   Notion database ID (leave empty if creating a new gallery later)" "")"
    fi
    if [[ -n "$CFG_NOTION_DB_ID" && -z "$CFG_NOTION_TITLE_PROP" ]]; then
      CFG_NOTION_TITLE_PROP="$(prompt_value "   Existing Notion title property name" "Name")"
    fi
    if [[ -n "$CFG_NOTION_DB_ID" && -z "$CFG_NOTION_DESC_PROP" ]]; then
      CFG_NOTION_DESC_PROP="$(prompt_value "   Existing Notion description property name" "")"
    fi
    if ! has_notion_key_in_env; then
      prompt_notion_secret
    fi
  fi

  write_spark_config "$CFG_FILE"
  echo "Saved spark.config."
fi

# Resolve expanded library path & remote for repository initialization
LIBRARY_DIR="$(read_config_key "$CFG_FILE" "LIBRARY_DIR" "library" 1)"
LIBRARY_REMOTE="$(read_config_key "$CFG_FILE" "LIBRARY_REMOTE" "" 1)"

if [[ "$LIBRARY_DIR" == /* ]]; then
  LIBRARY_PATH="$LIBRARY_DIR"
else
  LIBRARY_PATH="${SPARK_ROOT}/${LIBRARY_DIR}"
fi

# Ensure symlinks exist (never overwrite real non-symlink files)
ensure_symlink() {
  local link_path="$1"
  local target="$2"
  if [[ -L "$link_path" ]]; then
    return
  fi
  if [[ -e "$link_path" ]]; then
    echo "Skipping symlink (file already exists): $link_path"
    return
  fi
  mkdir -p "$(dirname "$link_path")"
  ln -s "$target" "$link_path"
  echo "Linked $link_path -> $target"
}

ensure_symlink "${SPARK_ROOT}/CLAUDE.md" "AGENTS.md"
ensure_symlink "${SPARK_ROOT}/GEMINI.md" "AGENTS.md"
ensure_symlink "${SPARK_ROOT}/.claude/skills" "../.agents/skills"

# Initialize private idea library directory and shelf/
mkdir -p "${LIBRARY_PATH}/shelf"
if [[ ! -f "${LIBRARY_PATH}/shelf/.gitkeep" ]]; then
  : > "${LIBRARY_PATH}/shelf/.gitkeep"
fi
if [[ ! -d "${LIBRARY_PATH}/.git" ]]; then
  git -C "$LIBRARY_PATH" init -b main >/dev/null
  echo "Initialized private Git repository in ${LIBRARY_PATH} (branch: main)."
else
  echo "Existing Git repository detected in ${LIBRARY_PATH} (kept intact)."
fi

# Seed library/.gitignore and library/README.md only if absent
if [[ ! -f "${LIBRARY_PATH}/.gitignore" ]]; then
  cat > "${LIBRARY_PATH}/.gitignore" <<'EOF'
.DS_Store
_exports/
*.pdf
!shelf/*/pitch-deck.pdf
*.pptx
*.key
.env*
*.log
EOF
  echo "Created ${LIBRARY_PATH}/.gitignore."
fi

if [[ ! -f "${LIBRARY_PATH}/README.md" ]]; then
  cat > "${LIBRARY_PATH}/README.md" <<'EOF'
# Idea Library

Personal idea library managed locally with SPARK.

## Status Flow

`Spark` → `Grilling` → `Researching` → `Ready` → `Graduated` / `Parked` / `Killed`

## Index

All ideas and current statuses: **[INDEX.md](INDEX.md)**
EOF
  echo "Created ${LIBRARY_PATH}/README.md."
fi

# Connect private remote if configured and origin is not yet set
if [[ -n "$LIBRARY_REMOTE" ]]; then
  if git -C "$LIBRARY_PATH" remote get-url origin >/dev/null 2>&1; then
    existing_origin="$(git -C "$LIBRARY_PATH" remote get-url origin)"
    echo "Library remote 'origin' already set to ${existing_origin} (kept untouched)."
  else
    git -C "$LIBRARY_PATH" remote add origin "$LIBRARY_REMOTE"
    echo "Connected library remote 'origin' -> ${LIBRARY_REMOTE}"
  fi
fi

# Install git hooks into library/.git/hooks/ safely
HOOKS_DEST="${LIBRARY_PATH}/.git/hooks"
mkdir -p "$HOOKS_DEST"
for hook_name in pre-commit post-commit; do
  src="${SPARK_ROOT}/.githooks/${hook_name}"
  dst="${HOOKS_DEST}/${hook_name}"
  if [[ ! -f "$src" ]]; then
    continue
  fi
  if [[ -f "$dst" ]]; then
    if cmp -s "$src" "$dst"; then
      continue
    fi
    if confirm_yes "Hook '${hook_name}' already exists in ${HOOKS_DEST}. Overwrite?"; then
      cp "$src" "$dst"
      chmod +x "$dst"
      echo "Updated hook: ${dst}"
    else
      echo "Kept existing hook: ${dst}"
    fi
  else
    cp "$src" "$dst"
    chmod +x "$dst"
    echo "Installed hook: ${dst}"
  fi
done

# Generate initial library INDEX.md
chmod +x "${SPARK_ROOT}/spark" \
  "${SPARK_ROOT}/.agents/skills/spark/scripts/sync-index.py" \
  "${SPARK_ROOT}/.agents/skills/spark/scripts/export-doc.sh" \
  "${SPARK_ROOT}/.agents/skills/spark/scripts/spark-notion.py"
python3 "${SPARK_ROOT}/.agents/skills/spark/scripts/sync-index.py"

cat <<EOF

SPARK is ready.
- Workspace: ${SPARK_ROOT}
- Private library: ${LIBRARY_PATH} (gitignored from SPARK)
- Next step: open Claude Code, Codex, or Gemini CLI in ${SPARK_ROOT} and write your first idea.
EOF
