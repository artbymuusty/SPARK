#!/usr/bin/env python3
"""Regenerate <LIBRARY_DIR>/INDEX.md from every <LIBRARY_DIR>/<idea>/spark.md status field."""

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

SORT_ORDER = {
    "Ready": 0,
    "Researching": 1,
    "Grilling": 2,
    "Spark": 3,
    "Parked": 4,
    "Graduated": 5,
    "Killed": 6,
}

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


def count_research_queue(text: str) -> tuple[int, int]:
    section = re.search(
        r"^##\s+4\.\s+(?:Research Queue|Araştırma Kuyruğu).*?(?=^##\s+|\Z)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    if not section:
        return 0, 0
    done = len(re.findall(r"^\s*-\s+\[[xX]\]", section.group(0), re.MULTILINE))
    todo = len(re.findall(r"^\s*-\s+\[ \]", section.group(0), re.MULTILINE))
    return done, done + todo


def escape_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip() or "-"


def main() -> int:
    spark_root = Path(__file__).resolve().parents[4]
    config = load_spark_config(spark_root)
    library_root = resolve_library_root(spark_root, config)
    lang = (config.get("LANGUAGE") or "en").lower()

    if not library_root.is_dir():
        print(f"ERROR: Library directory not found: {library_root}", file=sys.stderr)
        return 1

    records: list[dict[str, str]] = []
    errors: list[str] = []

    for child in sorted(library_root.iterdir()):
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
                f"{child.name}/spark.md: invalid or missing status ({status!r}); "
                f"expected one of: {', '.join(VALID_STATUSES)}"
            )
            continue

        title = fm.get("idea") or fm.get("fikir") or extract_title(text, child.name)
        summary = fm.get("summary") or fm.get("ozet") or "-"
        updated = (
            fm.get("updated")
            or fm.get("guncelleme")
            or fm.get("created")
            or fm.get("olusturma")
            or "-"
        )
        done, total = count_research_queue(text)
        queue_str = f"{done}/{total}" if total > 0 else "-"

        records.append(
            {
                "slug": child.name,
                "title": title,
                "status": status,
                "queue": queue_str,
                "updated": updated,
                "summary": summary,
            }
        )

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    records.sort(key=lambda r: (SORT_ORDER[r["status"]], r["slug"].lower()))

    counts = {s: 0 for s in VALID_STATUSES}
    for rec in records:
        counts[rec["status"]] += 1

    if lang.startswith("tr"):
        header_comment = "<!-- OTOMATIK URETILIR - ELLE DUZENLEMEYIN -->"
        title_line = "# Fikir İndeksi"
        subtitle = "> Her fikir klasöründeki `spark.md` durum alanından otomatik üretilir."
        summary_h = "## Özet"
        ideas_h = "## Fikirler"
        empty_msg = "_Henüz kayıtlı fikir yok._"
        table_head = "| Fikir | Durum | Kuyruk | Güncelleme | Özet |"
    else:
        header_comment = "<!-- AUTO-GENERATED - DO NOT EDIT BY HAND -->"
        title_line = "# Idea Index"
        subtitle = "> Auto-generated from each idea folder's `spark.md` status field."
        summary_h = "## Summary"
        ideas_h = "## Ideas"
        empty_msg = "_No ideas recorded yet._"
        table_head = "| Idea | Status | Queue | Updated | Summary |"

    lines: list[str] = [
        header_comment,
        "",
        title_line,
        "",
        subtitle,
        "",
        summary_h,
        "",
        " · ".join(f"**{s}:** {counts[s]}" for s in VALID_STATUSES),
        "",
        ideas_h,
        "",
    ]

    if not records:
        lines.append(empty_msg)
    else:
        lines.extend([table_head, "| :--- | :--- | :---: | :---: | :--- |"])
        for rec in records:
            link = f"[{escape_cell(rec['title'])}]({rec['slug']}/spark.md)"
            lines.append(
                f"| {link} | `{rec['status']}` | {rec['queue']} | "
                f"{escape_cell(rec['updated'])} | {escape_cell(rec['summary'])} |"
            )

    lines.append("")
    index_path = library_root / "INDEX.md"
    index_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Updated {index_path} ({len(records)} ideas).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
