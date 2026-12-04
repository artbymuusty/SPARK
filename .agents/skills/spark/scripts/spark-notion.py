#!/usr/bin/env python3
"""Generic Notion inbox & showcase sync for SPARK.

Reads configuration from spark.config and NOTION_API_KEY from .env (with spark.config fallback).
Never prints API keys, never touches unrelated Notion pages, never modifies existing user card
fields (title, description, files, links, Status, CheckBox, or views), and never bulk-pulls cards.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

NOTION_VERSION = "2022-06-28"
MAX_ASSET_BYTES = 5 * 1024 * 1024  # 5 MB
VALID_STATUSES = [
    "Spark",
    "Grilling",
    "Researching",
    "Ready",
    "Graduated",
    "Parked",
    "Killed",
]


def load_kv_file(path: Path, expand: bool = True) -> dict[str, str]:
    data: dict[str, str] = {}
    if not path.is_file():
        return data
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if v.startswith(('"', "'")) and len(v) >= 2 and v[-1] == v[0]:
            v = v[1:-1]
        else:
            v = re.sub(r"\s+#.*$", "", v).strip()
        if expand:
            v = os.path.expandvars(os.path.expanduser(v))
        data[k] = v
    return data


def load_runtime(spark_root: Path) -> tuple[dict[str, str], str]:
    cfg = load_kv_file(spark_root / "spark.config", expand=True)
    env_cfg = load_kv_file(spark_root / ".env", expand=False)
    token = env_cfg.get("NOTION_API_KEY") or os.environ.get("NOTION_API_KEY") or cfg.get("NOTION_API_KEY") or ""
    return cfg, token


def get_prop_names(cfg: dict[str, str]) -> dict[str, str]:
    is_tr = (cfg.get("LANGUAGE") or "en").lower().startswith("tr")
    return {
        "status": cfg.get("NOTION_PROP_STATUS") or ("Spark Durumu" if is_tr else "Spark Status"),
        "link": cfg.get("NOTION_PROP_LINK") or ("Raf Linki" if is_tr else "Shelf Link"),
        "deck": cfg.get("NOTION_PROP_DECK") or "Pitch Deck",
        "updated": cfg.get("NOTION_PROP_UPDATED") or ("Spark Güncelleme" if is_tr else "Spark Updated"),
        "title": cfg.get("NOTION_TITLE_PROP") or "",
        "desc": cfg.get("NOTION_DESC_PROP") or "",
    }


def resolve_library_root(spark_root: Path, cfg: dict[str, str]) -> Path:
    lib = cfg.get("LIBRARY_DIR") or "library"
    p = Path(lib)
    return p if p.is_absolute() else (spark_root / p).resolve()


def notion_request(token: str, method: str, path: str, body: dict | None = None) -> dict:
    url = f"https://api.notion.com/v1{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Notion-Version", NOTION_VERSION)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        msg = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Notion API HTTP {exc.code} on {method} {path}: {msg}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Notion API unreachable: {exc.reason}") from exc


def plain_text(rich_list: list[dict]) -> str:
    return "".join(item.get("plain_text", "") for item in rich_list or []).strip()


def extract_page_title(page: dict, configured_title_prop: str = "") -> str:
    props = page.get("properties", {})
    if configured_title_prop and configured_title_prop in props:
        p = props[configured_title_prop]
        if p.get("type") == "title":
            return plain_text(p.get("title", []))
    for p in props.values():
        if p.get("type") == "title":
            return plain_text(p.get("title", []))
    return "Untitled"


def fetch_block_children(token: str, block_id: str) -> list[dict]:
    blocks: list[dict] = []
    cursor = None
    while True:
        qs = f"?page_size=100&start_cursor={cursor}" if cursor else "?page_size=100"
        res = notion_request(token, "GET", f"/blocks/{block_id}/children{qs}")
        blocks.extend(res.get("results", []))
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")
    return blocks


def render_blocks_markdown(token: str, block_id: str, depth: int = 0) -> list[str]:
    """Read-only verbatim Markdown rendering of Notion page body blocks."""
    if depth > 3:
        return []
    lines: list[str] = []
    indent = "  " * depth
    try:
        blocks = fetch_block_children(token, block_id)
    except RuntimeError:
        return lines

    for blk in blocks:
        btype = blk.get("type", "")
        bobj = blk.get(btype, {}) if isinstance(blk.get(btype), dict) else {}
        text = plain_text(bobj.get("rich_text", [])) if "rich_text" in bobj else ""

        if btype == "heading_1" and text:
            lines.append(f"{indent}### {text}")
        elif btype == "heading_2" and text:
            lines.append(f"{indent}#### {text}")
        elif btype == "heading_3" and text:
            lines.append(f"{indent}##### {text}")
        elif btype == "paragraph" and text:
            lines.append(f"{indent}{text}")
        elif btype == "bulleted_list_item" and text:
            lines.append(f"{indent}- {text}")
        elif btype == "numbered_list_item" and text:
            lines.append(f"{indent}1. {text}")
        elif btype == "to_do" and text:
            mark = "x" if bobj.get("checked") else " "
            lines.append(f"{indent}- [{mark}] {text}")
        elif btype == "toggle" and text:
            lines.append(f"{indent}- {text}")
        elif btype == "quote" and text:
            lines.append(f"{indent}> {text}")
        elif btype == "callout" and text:
            lines.append(f"{indent}> {text}")
        elif btype == "code" and text:
            lang = bobj.get("language") or ""
            lines.append(f"{indent}```{lang}\n{text}\n{indent}```")
        elif btype in ("bookmark", "embed", "link_preview"):
            u = bobj.get("url") or ""
            if u:
                cap = plain_text(bobj.get("caption", []))
                lines.append(f"{indent}- [{cap or u}]({u})")
        elif btype == "divider":
            lines.append(f"{indent}---")

        if blk.get("has_children") and btype not in ("child_page", "child_database"):
            lines.extend(render_blocks_markdown(token, blk["id"], depth + 1))

    return lines


def extract_page_summary_text(page: dict, pnames: dict[str, str]) -> str:
    """Fast property-only description lookup used for inbox listing and one-line summary."""
    props = page.get("properties", {})
    candidates = [pnames["desc"]] if pnames["desc"] else []
    candidates.extend(["Description", "Açıklama", "Summary", "Text"])
    for cname in candidates:
        if cname and cname in props and props[cname].get("type") == "rich_text":
            txt = plain_text(props[cname].get("rich_text", []))
            if txt:
                return txt
    return ""


def build_raw_notes_markdown(
    token: str,
    page: dict,
    pnames: dict[str, str],
    is_tr: bool,
    downloaded: list[str] | None = None,
    ext_links: list[str] | None = None,
) -> tuple[str, str]:
    """Collect verbatim Description, other rich_text fields (e.g. Text), URL fields, and page body notes.

    Returns (one_line_summary, raw_notes_markdown_body). Strictly read-only on Notion.
    """
    props = page.get("properties", {})
    spark_url_props = {pnames["link"], pnames["deck"]}
    sections: list[str] = []
    primary_summary = ""

    # 1. Primary description property first (if configured or named Description)
    desc_prop = pnames["desc"]
    if not desc_prop:
        for fallback in ("Description", "Açıklama", "Summary"):
            if fallback in props and props[fallback].get("type") == "rich_text":
                desc_prop = fallback
                break

    seen_rich: set[str] = set()
    if desc_prop and desc_prop in props and props[desc_prop].get("type") == "rich_text":
        val = plain_text(props[desc_prop].get("rich_text", []))
        seen_rich.add(desc_prop)
        if val:
            primary_summary = val
            sections.append(f"### {desc_prop}\n\n{val}")

    # 2. All other non-empty rich_text properties (e.g., Text, Notes) verbatim
    for pname, pval in props.items():
        if pname in seen_rich or pval.get("type") != "rich_text":
            continue
        val = plain_text(pval.get("rich_text", []))
        if val:
            if not primary_summary:
                primary_summary = val
            sections.append(f"### {pname}\n\n{val}")

    # 3. All non-empty user URL properties (excluding SPARK's own Raf Linki / Pitch Deck URLs)
    url_lines: list[str] = []
    for pname, pval in props.items():
        if pname in spark_url_props or pval.get("type") != "url":
            continue
        u = (pval.get("url") or "").strip()
        if u:
            url_lines.append(f"- **{pname}:** {u}")
    if url_lines:
        links_title = "### Bağlantılar" if is_tr else "### Links"
        sections.append(links_title + "\n\n" + "\n".join(url_lines))

    # 4. Page body blocks verbatim
    body_lines = render_blocks_markdown(token, page["id"])
    if body_lines:
        body_title = "### Sayfa Gövdesi" if is_tr else "### Page Body"
        if not primary_summary:
            primary_summary = body_lines[0].lstrip("#>- 1234567890.[]x")
        sections.append(body_title + "\n\n" + "\n\n".join(body_lines))

    # 5. Attachments / links
    if downloaded or ext_links:
        att_title = "### Ekler" if is_tr else "### Attachments"
        att_lines = [f"- [{Path(rel).name}]({rel})" for rel in (downloaded or [])]
        att_lines.extend(f"- {lnk}" for lnk in (ext_links or []))
        sections.append(att_title + "\n\n" + "\n".join(att_lines))

    if not sections:
        empty = "_Notion kartında ek not bulunmuyor._" if is_tr else "_No raw notes recorded on the Notion card._"
        return primary_summary, empty

    return primary_summary, "\n\n".join(sections)


def first_sentence(text: str, max_len: int = 120) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return "—"
    m = re.match(r"^(.+?[.!?])(?:\s|$)", cleaned)
    sent = m.group(1) if m else cleaned
    if len(sent) > max_len:
        return sent[: max_len - 1].rstrip() + "…"
    return sent


def slugify(text: str) -> str:
    tr_map = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    norm = unicodedata.normalize("NFKD", text.translate(tr_map))
    ascii_str = norm.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_str).strip("-")
    return slug or "idea"


def query_all_pages(token: str, db_id: str, filter_obj: dict | None = None) -> list[dict]:
    pages: list[dict] = []
    cursor = None
    while True:
        payload: dict = {"page_size": 100}
        if filter_obj:
            payload["filter"] = filter_obj
        if cursor:
            payload["start_cursor"] = cursor
        res = notion_request(token, "POST", f"/databases/{db_id}/query", payload)
        pages.extend(res.get("results", []))
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")
    return pages


def parse_frontmatter(text: str) -> dict[str, str]:
    data: dict[str, str] = {}
    match = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.DOTALL)
    if match:
        for raw_line in match.group(1).splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or ":" not in line:
                continue
            k, v = line.split(":", 1)
            v = v.strip()
            if v.startswith(('"', "'")) and len(v) >= 2:
                q = v[0]
                end = v.find(q, 1)
                if end != -1:
                    v = v[1:end]
            else:
                v = re.sub(r"\s+#.*$", "", v).strip()
            data[k.strip().lower()] = v
    return data


def get_github_base_url(library_root: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(library_root), "remote", "get-url", "origin"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except subprocess.CalledProcessError:
        return ""
    m = re.match(r"^(?:https?://github\.com/|git@github\.com:)([^/]+/[^/]+?)(?:\.git)?/?$", out)
    if not m:
        return ""
    return f"https://github.com/{m.group(1)}"


def sanitize_filename(name: str, fallback: str) -> str:
    base = Path(urllib.parse.unquote(name)).name
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-")
    return safe or fallback


def download_card_assets(token: str, page: dict, assets_dir: Path) -> tuple[list[str], list[str]]:
    """Download images & PDFs <= 5 MB into assets_dir; return (downloaded_relpaths, external_links)."""
    files_to_check: list[tuple[str, str]] = []

    for pval in page.get("properties", {}).values():
        if pval.get("type") == "files":
            for item in pval.get("files", []):
                fname = item.get("name") or "attachment"
                ftype = item.get("type")
                url = item.get(ftype, {}).get("url") if ftype in ("file", "external") else ""
                if url:
                    files_to_check.append((fname, url))

    try:
        blocks = fetch_block_children(token, page["id"])
        for idx, blk in enumerate(blocks, 1):
            btype = blk.get("type", "")
            if btype in ("image", "pdf", "file"):
                bobj = blk.get(btype, {})
                ftype = bobj.get("type")
                url = bobj.get(ftype, {}).get("url") if ftype in ("file", "external") else ""
                if url:
                    parsed = urllib.parse.urlparse(url)
                    fname = bobj.get("name") or Path(parsed.path).name or f"{btype}-{idx}"
                    files_to_check.append((fname, url))
    except RuntimeError:
        pass

    downloaded: list[str] = []
    links_only: list[str] = []
    seen_urls: set[str] = set()

    for idx, (raw_name, url) in enumerate(files_to_check, 1):
        if url in seen_urls:
            continue
        seen_urls.add(url)
        ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
        name_ext = Path(raw_name).suffix.lower()
        use_ext = name_ext or ext
        if use_ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf"):
            links_only.append(f"[{raw_name}]({url})")
            continue
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=20) as resp:
                clen = resp.headers.get("Content-Length")
                if clen and clen.isdigit() and int(clen) > MAX_ASSET_BYTES:
                    links_only.append(f"[{raw_name} (>5 MB)]({url})")
                    continue
                buf = resp.read(MAX_ASSET_BYTES + 1)
                if len(buf) > MAX_ASSET_BYTES:
                    links_only.append(f"[{raw_name} (>5 MB)]({url})")
                    continue
                assets_dir.mkdir(parents=True, exist_ok=True)
                safe_name = sanitize_filename(raw_name, f"asset-{idx}{use_ext}")
                if not Path(safe_name).suffix and use_ext:
                    safe_name += use_ext
                dest = assets_dir / safe_name
                dest.write_bytes(buf)
                downloaded.append(f"assets/{safe_name}")
        except Exception:
            links_only.append(f"[{raw_name}]({url})")

    return downloaded, links_only


def cmd_inspect(spark_root: Path, cfg: dict[str, str], token: str) -> int:
    db_id = cfg.get("NOTION_DATABASE_ID") or ""
    if not token:
        print("ERROR: NOTION_API_KEY not configured in .env or spark.config.", file=sys.stderr)
        return 1
    if not db_id:
        print("ERROR: NOTION_DATABASE_ID is empty in spark.config.", file=sys.stderr)
        return 1
    db = notion_request(token, "GET", f"/databases/{db_id}")
    title = plain_text(db.get("title", []))
    pages = query_all_pages(token, db_id)
    print(f"Database: {title} ({db_id})")
    print(f"Cards: {len(pages)}")
    print("Properties:")
    for pname, pmeta in db.get("properties", {}).items():
        ptype = pmeta.get("type")
        print(f"  - {pname} ({ptype})")
    return 0


def cmd_init_schema(spark_root: Path, cfg: dict[str, str], token: str, confirm: bool) -> int:
    if not confirm:
        print("ERROR: Refusing to modify Notion database schema without --confirm.", file=sys.stderr)
        return 1
    db_id = cfg.get("NOTION_DATABASE_ID") or ""
    if not token or not db_id:
        print("ERROR: Configure NOTION_API_KEY (.env) and NOTION_DATABASE_ID (spark.config) first.", file=sys.stderr)
        return 1
    pnames = get_prop_names(cfg)
    db = notion_request(token, "GET", f"/databases/{db_id}")
    existing = db.get("properties", {})

    desired = {
        pnames["status"]: {
            "select": {"options": [{"name": s} for s in VALID_STATUSES]}
        },
        pnames["link"]: {"url": {}},
        pnames["deck"]: {"url": {}},
        pnames["updated"]: {"date": {}},
    }
    to_add = {k: v for k, v in desired.items() if k not in existing}
    if not to_add:
        print("All 4 SPARK properties already exist; no Notion changes needed.")
        return 0

    notion_request(token, "PATCH", f"/databases/{db_id}", {"properties": to_add})
    print("Added SPARK properties to Notion database:", ", ".join(to_add.keys()))
    return 0


def get_unshelved_cards(token: str, db_id: str, pnames: dict[str, str]) -> list[dict]:
    db = notion_request(token, "GET", f"/databases/{db_id}")
    existing_props = db.get("properties", {})
    link_prop = pnames["link"]
    if link_prop in existing_props:
        flt = {"property": link_prop, "url": {"is_empty": True}}
        return query_all_pages(token, db_id, flt)
    return query_all_pages(token, db_id)


def cmd_inbox(spark_root: Path, cfg: dict[str, str], token: str) -> int:
    if (cfg.get("NOTION_ENABLED") or "false").lower() != "true":
        print("Notion inbox is disabled (set NOTION_ENABLED=\"true\" in spark.config to enable).")
        return 0
    db_id = cfg.get("NOTION_DATABASE_ID") or ""
    if not token or not db_id:
        print("Notion inbox skipped: NOTION_API_KEY or NOTION_DATABASE_ID is not set.")
        return 0
    pnames = get_prop_names(cfg)
    try:
        cards = get_unshelved_cards(token, db_id, pnames)
    except RuntimeError as exc:
        print(f"Notion inbox unavailable: {exc}", file=sys.stderr)
        return 0

    if not cards:
        print("Notion inbox: 0 unshelved cards.")
        return 0

    print(f"Notion inbox ({len(cards)} unshelved cards):")
    for idx, page in enumerate(cards, 1):
        title = extract_page_title(page, pnames["title"])
        desc = extract_page_summary_text(page, pnames)
        snippet = first_sentence(desc)
        short_id = page["id"].replace("-", "")[:8]
        print(f"  {idx}. {title} — {snippet} [{short_id}]")
    return 0


def cmd_pull(spark_root: Path, cfg: dict[str, str], token: str, selector: str, custom_slug: str | None) -> int:
    db_id = cfg.get("NOTION_DATABASE_ID") or ""
    if not token or not db_id:
        print("ERROR: NOTION_API_KEY or NOTION_DATABASE_ID is missing.", file=sys.stderr)
        return 1
    pnames = get_prop_names(cfg)
    cards = get_unshelved_cards(token, db_id, pnames)
    if not cards:
        print("No unshelved cards available in Notion inbox.")
        return 1

    chosen = None
    if selector.isdigit():
        idx = int(selector)
        if 1 <= idx <= len(cards):
            chosen = cards[idx - 1]
    if chosen is None:
        sel_clean = selector.replace("-", "").lower()
        for page in cards:
            pid_clean = page["id"].replace("-", "").lower()
            title = extract_page_title(page, pnames["title"])
            if pid_clean.startswith(sel_clean) or title.lower() == selector.lower():
                chosen = page
                break

    if chosen is None:
        print(f"ERROR: Could not match a single unshelved card for selector: {selector!r}", file=sys.stderr)
        return 1

    title = extract_page_title(chosen, pnames["title"])
    slug = slugify(custom_slug or title)

    library_root = resolve_library_root(spark_root, cfg)
    idea_dir = library_root / "shelf" / slug
    if idea_dir.exists():
        print(f"ERROR: Target idea folder already exists: {idea_dir} (pass --slug to pick another name)", file=sys.stderr)
        return 1

    idea_dir.mkdir(parents=True, exist_ok=False)
    downloaded, ext_links = download_card_assets(token, chosen, idea_dir / "assets")

    is_tr = (cfg.get("LANGUAGE") or "en").lower().startswith("tr")
    primary_summary, raw_notes_md = build_raw_notes_markdown(
        token, chosen, pnames, is_tr, downloaded=downloaded, ext_links=ext_links
    )
    today = dt.date.today().isoformat()
    one_line_summary = first_sentence(primary_summary, max_len=200).replace('"', "'") if primary_summary else title.replace('"', "'")

    if is_tr:
        spark_content = f"""---
fikir: "{title.replace('"', "'")}"
durum: Spark
olusturma: {today}
guncelleme: {today}
ozet: "{one_line_summary}"
proje: ""
notion_page_id: "{chosen['id']}"
---

# {title}

> Durum akışı: `Spark` → `Grilling` → `Researching` → `Ready` → `Graduated` / `Parked` / `Killed`

## Ham Notlar (Notion)

{raw_notes_md}

## 1. Vizyon

<!-- Sorgu cevapları gelmeden doldurulmaz -->

## 2. İş Modeli (Lean Canvas — Hipotezler)

<!-- Sorgu tamamlandıktan sonra Adım 2'de doldurulur -->

## 3. En Riskli Varsayımlar (RAT) ve Pre-Mortem

## 4. Araştırma Kuyruğu

## 5. Öldürme Kriteri

## 6. Durum Geçmişi

| Tarih | Geçiş | Not |
| :--- | :--- | :--- |
| {today} | `Spark` | Notion gelen kutusundan alındı |

---

_The Lean Canvas section above is adapted from Lean Canvas by [Ash Maurya](https://leanstack.com/lean-canvas) (adapted from the Business Model Canvas by Alexander Osterwalder), licensed under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)._
"""
    else:
        spark_content = f"""---
idea: "{title.replace('"', "'")}"
status: Spark
created: {today}
updated: {today}
summary: "{one_line_summary}"
project: ""
notion_page_id: "{chosen['id']}"
---

# {title}

> Status flow: `Spark` → `Grilling` → `Researching` → `Ready` → `Graduated` / `Parked` / `Killed`

## Raw Notes (Notion)

{raw_notes_md}

## 1. Vision

<!-- Do not fill before Step 1 grilling answers -->

## 2. Business Model (Lean Canvas — Hypotheses)

<!-- Fill in Step 2 after grilling -->

## 3. Riskiest Assumptions (RAT) & Pre-Mortem

## 4. Research Queue

## 5. Kill Criteria

## 6. Status History

| Date | Transition | Note |
| :--- | :--- | :--- |
| {today} | `Spark` | Pulled from Notion inbox |

---

_The Lean Canvas section above is adapted from Lean Canvas by [Ash Maurya](https://leanstack.com/lean-canvas) (adapted from the Business Model Canvas by Alexander Osterwalder), licensed under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)._
"""

    (idea_dir / "spark.md").write_text(spark_content, encoding="utf-8")
    dec_tpl = spark_root / "_templates" / "decisions.md"
    if dec_tpl.is_file():
        dec_text = dec_tpl.read_text(encoding="utf-8").replace("<Idea Name>", title).replace("<Fikir Adı>", title)
        (idea_dir / "decisions.md").write_text(dec_text, encoding="utf-8")

    subprocess.run([sys.executable, str(spark_root / ".agents/skills/spark/scripts/sync-index.py")], check=False)
    print(f"Pulled card into {idea_dir}/spark.md (assets downloaded: {len(downloaded)}, links: {len(ext_links)}).")
    print("Vision and Business Model remain blank — begin Step 1 grilling questions next.")
    return 0


def cmd_refresh(spark_root: Path, cfg: dict[str, str], token: str, slug: str) -> int:
    if not token:
        print("ERROR: NOTION_API_KEY is missing.", file=sys.stderr)
        return 1
    library_root = resolve_library_root(spark_root, cfg)
    idea_dir = library_root / "shelf" / slug
    spark_file = idea_dir / "spark.md"
    if not spark_file.is_file():
        print(f"ERROR: Idea not found: {spark_file}", file=sys.stderr)
        return 1
    text = spark_file.read_text(encoding="utf-8")
    fm = parse_frontmatter(text)
    page_id = fm.get("notion_page_id")
    if not page_id:
        print(f"ERROR: {spark_file} has no notion_page_id in frontmatter.", file=sys.stderr)
        return 1

    pnames = get_prop_names(cfg)
    is_tr = (cfg.get("LANGUAGE") or "en").lower().startswith("tr")
    page = notion_request(token, "GET", f"/pages/{page_id}")
    downloaded, ext_links = download_card_assets(token, page, idea_dir / "assets")
    _, raw_notes_md = build_raw_notes_markdown(
        token, page, pnames, is_tr, downloaded=downloaded, ext_links=ext_links
    )
    heading = "## Ham Notlar (Notion)" if is_tr else "## Raw Notes (Notion)"
    replacement = f"{heading}\n\n{raw_notes_md}\n"

    pattern = re.compile(
        r"^##\s+(?:Ham Notlar \(Notion\)|Raw Notes \(Notion\)|Ham Kıvılcım \(Notion\)|Raw Spark \(Notion\)).*?(?=^##\s+1\.\s+|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    if pattern.search(text):
        text = pattern.sub(replacement + "\n", text, count=1)
    else:
        text = text.rstrip() + "\n\n" + replacement

    spark_file.write_text(text, encoding="utf-8")
    print(f"Refreshed Notion raw notes into {spark_file} (existing Vision/Lean Canvas kept intact).")
    return 0


def cmd_sync_changed(spark_root: Path, cfg: dict[str, str], token: str, commit_ref: str) -> int:
    if (cfg.get("NOTION_ENABLED") or "false").lower() != "true":
        return 0
    db_id = cfg.get("NOTION_DATABASE_ID") or ""
    if not token or not db_id:
        return 0

    library_root = resolve_library_root(spark_root, cfg)
    pending_file = library_root / ".git" / "notion-pending-sync"
    slugs: set[str] = set()

    if pending_file.is_file():
        for line in pending_file.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s:
                slugs.add(s)

    try:
        diff_out = subprocess.check_output(
            ["git", "-C", str(library_root), "diff-tree", "--no-commit-id", "--name-only", "-r", commit_ref],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        for path_str in diff_out.splitlines():
            m = re.match(r"^shelf/([^/]+)/", path_str.strip())
            if m:
                slugs.add(m.group(1))
    except subprocess.CalledProcessError:
        pass

    if not slugs:
        return 0

    pnames = get_prop_names(cfg)
    gh_base = get_github_base_url(library_root)
    still_pending: list[str] = []

    for slug in sorted(slugs):
        spark_file = library_root / "shelf" / slug / "spark.md"
        if not spark_file.is_file():
            continue
        text = spark_file.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
        page_id = fm.get("notion_page_id")
        if not page_id:
            continue

        status = fm.get("status") or fm.get("durum") or "Spark"
        if status not in VALID_STATUSES:
            status = "Spark"
        updated = fm.get("updated") or fm.get("guncelleme") or dt.date.today().isoformat()
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", updated):
            updated = dt.date.today().isoformat()

        shelf_url = f"{gh_base}/blob/main/shelf/{slug}/spark.md" if gh_base else None
        has_pdf = (library_root / "shelf" / slug / "pitch-deck.pdf").is_file()
        deck_url = f"{gh_base}/blob/main/shelf/{slug}/pitch-deck.pdf" if (gh_base and has_pdf) else None

        # Update ONLY the 4 SPARK properties — never touch title, description, files, links, Status, CheckBox
        props_payload: dict = {
            pnames["status"]: {"select": {"name": status}},
            pnames["link"]: {"url": shelf_url},
            pnames["deck"]: {"url": deck_url},
            pnames["updated"]: {"date": {"start": updated}},
        }
        try:
            notion_request(token, "PATCH", f"/pages/{page_id}", {"properties": props_payload})
            print(f"[{dt.datetime.now().isoformat(timespec='seconds')}] Synced {slug} -> Notion ({status})")
        except RuntimeError as exc:
            print(f"[{dt.datetime.now().isoformat(timespec='seconds')}] Deferred {slug}: {exc}")
            still_pending.append(slug)

    if still_pending:
        pending_file.write_text("\n".join(still_pending) + "\n", encoding="utf-8")
    elif pending_file.is_file():
        pending_file.unlink()
    return 0


def main() -> int:
    spark_root = Path(__file__).resolve().parents[4]
    parser = argparse.ArgumentParser(description="SPARK generic Notion inbox & showcase helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("inspect", help="Read-only inspection of configured Notion database")
    p_init = sub.add_parser("init-schema", help="Add the 4 SPARK properties to the Notion database")
    p_init.add_argument("--confirm", action="store_true", help="Explicit confirmation required to patch Notion schema")

    sub.add_parser("inbox", help="List unshelved Notion cards (read-only)")

    p_pull = sub.add_parser("pull", help="Pull ONE chosen Notion card into library/shelf/<slug>/")
    p_pull.add_argument("selector", help="1-based inbox number, exact title, or Notion page ID prefix")
    p_pull.add_argument("--slug", default=None, help="Optional custom folder slug")

    p_ref = sub.add_parser("refresh", help="Manually pull latest Notion raw notes for a shelved idea")
    p_ref.add_argument("slug", help="Idea folder slug under library/shelf/")

    p_sync = sub.add_parser("sync-changed", help="Sync 4 SPARK showcase properties for ideas changed in a commit")
    p_sync.add_argument("--commit", default="HEAD", help="Git commit ref in library/ (default: HEAD)")

    args = parser.parse_args()
    cfg, token = load_runtime(spark_root)

    if args.cmd == "inspect":
        return cmd_inspect(spark_root, cfg, token)
    if args.cmd == "init-schema":
        return cmd_init_schema(spark_root, cfg, token, args.confirm)
    if args.cmd == "inbox":
        return cmd_inbox(spark_root, cfg, token)
    if args.cmd == "pull":
        return cmd_pull(spark_root, cfg, token, args.selector, args.slug)
    if args.cmd == "refresh":
        return cmd_refresh(spark_root, cfg, token, args.slug)
    if args.cmd == "sync-changed":
        return cmd_sync_changed(spark_root, cfg, token, args.commit)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
