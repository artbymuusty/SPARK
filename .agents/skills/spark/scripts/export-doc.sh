#!/usr/bin/env bash
set -euo pipefail

# On-demand export of a Markdown or Marp file to PDF or PPTX under <LIBRARY_DIR>/<idea>/_exports/ (gitignored).
# Keeps the idea library strictly Markdown-only in Git.

usage() {
  cat <<'EOF'
Usage:
  .agents/skills/spark/scripts/export-doc.sh <library/idea-slug/file.md> [pdf|pptx]

Examples:
  .agents/skills/spark/scripts/export-doc.sh library/sample-idea/pitch-deck.md pdf
  .agents/skills/spark/scripts/export-doc.sh library/sample-idea/pitch-deck.md pptx
  .agents/skills/spark/scripts/export-doc.sh library/sample-idea/spark.md pdf
EOF
}

if [[ $# -lt 1 || $# -gt 2 ]]; then
  usage >&2
  exit 1
fi

INPUT="$1"
FORMAT="${2:-pdf}"

if [[ ! -f "$INPUT" ]]; then
  echo "ERROR: File not found: $INPUT" >&2
  exit 1
fi

if [[ "$FORMAT" != "pdf" && "$FORMAT" != "pptx" ]]; then
  echo "ERROR: Unsupported format: $FORMAT (expected pdf or pptx)" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SPARK_ROOT="$(cd "${SCRIPT_DIR}/../../../.." && pwd)"

# Read LIBRARY_DIR safely from spark.config if present (no eval/source).
LIBRARY_DIR="library"
if [[ -f "${SPARK_ROOT}/spark.config" ]]; then
  cfg_val="$(python3 - "${SPARK_ROOT}/spark.config" <<'PY'
import os, re, sys
from pathlib import Path
for raw in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    if k.strip() == "LIBRARY_DIR":
        v = v.strip()
        if v.startswith(('"', "'")) and len(v) >= 2 and v[-1] == v[0]:
            v = v[1:-1]
        else:
            v = re.sub(r"\s+#.*$", "", v).strip()
        print(os.path.expandvars(os.path.expanduser(v)))
        break
PY
)"
  if [[ -n "$cfg_val" ]]; then
    LIBRARY_DIR="$cfg_val"
  fi
fi

if [[ "$LIBRARY_DIR" == /* ]]; then
  LIBRARY_ROOT="$LIBRARY_DIR"
else
  LIBRARY_ROOT="${SPARK_ROOT}/${LIBRARY_DIR}"
fi

ABS_INPUT="$(cd "$(dirname "$INPUT")" && pwd)/$(basename "$INPUT")"
STEM="$(basename "$ABS_INPUT" .md)"

if [[ "$ABS_INPUT" == "${LIBRARY_ROOT}/"* ]]; then
  REL_PATH="${ABS_INPUT#"${LIBRARY_ROOT}"/}"
  TOP_SEG="${REL_PATH%%/*}"
  if [[ "$REL_PATH" == */* && -d "${LIBRARY_ROOT}/${TOP_SEG}" ]]; then
    OUT_DIR="${LIBRARY_ROOT}/${TOP_SEG}/_exports"
  else
    OUT_DIR="${LIBRARY_ROOT}/_exports"
  fi
else
  OUT_DIR="$(dirname "$ABS_INPUT")/_exports"
fi

OUT_FILE="${OUT_DIR}/${STEM}.${FORMAT}"
mkdir -p "$OUT_DIR"

CHROME_BIN=""
for candidate in \
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  "$(command -v google-chrome 2>/dev/null || true)" \
  "$(command -v chromium 2>/dev/null || true)" \
  "$(command -v chromium-browser 2>/dev/null || true)"; do
  if [[ -n "$candidate" && -x "$candidate" ]]; then
    CHROME_BIN="$candidate"
    export CHROME_PATH="$CHROME_BIN"
    break
  fi
done

is_marp=0
if head -n 15 "$ABS_INPUT" | grep -qE '^marp:[[:space:]]*true'; then
  is_marp=1
fi

run_marp() {
  if command -v marp >/dev/null 2>&1; then
    marp "$@"
  else
    npx --yes @marp-team/marp-cli "$@"
  fi
}

if [[ "$FORMAT" == "pptx" || "$is_marp" -eq 1 ]]; then
  run_marp "$ABS_INPUT" --"$FORMAT" --allow-local-files -o "$OUT_FILE"
elif command -v pandoc >/dev/null 2>&1; then
  pandoc "$ABS_INPUT" -o "$OUT_FILE"
elif [[ -n "$CHROME_BIN" ]]; then
  TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/spark-export-XXXXXX")"
  trap 'rm -rf "$TMP_DIR"' EXIT
  BODY_MD="$TMP_DIR/body.md"
  HTML_FILE="$TMP_DIR/doc.html"

  python3 - "$ABS_INPUT" "$BODY_MD" <<'PY'
import re, sys
from pathlib import Path
text = Path(sys.argv[1]).read_text(encoding="utf-8")
text = re.sub(r"^---\s*\n.*?\n---\s*\n?", "", text, count=1, flags=re.DOTALL)
Path(sys.argv[2]).write_text(text, encoding="utf-8")
PY

  if command -v marked >/dev/null 2>&1; then
    BODY_HTML="$(marked -i "$BODY_MD")"
  else
    BODY_HTML="$(npx --yes marked -i "$BODY_MD")"
  fi

  cat > "$HTML_FILE" <<EOF
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  @page { size: A4; margin: 18mm; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; font-size: 11pt; line-height: 1.55; color: #111; }
  h1, h2, h3 { margin-top: 1.2em; break-after: avoid; }
  table { border-collapse: collapse; width: 100%; margin: 12px 0; font-size: 9.5pt; }
  th, td { border: 1px solid #d0d7de; padding: 6px 8px; text-align: left; vertical-align: top; }
  th { background: #f6f8fa; }
  blockquote { border-left: 3px solid #d0d7de; margin: 10px 0; padding: 2px 12px; color: #444; }
  code { background: #f3f4f6; padding: 1px 4px; border-radius: 3px; font-size: 9.5pt; }
</style>
</head>
<body>
${BODY_HTML}
</body>
</html>
EOF

  "$CHROME_BIN" --headless=new --disable-gpu --no-pdf-header-footer --print-to-pdf="$OUT_FILE" "file://${HTML_FILE}" >/dev/null 2>&1
else
  echo "ERROR: Install pandoc or Chrome/Chromium for PDF export." >&2
  exit 1
fi

echo "Exported (gitignored): $OUT_FILE"
