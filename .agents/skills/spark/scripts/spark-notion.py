#!/usr/bin/env python3
"""Generic Notion inbox & showcase sync for SPARK.

Reads non-secret settings from spark.config and NOTION_API_KEY from .env (with spark.config fallback).
Never prints API keys, never touches unrelated Notion pages, never modifies existing user card
fields (title, description, text, files & media, status, URL, date, checkbox, or page body),
and never bulk-pulls cards.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import mimetypes
import os
import re
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

NOTION_VERSION = "2022-06-28"
MAX_ASSET_BYTES = 5 * 1024 * 1024  # 5 MB download limit for pulled card assets
DEFAULT_NOTION_MAX_FILE_MB = 5     # Default Notion Free plan upload limit (override via NOTION_MAX_FILE_MB)
NOTION_SINGLE_PART_LIMIT = 20 * 1024 * 1024  # Notion API single_part upper bound (20 MB)
NOTION_RICH_TEXT_LIMIT = 1950      # Stay safely inside Notion's 2000-char rich_text block limit

VALID_STATUSES = [
    "Spark",
    "Grilling",
    "Researching",
    "Ready",
    "Graduated",
    "Parked",
    "Killed",
]


class NotionPermissionError(RuntimeError):
    """Raised on HTTP 403 / capability errors (e.g. missing Insert content for File Upload API)."""


class NotionFileTooLargeError(RuntimeError):
    """Raised when a file exceeds the configured Notion plan limit or API rejects with 413."""


class NotionNetworkError(RuntimeError):
    """Raised when Notion is unreachable or returns a transient 5xx error."""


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
        "summary": cfg.get("NOTION_PROP_SUMMARY") or ("Spark Özeti" if is_tr else "Spark Summary"),
        "files": cfg.get("NOTION_PROP_FILES") or ("Spark Dosyaları" if is_tr else "Spark Files"),
        "title": cfg.get("NOTION_TITLE_PROP") or "",
        "desc": cfg.get("NOTION_DESC_PROP") or "",
    }


def get_max_upload_bytes(cfg: dict[str, str]) -> int:
    raw = (cfg.get("NOTION_MAX_FILE_MB") or "").strip()
    try:
        mb = float(raw) if raw else float(DEFAULT_NOTION_MAX_FILE_MB)
        if mb <= 0:
            mb = float(DEFAULT_NOTION_MAX_FILE_MB)
    except ValueError:
        mb = float(DEFAULT_NOTION_MAX_FILE_MB)
    return min(int(mb * 1024 * 1024), NOTION_SINGLE_PART_LIMIT)


def resolve_library_root(spark_root: Path, cfg: dict[str, str]) -> Path:
    lib = cfg.get("LIBRARY_DIR") or "library"
    p = Path(lib)
    return p if p.is_absolute() else (spark_root / p).resolve()


def _classify_http_error(code: int, method: str, path: str, body: str) -> RuntimeError:
    lower = body.lower()
    if code == 403 or "restricted_resource" in lower or "insufficient permissions" in lower or "capability" in lower:
        return NotionPermissionError(f"Notion API HTTP {code} on {method} {path}: {body}")
    if code == 413 or "file_too_large" in lower or "exceeds" in lower and "size" in lower:
        return NotionFileTooLargeError(f"Notion API HTTP {code} on {method} {path}: {body}")
    if code >= 500 or code == 429:
        return NotionNetworkError(f"Notion API HTTP {code} on {method} {path}: {body}")
    return RuntimeError(f"Notion API HTTP {code} on {method} {path}: {body}")


def notion_request(token: str, method: str, path: str, body: dict | None = None) -> dict:
    url = f"https://api.notion.com/v1{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Notion-Version", NOTION_VERSION)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        msg = exc.read().decode("utf-8", errors="replace")
        raise _classify_http_error(exc.code, method, path, msg) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise NotionNetworkError(f"Notion API unreachable: {exc}") from exc


def build_multipart_file_body(field_name: str, filename: str, content_type: str, raw_bytes: bytes) -> tuple[bytes, str]:
    boundary = f"----SparkNotionBoundary{uuid.uuid4().hex}"
    safe_name = filename.replace('"', "")
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{safe_name}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8")
    tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
    return head + raw_bytes + tail, f"multipart/form-data; boundary={boundary}"


def upload_file_to_notion(token: str, file_path: Path, display_name: str, max_bytes: int) -> str:
    """Upload a single file via Notion File Upload API (single_part) and return its file_upload id."""
    size = file_path.stat().st_size
    if size > max_bytes:
        raise NotionFileTooLargeError(
            f"{display_name} ({size / (1024 * 1024):.2f} MB) exceeds limit ({max_bytes / (1024 * 1024):.1f} MB)"
        )

    mime, _ = mimetypes.guess_type(display_name)
    if not mime:
        ext = file_path.suffix.lower()
        mime = {
            ".pdf": "application/pdf",
            ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
            ".svg": "image/svg+xml",
        }.get(ext, "application/octet-stream")

    # Step 1: Create File Upload object
    created = notion_request(
        token,
        "POST",
        "/file_uploads",
        {"mode": "single_part", "filename": display_name, "content_type": mime},
    )
    upload_id = created.get("id")
    if not upload_id:
        raise RuntimeError(f"Notion file_uploads response missing id for {display_name}")

    # Step 2: Send binary content as multipart/form-data (never send application/json header here)
    raw_bytes = file_path.read_bytes()
    body, content_type_hdr = build_multipart_file_body("file", display_name, mime, raw_bytes)
    send_path = f"/file_uploads/{upload_id}/send"
    req = urllib.request.Request(f"https://api.notion.com/v1{send_path}", data=body, method="POST")
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Notion-Version", NOTION_VERSION)
    req.add_header("Content-Type", content_type_hdr)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            sent = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        msg = exc.read().decode("utf-8", errors="replace")
        raise _classify_http_error(exc.code, "POST", send_path, msg) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise NotionNetworkError(f"Notion file upload unreachable: {exc}") from exc

    if sent.get("status") not in ("uploaded", "pending"):
        raise RuntimeError(f"Unexpected upload status for {display_name}: {sent.get('status')!r}")
    return upload_id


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
        elif btype in ("quote", "callout") and text:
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
    """Collect verbatim Description, other rich_text fields (e.g. Text), URL fields, and page body notes."""
    props = page.get("properties", {})
    spark_managed_props = {pnames["link"], pnames["deck"], pnames["summary"], pnames["files"]}
    sections: list[str] = []
    primary_summary = ""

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

    for pname, pval in props.items():
        if pname in seen_rich or pname in spark_managed_props or pval.get("type") != "rich_text":
            continue
        val = plain_text(pval.get("rich_text", []))
        if val:
            if not primary_summary:
                primary_summary = val
            sections.append(f"### {pname}\n\n{val}")

    url_lines: list[str] = []
    for pname, pval in props.items():
        if pname in spark_managed_props or pval.get("type") != "url":
            continue
        u = (pval.get("url") or "").strip()
        if u:
            url_lines.append(f"- **{pname}:** {u}")
    if url_lines:
        links_title = "### Bağlantılar" if is_tr else "### Links"
        sections.append(links_title + "\n\n" + "\n".join(url_lines))

    body_lines = render_blocks_markdown(token, page["id"])
    if body_lines:
        body_title = "### Sayfa Gövdesi" if is_tr else "### Page Body"
        if not primary_summary:
            primary_summary = body_lines[0].lstrip("#>- 1234567890.[]x")
        sections.append(body_title + "\n\n" + "\n\n".join(body_lines))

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


def _clean_extracted_value(val: str) -> str:
    val = re.sub(r"\s+", " ", val).strip()
    if not val or val in ("-", "—"):
        return ""
    if val.startswith("<") and val.endswith(">"):
        return ""
    return val


def derive_spark_summary(text: str, fm: dict[str, str], is_tr: bool) -> str:
    """Derive a concise 2-3 sentence summary strictly from spark.md (Problem -> For -> Monetization).

    Never fabricates facts not present in spark.md.
    """
    # Extract Section 1 (Vision)
    sec1 = re.search(r"^##\s+1\.\s+(?:Vizyon|Vision).*?(?=^##\s+2\.|\Z)", text, re.MULTILINE | re.DOTALL)
    sec1_text = sec1.group(0) if sec1 else ""

    problem = ""
    audience = ""
    for pat in (r"^\s*-\s+\*\*Problem:\*\*\s*(.+)$",):
        m = re.search(pat, sec1_text, re.MULTILINE | re.IGNORECASE)
        if m:
            problem = _clean_extracted_value(m.group(1))
    for pat in (r"^\s*-\s+\*\*(?:Kimin İçin|Who It Is For|Hedef Kitle):\*\*\s*(.+)$",):
        m = re.search(pat, sec1_text, re.MULTILINE | re.IGNORECASE)
        if m:
            audience = _clean_extracted_value(m.group(1))

    # Extract Revenue Streams from Section 2 (Lean Canvas table)
    sec2 = re.search(r"^##\s+2\.\s+(?:İş Modeli|Business Model).*?(?=^##\s+3\.|\Z)", text, re.MULTILINE | re.DOTALL)
    sec2_text = sec2.group(0) if sec2 else ""
    revenue = ""
    m_rev = re.search(
        r"^\|\s*\*\*(?:Gelir Akışları|Revenue Streams)\*\*\s*\|\s*([^|]+?)\s*\|",
        sec2_text,
        re.MULTILINE | re.IGNORECASE,
    )
    if m_rev:
        revenue = _clean_extracted_value(m_rev.group(1))

    parts: list[str] = []
    if is_tr:
        if problem:
            parts.append(f"Problem: {problem.rstrip('.')}.")
        if audience:
            parts.append(f"Kimin için: {audience.rstrip('.')}.")
        if revenue:
            parts.append(f"Gelir modeli: {revenue.rstrip('.')}.")
    else:
        if problem:
            parts.append(f"Problem: {problem.rstrip('.')}.")
        if audience:
            parts.append(f"For: {audience.rstrip('.')}.")
        if revenue:
            parts.append(f"Revenue: {revenue.rstrip('.')}.")

    if parts:
        return " ".join(parts)

    fallback = _clean_extracted_value(fm.get("ozet") or fm.get("summary") or "")
    return fallback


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


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def download_card_assets(token: str, page: dict, assets_dir: Path) -> tuple[list[str], list[str], list[str]]:
    """Download images & PDFs <= 5 MB into assets_dir.

    Returns (downloaded_relpaths, external_links, downloaded_basenames).
    """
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
    basenames: list[str] = []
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
                basenames.append(safe_name)
        except Exception:
            links_only.append(f"[{raw_name}]({url})")

    return downloaded, links_only, basenames


def collect_showcase_files(
    idea_dir: Path,
    slug: str,
    fm: dict[str, str],
    page: dict,
    pnames: dict[str, str],
    gh_base: str,
) -> list[tuple[str, Path, str | None]]:
    """Determine files to sync into Notion 'Spark Dosyaları'.

    Returns list of (display_name, local_path, github_fallback_url).
    - Approved pitch-deck.pdf (in shelf/<slug>/)
    - Approved pitch-deck.pptx (in shelf/<slug>/_exports/ when .deck-approved marker exists)
    - Selected images (frontmatter spark_files / notion_assets) OR images under assets/ referenced in pitch-deck.md,
      strictly excluding any image that originally came from Notion (no duplicates).
    """
    candidates: list[tuple[str, Path, str | None]] = []
    seen_names: set[str] = set()

    # Collect Notion-origin filenames so they are NEVER re-uploaded back to Notion
    notion_origin: set[str] = set()
    raw_origin = fm.get("notion_origin_assets") or ""
    for item in re.split(r"[,;]", raw_origin):
        cleaned = Path(item.strip()).name.lower()
        if cleaned:
            notion_origin.add(cleaned)

    spark_files_prop = pnames["files"]
    for pname, pval in page.get("properties", {}).items():
        if pname == spark_files_prop or pval.get("type") != "files":
            continue
        for item in pval.get("files", []):
            n = Path(item.get("name") or "").name.lower()
            if n:
                notion_origin.add(n)

    # 1. Approved pitch-deck.pdf
    pdf_path = idea_dir / "pitch-deck.pdf"
    if pdf_path.is_file():
        pdf_gh = f"{gh_base}/blob/main/shelf/{slug}/pitch-deck.pdf" if gh_base else None
        candidates.append(("pitch-deck.pdf", pdf_path, pdf_gh))
        seen_names.add("pitch-deck.pdf")

    # 2. Approved pitch-deck.pptx (Notion-only, stays in gitignored _exports/)
    pptx_path = idea_dir / "_exports" / "pitch-deck.pptx"
    approved_marker = idea_dir / "_exports" / ".deck-approved"
    if pptx_path.is_file() and (approved_marker.is_file() or pdf_path.is_file()):
        candidates.append(("pitch-deck.pptx", pptx_path, None))
        seen_names.add("pitch-deck.pptx")

    # 3. Explicitly selected assets from frontmatter + images referenced in pitch-deck.md
    image_exts = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
    selected_relpaths: list[str] = []

    for key in ("notion_assets", "spark_assets", "spark_files"):
        raw = fm.get(key) or ""
        for part in re.split(r"[,;]", raw):
            part = part.strip()
            if part:
                selected_relpaths.append(part)

    deck_md = idea_dir / "pitch-deck.md"
    if deck_md.is_file():
        deck_text = deck_md.read_text(encoding="utf-8")
        for m in re.finditer(r"(?:!\[[^\]]*\]\(([^)]+)\)|src=[\"']([^\"']+)[\"'])", deck_text):
            ref = (m.group(1) or m.group(2) or "").strip()
            if ref.startswith("./"):
                ref = ref[2:]
            if ref.startswith("assets/"):
                selected_relpaths.append(ref)

    assets_root = (idea_dir / "assets").resolve()
    for rel in selected_relpaths:
        rel_clean = rel.lstrip("./")
        if not rel_clean.startswith("assets/"):
            rel_clean = f"assets/{rel_clean}"
        full = (idea_dir / rel_clean).resolve()
        try:
            full.relative_to(assets_root)
        except ValueError:
            continue
        if not full.is_file() or full.suffix.lower() not in image_exts:
            continue
        if full.name.lower() in notion_origin:
            continue
        if full.name in seen_names:
            continue
        gh_url = f"{gh_base}/blob/main/shelf/{slug}/{rel_clean}" if gh_base else None
        candidates.append((full.name, full, gh_url))
        seen_names.add(full.name)

    return candidates


def load_sync_state(library_root: Path) -> dict:
    state_file = library_root / ".git" / "notion-file-sync-state.json"
    if not state_file.is_file():
        return {}
    try:
        return json.loads(state_file.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_sync_state(library_root: Path, state: dict) -> None:
    state_file = library_root / ".git" / "notion-file-sync-state.json"
    state_file.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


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
        pnames["summary"]: {"rich_text": {}},
        pnames["files"]: {"files": {}},
    }
    to_add = {k: v for k, v in desired.items() if k not in existing}
    if not to_add:
        print("All 6 SPARK properties already exist; no Notion changes needed.")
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
        print('Notion inbox is disabled (set NOTION_ENABLED="true" in spark.config to enable).')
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
    downloaded, ext_links, origin_basenames = download_card_assets(token, chosen, idea_dir / "assets")
    origin_csv = ", ".join(origin_basenames)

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
notion_origin_assets: "{origin_csv}"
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
notion_origin_assets: "{origin_csv}"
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
    downloaded, ext_links, _ = download_card_assets(token, page, idea_dir / "assets")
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


def sync_single_idea(
    library_root: Path,
    cfg: dict[str, str],
    token: str,
    slug: str,
    pnames: dict[str, str],
    gh_base: str,
    existing_db_props: set[str],
    sync_state: dict,
    force_files: bool = False,
) -> tuple[bool, list[str]]:
    """Sync ONLY SPARK's 6 properties for one shelved idea to its linked Notion card.

    Raises NotionPermissionError on 403/capability error (never silently swallowed),
    and NotionNetworkError when Notion is offline/unreachable.
    Returns (synced, warnings).
    """
    idea_dir = library_root / "shelf" / slug
    spark_file = idea_dir / "spark.md"
    if not spark_file.is_file():
        return False, [f"shelf/{slug}/spark.md not found"]

    text = spark_file.read_text(encoding="utf-8")
    fm = parse_frontmatter(text)
    page_id = fm.get("notion_page_id")
    if not page_id:
        return False, []

    is_tr = (cfg.get("LANGUAGE") or "en").lower().startswith("tr")
    status = fm.get("status") or fm.get("durum") or "Spark"
    if status not in VALID_STATUSES:
        status = "Spark"
    updated = fm.get("updated") or fm.get("guncelleme") or dt.date.today().isoformat()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", updated):
        updated = dt.date.today().isoformat()

    shelf_url = f"{gh_base}/blob/main/shelf/{slug}/spark.md" if gh_base else None
    has_pdf = (idea_dir / "pitch-deck.pdf").is_file()
    deck_url = f"{gh_base}/blob/main/shelf/{slug}/pitch-deck.pdf" if (gh_base and has_pdf) else None

    summary_text = derive_spark_summary(text, fm, is_tr)
    warnings: list[str] = []
    oversized_notes: list[str] = []

    props_payload: dict = {}
    if pnames["status"] in existing_db_props:
        props_payload[pnames["status"]] = {"select": {"name": status}}
    if pnames["link"] in existing_db_props:
        props_payload[pnames["link"]] = {"url": shelf_url}
    if pnames["deck"] in existing_db_props:
        props_payload[pnames["deck"]] = {"url": deck_url}
    if pnames["updated"] in existing_db_props:
        props_payload[pnames["updated"]] = {"date": {"start": updated}}

    # Handle Spark Dosyaları (File Upload API) only when the property exists in Notion
    if pnames["files"] in existing_db_props:
        page = notion_request(token, "GET", f"/pages/{page_id}")
        candidates = collect_showcase_files(idea_dir, slug, fm, page, pnames, gh_base)
        current_sig = {name: file_sha256(path) for name, path, _ in candidates}
        prev_sig = sync_state.get(slug, {}).get("files_sha256", {})

        if force_files or current_sig != prev_sig:
            max_bytes = get_max_upload_bytes(cfg)
            uploaded_entries: list[dict] = []
            for display_name, local_path, fallback_gh in candidates:
                try:
                    upload_id = upload_file_to_notion(token, local_path, display_name, max_bytes)
                    uploaded_entries.append(
                        {
                            "name": display_name,
                            "type": "file_upload",
                            "file_upload": {"id": upload_id},
                        }
                    )
                except NotionFileTooLargeError as exc:
                    warnings.append(str(exc))
                    if fallback_gh:
                        oversized_notes.append(f"{display_name}: {fallback_gh}")
                    else:
                        oversized_notes.append(
                            f"{display_name}: plan boyut sınırını aştı (yerel)"
                            if is_tr
                            else f"{display_name}: exceeds Notion plan upload limit (local only)"
                        )
            props_payload[pnames["files"]] = {"files": uploaded_entries}
            sync_state.setdefault(slug, {})["files_sha256"] = current_sig

    if oversized_notes:
        suffix_label = "Büyük dosyalar (link): " if is_tr else "Oversized files (links): "
        note_str = suffix_label + " | ".join(oversized_notes)
        summary_text = f"{summary_text}\n\n{note_str}" if summary_text else note_str

    if pnames["summary"] in existing_db_props:
        trimmed = summary_text[:NOTION_RICH_TEXT_LIMIT]
        props_payload[pnames["summary"]] = {
            "rich_text": [{"type": "text", "text": {"content": trimmed}}] if trimmed else []
        }

    if not props_payload:
        return False, ["No SPARK properties exist in Notion database yet (run ./spark notion init-schema --confirm)."]

    notion_request(token, "PATCH", f"/pages/{page_id}", {"properties": props_payload})
    return True, warnings


def cmd_sync(
    spark_root: Path,
    cfg: dict[str, str],
    token: str,
    target_slug: str | None,
    commit_ref: str,
    interactive: bool,
) -> int:
    if (cfg.get("NOTION_ENABLED") or "false").lower() != "true":
        if interactive:
            print('Notion sync is disabled (set NOTION_ENABLED="true" in spark.config).')
        return 0
    db_id = cfg.get("NOTION_DATABASE_ID") or ""
    if not token or not db_id:
        if interactive:
            print("ERROR: NOTION_API_KEY (.env) or NOTION_DATABASE_ID (spark.config) is missing.", file=sys.stderr)
            return 1
        return 0

    library_root = resolve_library_root(spark_root, cfg)
    pending_file = library_root / ".git" / "notion-pending-sync"
    slugs: set[str] = set()

    if target_slug:
        slugs.add(target_slug)
    else:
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
        if interactive:
            print("No shelf ideas to sync.")
        return 0

    try:
        db = notion_request(token, "GET", f"/databases/{db_id}")
    except NotionPermissionError as exc:
        print(f"PERMISSION ERROR: {exc}", file=sys.stderr)
        print(
            "Check Notion integration capabilities (Read + Update content; File Upload may also require Insert content).",
            file=sys.stderr,
        )
        return 1 if interactive else 0
    except NotionNetworkError as exc:
        print(f"[{dt.datetime.now().isoformat(timespec='seconds')}] Notion offline, queued {sorted(slugs)}: {exc}")
        existing_pending = set(pending_file.read_text(encoding="utf-8").splitlines()) if pending_file.is_file() else set()
        merged = sorted(s for s in (existing_pending | slugs) if s.strip())
        pending_file.write_text("\n".join(merged) + "\n", encoding="utf-8")
        return 0

    existing_db_props = set(db.get("properties", {}).keys())
    pnames = get_prop_names(cfg)
    gh_base = get_github_base_url(library_root)
    sync_state = load_sync_state(library_root)
    still_pending: list[str] = []

    for slug in sorted(slugs):
        try:
            synced, warnings = sync_single_idea(
                library_root,
                cfg,
                token,
                slug,
                pnames,
                gh_base,
                existing_db_props,
                sync_state,
                force_files=bool(target_slug),
            )
            for w in warnings:
                print(f"WARNING ({slug}): {w}", file=sys.stderr)
            if synced:
                print(f"[{dt.datetime.now().isoformat(timespec='seconds')}] Synced {slug} -> Notion")
        except NotionPermissionError as exc:
            # Stop immediately and surface exact permission error (do not silently swallow!)
            print(f"PERMISSION ERROR ({slug}): {exc}", file=sys.stderr)
            print(
                "Notion File Upload returned a permission error. Enable 'Insert content' on your Notion integration and re-run ./spark notion sync "
                + slug,
                file=sys.stderr,
            )
            save_sync_state(library_root, sync_state)
            return 1
        except NotionNetworkError as exc:
            print(f"[{dt.datetime.now().isoformat(timespec='seconds')}] Deferred {slug} (offline): {exc}")
            still_pending.append(slug)
        except RuntimeError as exc:
            print(f"ERROR ({slug}): {exc}", file=sys.stderr)
            if interactive:
                save_sync_state(library_root, sync_state)
                return 1
            still_pending.append(slug)

    save_sync_state(library_root, sync_state)
    if still_pending:
        pending_file.write_text("\n".join(still_pending) + "\n", encoding="utf-8")
    elif not target_slug and pending_file.is_file():
        pending_file.unlink()
    return 0


def main() -> int:
    spark_root = Path(__file__).resolve().parents[4]
    parser = argparse.ArgumentParser(description="SPARK generic Notion inbox & showcase helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("inspect", help="Read-only inspection of configured Notion database")
    p_init = sub.add_parser("init-schema", help="Add SPARK properties to the Notion database")
    p_init.add_argument("--confirm", action="store_true", help="Explicit confirmation required to patch Notion schema")

    sub.add_parser("inbox", help="List unshelved Notion cards (read-only)")

    p_pull = sub.add_parser("pull", help="Pull ONE chosen Notion card into library/shelf/<slug>/")
    p_pull.add_argument("selector", help="1-based inbox number, exact title, or Notion page ID prefix")
    p_pull.add_argument("--slug", default=None, help="Optional custom folder slug")

    p_ref = sub.add_parser("refresh", help="Manually pull latest Notion raw notes for a shelved idea")
    p_ref.add_argument("slug", help="Idea folder slug under library/shelf/")

    p_sync = sub.add_parser("sync", help="Manually sync one idea (or latest changed ideas) to Notion showcase")
    p_sync.add_argument("slug", nargs="?", default=None, help="Optional idea folder slug under library/shelf/")
    p_sync.add_argument("--commit", default="HEAD", help="Git commit ref when slug is omitted (default: HEAD)")

    p_hook = sub.add_parser("sync-changed", help="Post-commit hook mode: sync changed shelf ideas to Notion")
    p_hook.add_argument("--commit", default="HEAD", help="Git commit ref in library/ (default: HEAD)")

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
    if args.cmd == "sync":
        return cmd_sync(spark_root, cfg, token, args.slug, args.commit, interactive=True)
    if args.cmd == "sync-changed":
        return cmd_sync(spark_root, cfg, token, None, args.commit, interactive=False)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
