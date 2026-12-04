#!/usr/bin/env bash
set -euo pipefail

# Safe, non-destructive setup script for SPARK.
# Creates spark.config, initializes the private library/ git repo, installs library git hooks,
# and verifies agent symlinks. Never deletes or silently overwrites existing user files.

SPARK_ROOT="$(cd "$(dirname "$0")" && pwd)"
NON_INTERACTIVE=0

for arg in "$@"; do
  case "$arg" in
    --defaults|--non-interactive|-y)
      NON_INTERACTIVE=1
      ;;
    -h|--help)
      cat <<'EOF'
Usage: ./install.sh [--defaults]

Sets up your local SPARK workspace safely:
  1. Creates spark.config from spark.config.example (gitignored)
  2. Verifies CLAUDE.md, GEMINI.md, and .claude/skills symlinks
  3. Initializes your private idea library directory as a separate Git repo (main)
  4. Optionally links your own private Git remote (never pushes or contacts external servers)
  5. Installs pre-commit and post-commit hooks into the library repository
  6. Generates the initial library INDEX.md

Options:
  --defaults, --non-interactive, -y   Accept safe defaults without prompting
EOF
      exit 0
      ;;
    *)
      echo "ERROR: Unknown option: $arg (use --help)" >&2
      exit 1
      ;;
  esac
done

if [[ ! -t 0 ]]; then
  NON_INTERACTIVE=1
fi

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
  python3 - "$cfg" "$target_key" "$fallback" <<'PY'
import os, re, sys
from pathlib import Path

cfg_path, target, fallback = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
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
        print(os.path.expandvars(os.path.expanduser(v)))
        raise SystemExit(0)
print(fallback)
PY
}

echo "== SPARK Setup =="

# 1. Create or preserve spark.config
CFG_FILE="${SPARK_ROOT}/spark.config"
if [[ -f "$CFG_FILE" ]]; then
  echo "Found existing spark.config (kept untouched)."
else
  if [[ "$NON_INTERACTIVE" -eq 1 ]]; then
    cp "${SPARK_ROOT}/spark.config.example" "$CFG_FILE"
    echo "Created spark.config from spark.config.example."
  else
    lib_dir="$(prompt_value "Idea library directory" "library")"
    proj_dir="$(prompt_value "Graduated projects directory (e.g. \$HOME/Projects)" "")"
    lib_remote="$(prompt_value "Private Git remote URL for your idea library" "")"
    lang="$(prompt_value "Preferred language (en, tr, de, ...)" "en")"
    addr_style="$(prompt_value "Agent address style" "neutral")"

    cat > "$CFG_FILE" <<EOF
# Local SPARK configuration (gitignored).
LIBRARY_DIR="${lib_dir}"
PROJECTS_DIR="${proj_dir}"
LIBRARY_REMOTE="${lib_remote}"
LANGUAGE="${lang}"
ADDRESS_STYLE="${addr_style}"
EOF
    echo "Created spark.config."
  fi
fi

LIBRARY_DIR="$(read_config_key "$CFG_FILE" "LIBRARY_DIR" "library")"
LIBRARY_REMOTE="$(read_config_key "$CFG_FILE" "LIBRARY_REMOTE" "")"

if [[ "$LIBRARY_DIR" == /* ]]; then
  LIBRARY_PATH="$LIBRARY_DIR"
else
  LIBRARY_PATH="${SPARK_ROOT}/${LIBRARY_DIR}"
fi

# 2. Ensure symlinks exist (never overwrite real non-symlink files)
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

# 3. Initialize private idea library directory
mkdir -p "$LIBRARY_PATH"
if [[ ! -d "${LIBRARY_PATH}/.git" ]]; then
  git -C "$LIBRARY_PATH" init -b main >/dev/null
  echo "Initialized private Git repository in ${LIBRARY_PATH} (branch: main)."
else
  echo "Existing Git repository detected in ${LIBRARY_PATH} (kept intact)."
fi

# 4. Seed library/.gitignore and library/README.md only if absent
if [[ ! -f "${LIBRARY_PATH}/.gitignore" ]]; then
  cat > "${LIBRARY_PATH}/.gitignore" <<'EOF'
.DS_Store
_exports/
*.pdf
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

# 5. Connect private remote if configured and origin is not yet set
if [[ -n "$LIBRARY_REMOTE" ]]; then
  if git -C "$LIBRARY_PATH" remote get-url origin >/dev/null 2>&1; then
    existing_origin="$(git -C "$LIBRARY_PATH" remote get-url origin)"
    echo "Library remote 'origin' already set to ${existing_origin} (kept untouched)."
  else
    git -C "$LIBRARY_PATH" remote add origin "$LIBRARY_REMOTE"
    echo "Connected library remote 'origin' -> ${LIBRARY_REMOTE}"
  fi
fi

# 6. Install git hooks into library/.git/hooks/ safely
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

# 7. Generate initial library INDEX.md
chmod +x "${SPARK_ROOT}/.agents/skills/spark/scripts/sync-index.py" \
  "${SPARK_ROOT}/.agents/skills/spark/scripts/export-doc.sh"
python3 "${SPARK_ROOT}/.agents/skills/spark/scripts/sync-index.py"

cat <<EOF

SPARK is ready.
- Workspace: ${SPARK_ROOT}
- Private library: ${LIBRARY_PATH} (gitignored from SPARK)
- Next step: open Claude Code, Codex, or Gemini CLI in ${SPARK_ROOT} and pitch your first idea.
EOF
