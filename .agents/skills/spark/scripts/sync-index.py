#!/usr/bin/env python3
"""Regenerate <LIBRARY_DIR>/INDEX.md from every <LIBRARY_DIR>/shelf/<idea>/spark.md status field."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

VALID_STATUSES = [
    "Spark",
    "Grilling",
    "Researching",
    "Ready",
    "Graduated",
    "Parked",
    "Killed",
]

ACTIVE_ORDER = ["Ready", "Researching", "Grilling", "Spark"]
ARCHIVE_ORDER = ["Graduated", "Parked", "Killed"]

IGNORED_DIRS = {"_exports", "_templates", ".git"}


def load_spark_config(spark_root: Path) -> dict[str, str]:
    config: dict[str, str] = {
        "LIBRARY_DIR": "library",
        "LANGUAGE": "en",
    }
    cfg_file = spark_root / "spark.config"
    if not cfg_file.is_file():
        return config
    for raw_line in cfg_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if val.startswith(('"', "'")) and len(val) >= 2 and val[-1] == val[0]:
            val = val[1:-1]
        else:
            val = re.sub(r"\s+#.*$", "", val).strip()
        val = os.path.expandvars(os.path.expanduser(val))
        config[key] = val
    return config


def resolve_library_root(spark_root: Path, config: dict[str, str]) -> Path:
    lib_setting = config.get("LIBRARY_DIR", "library") or "library"
    candidate = Path(lib_setting)
    if candidate.is_absolute():
        return candidate
    return (spark_root / candidate).resolve()


def parse_frontmatter(text: str) -> dict[str, str]:
    data: dict[str, str] = {}
    match = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.DOTALL)
    if match:
        for raw_line in match.group(1).splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or ":" not in line:
                continue
            key, val = line.split(":", 1)
            val = val.strip()
            if val.startswith(('"', "'")) and len(val) >= 2:
                quote = val[0]
                end_idx = val.find(quote, 1)
                if end_idx != -1:
                    val = val[1:end_idx]
            else:
                val = re.sub(r"\s+#.*$", "", val).strip()
            data[key.strip().lower()] = val
    return data


def extract_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def extract_status(text: str, fm: dict[str, str]) -> str:
    for key in ("status", "durum"):
        if fm.get(key):
            return fm[key].strip()
    match = re.search(
        r"^\*{0,2}(?:Status|Durum)\*{0,2}\s*:\s*`?([A-Za-z]+)`?",
        text,
        re.MULTILINE,
    )
    if match:
        return match.group(1).strip()
    return ""


def escape_cell(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", value).replace("|", "\\|").strip()
    return cleaned or "—"


def truncate_summary(value: str, max_len: int = 120) -> str:
    cleaned = re.sub(r"\s+", " ", value).strip()
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + "…"


def render_table(rows: list[dict[str, str]], is_tr: bool) -> list[str]:
    if is_tr:
        header = "| Fikir | Durum | Özet | Dosyalar | Pitch Deck | Güncelleme |"
        folder_label = "klasör"
    else:
        header = "| Idea | Status | Summary | Files | Pitch Deck | Updated |"
        folder_label = "folder"

    out = [header, "| :--- | :--- | :--- | :---: | :---: | :---: |"]
    for rec in rows:
        idea_link = f"[{escape_cell(rec['title'])}](shelf/{rec['slug']}/spark.md)"
        files_link = f"[{folder_label}](shelf/{rec['slug']}/)"
        deck_cell = (
            f"[PDF](shelf/{rec['slug']}/pitch-deck.pdf)"
            if rec["has_pdf"]
            else "—"
        )
        summary_cell = escape_cell(truncate_summary(rec["summary"]))
        out.append(
            f"| {idea_link} | `{rec['status']}` | {summary_cell} | "
            f"{files_link} | {deck_cell} | {escape_cell(rec['updated'])} |"
        )
    return out


def main() -> int:
    spark_root = Path(__file__).resolve().parents[4]
    config = load_spark_config(spark_root)
    library_root = resolve_library_root(spark_root, config)
    shelf_root = library_root / "shelf"
    is_tr = (config.get("LANGUAGE") or "en").lower().startswith("tr")

    if not library_root.is_dir():
        print(f"ERROR: Library directory not found: {library_root}", file=sys.stderr)
        return 1

    shelf_root.mkdir(parents=True, exist_ok=True)

    grouped: dict[str, list[dict[str, str]]] = {s: [] for s in VALID_STATUSES}
    errors: list[str] = []
    total_count = 0

    for child in sorted(shelf_root.iterdir()):
        if not child.is_dir():
            continue
        if child.name.startswith(".") or child.name in IGNORED_DIRS:
            continue
        spark_file = child / "spark.md"
        if not spark_file.is_file():
            continue

        text = spark_file.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
        status = extract_status(text, fm)
        if status not in VALID_STATUSES:
            errors.append(
                f"shelf/{child.name}/spark.md: invalid or missing status ({status!r}); "
                f"expected one of: {', '.join(VALID_STATUSES)}"
            )
            continue

        title = fm.get("idea") or fm.get("fikir") or extract_title(text, child.name)
        summary = fm.get("summary") or fm.get("ozet") or "—"
        updated = (
            fm.get("updated")
            or fm.get("guncelleme")
            or fm.get("created")
            or fm.get("olusturma")
            or "—"
        )
        has_pdf = (child / "pitch-deck.pdf").is_file()

        grouped[status].append(
            {
                "slug": child.name,
                "title": title,
                "status": status,
                "summary": summary,
                "updated": updated,
                "has_pdf": has_pdf,
            }
        )
        total_count += 1

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    for status in VALID_STATUSES:
        grouped[status].sort(key=lambda r: (r["updated"], r["slug"].lower()), reverse=True)

    if is_tr:
        header_comment = "<!-- OTOMATIK URETILIR - ELLE DUZENLEMEYIN -->"
        title_line = "# Fikir İndeksi"
        subtitle = "> Her `shelf/<fikir-adi>/spark.md` dosyasındaki durum alanından otomatik üretilir."
        summary_h = "## Özet"
        empty_msg = "_Rafta henüz kayıtlı fikir yok._"
        archive_h = "## Arşiv"
    else:
        header_comment = "<!-- AUTO-GENERATED - DO NOT EDIT BY HAND -->"
        title_line = "# Idea Index"
        subtitle = "> Auto-generated from each `shelf/<idea-slug>/spark.md` status field."
        summary_h = "## Summary"
        empty_msg = "_No ideas on the shelf yet._"
        archive_h = "## Archive"

    lines: list[str] = [
        header_comment,
        "",
        title_line,
        "",
        subtitle,
        "",
        summary_h,
        "",
        " · ".join(f"**{s}:** {len(grouped[s])}" for s in VALID_STATUSES),
        "",
    ]

    if total_count == 0:
        lines.append(empty_msg)
    else:
        for status in ACTIVE_ORDER:
            if grouped[status]:
                lines.extend([f"## {status}", ""])
                lines.extend(render_table(grouped[status], is_tr))
                lines.append("")

        archive_rows: list[dict[str, str]] = []
        for status in ARCHIVE_ORDER:
            archive_rows.extend(grouped[status])
        if archive_rows:
            lines.extend([archive_h, ""])
            lines.extend(render_table(archive_rows, is_tr))
            lines.append("")

    if lines[-1] != "":
        lines.append("")
    index_path = library_root / "INDEX.md"
    index_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Updated {index_path} ({total_count} ideas).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
