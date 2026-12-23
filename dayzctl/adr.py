"""MADR 4.0 (Markdown Architectural Decision Records) listing, creation, indexing, and validation."""

from __future__ import annotations

from dataclasses import dataclass
import datetime
from pathlib import Path
import re

ADR_REL_DIR = Path("docs/decisions")
ADR_TEMPLATE_NAME = "adr-template.md"
ADR_README_NAME = "README.md"
ADR_FILE_RE = re.compile(r"^(\d{4})-([a-z0-9][a-z0-9-]*)\.md$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VALID_STATUSES = frozenset({"proposed", "rejected", "accepted", "deprecated", "superseded"})
REQUIRED_HEADINGS = (
    "## Context and Problem Statement",
    "## Considered Options",
    "## Decision Outcome",
)
INDEX_START = "<!-- adr-index:start -->"
INDEX_END = "<!-- adr-index:end -->"


@dataclass(frozen=True)
class AdrRecord:
    number: int
    filename: str
    path: Path
    title: str
    status: str
    date: str


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse leading YAML frontmatter block into a simple string dict."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, text

    meta: dict[str, str] = {}
    for raw_line in lines[1:end_idx]:
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {'"', "'"}:
            val = val[1:-1]
        meta[key] = val

    body = "\n".join(lines[end_idx + 1 :])
    return meta, body


def _extract_title(body: str) -> str:
    """Return the first H1 heading text from the Markdown body."""
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if line.startswith("# ") and not line.startswith("## "):
            return line[2:].strip()
    return ""


def _is_valid_status(status: str) -> bool:
    normalized = status.strip().lower()
    if normalized in VALID_STATUSES:
        return True
    return normalized.startswith("superseded by ") and len(normalized) > len("superseded by ")


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if not slug:
        raise ValueError(f"Cannot derive ADR filename slug from title: {title!r}")
    return slug


def list_adrs(repo_root: Path) -> list[AdrRecord]:
    """Return all numbered MADR records under docs/decisions/ sorted by number."""
    adr_dir = repo_root / ADR_REL_DIR
    if not adr_dir.is_dir():
        return []

    records: list[AdrRecord] = []
    for path in sorted(adr_dir.iterdir()):
        if not path.is_file():
            continue
        match = ADR_FILE_RE.match(path.name)
        if not match:
            continue
        meta, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        records.append(
            AdrRecord(
                number=int(match.group(1)),
                filename=path.name,
                path=path,
                title=_extract_title(body),
                status=meta.get("status", "").strip(),
                date=meta.get("date", "").strip(),
            )
        )
    return sorted(records, key=lambda r: (r.number, r.filename))


def validate_adrs(repo_root: Path) -> list[str]:
    """Validate MADR 4.0 structure, frontmatter, numbering, and README index."""
    errors: list[str] = []
    adr_dir = repo_root / ADR_REL_DIR
    if not adr_dir.is_dir():
        return [f"ADR directory missing: {ADR_REL_DIR}"]

    template_path = adr_dir / ADR_TEMPLATE_NAME
    if not template_path.is_file():
        errors.append(f"ADR template missing: {ADR_REL_DIR / ADR_TEMPLATE_NAME}")

    records = list_adrs(repo_root)
    seen_numbers: dict[int, str] = {}
    for rec in records:
        rel = ADR_REL_DIR / rec.filename
        if rec.number in seen_numbers:
            errors.append(
                f"Duplicate ADR number {rec.number:04d}: {seen_numbers[rec.number]} and {rec.filename}"
            )
        else:
            seen_numbers[rec.number] = rec.filename

        text = rec.path.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(text)
        if not meta:
            errors.append(f"Missing YAML frontmatter in {rel}")
        else:
            if not _is_valid_status(rec.status):
                errors.append(
                    f"Invalid ADR status '{rec.status}' in {rel} "
                    f"(expected one of {sorted(VALID_STATUSES)} or 'superseded by ...')"
                )
            if not DATE_RE.match(rec.date):
                errors.append(f"Invalid ADR date '{rec.date}' in {rel} (expected YYYY-MM-DD)")

        if not rec.title:
            errors.append(f"Missing '# Title' heading in {rel}")

        headings = {line.strip() for line in body.splitlines() if line.strip().startswith("## ")}
        for required in REQUIRED_HEADINGS:
            if required not in headings:
                errors.append(f"Missing required heading '{required}' in {rel}")

    readme_path = adr_dir / ADR_README_NAME
    if not readme_path.is_file():
        errors.append(f"ADR index missing: {ADR_REL_DIR / ADR_README_NAME}")
    else:
        readme_text = readme_path.read_text(encoding="utf-8")
        for rec in records:
            if rec.filename not in readme_text:
                errors.append(f"ADR '{rec.filename}' is not listed in {ADR_REL_DIR / ADR_README_NAME}")

    return errors


def _build_index_table(records: list[AdrRecord]) -> str:
    lines = [
        INDEX_START,
        "| ADR | Title | Status | Date |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for rec in records:
        safe_title = rec.title.replace("|", "\\|")
        lines.append(
            f"| [{rec.number:04d}]({rec.filename}) | {safe_title} | `{rec.status}` | {rec.date} |"
        )
    lines.append(INDEX_END)
    return "\n".join(lines)


def update_adr_index(repo_root: Path) -> Path:
    """Regenerate the ADR log table between index markers in docs/decisions/README.md."""
    readme_path = repo_root / ADR_REL_DIR / ADR_README_NAME
    if not readme_path.is_file():
        raise FileNotFoundError(f"ADR README not found: {readme_path}")

    content = readme_path.read_text(encoding="utf-8")
    start_idx = content.find(INDEX_START)
    end_idx = content.find(INDEX_END)
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        raise ValueError(
            f"Missing '{INDEX_START}' / '{INDEX_END}' markers in {readme_path}"
        )

    table_block = _build_index_table(list_adrs(repo_root))
    updated = content[:start_idx] + table_block + content[end_idx + len(INDEX_END) :]
    readme_path.write_text(updated, encoding="utf-8")
    return readme_path


def _render_from_template(
    template_text: str,
    *,
    title: str,
    status: str,
    adr_date: str,
    decision_makers: str,
) -> str:
    _, body = _parse_frontmatter(template_text)
    body_lines = body.lstrip("\n").splitlines()

    replaced_title = False
    for idx, line in enumerate(body_lines):
        if line.startswith("# ") and not line.startswith("## "):
            body_lines[idx] = f"# {title}"
            replaced_title = True
            break
    if not replaced_title:
        body_lines.insert(0, f"# {title}")

    frontmatter = "\n".join(
        [
            "---",
            f'status: "{status}"',
            f"date: {adr_date}",
            f'decision-makers: "{decision_makers}"' if decision_makers else 'decision-makers: ""',
            'consulted: ""',
            'informed: ""',
            "---",
            "",
        ]
    )
    return frontmatter + "\n".join(body_lines).rstrip("\n") + "\n"


def create_adr(
    repo_root: Path,
    title: str,
    *,
    status: str = "proposed",
    decision_makers: str = "",
    adr_date: str | None = None,
) -> Path:
    """Create the next numbered MADR 4.0 record and refresh docs/decisions/README.md."""
    clean_title = title.strip()
    if not clean_title:
        raise ValueError("ADR title must not be empty")
    if not _is_valid_status(status):
        raise ValueError(
            f"Invalid ADR status '{status}' (expected one of {sorted(VALID_STATUSES)} or 'superseded by ...')"
        )

    final_date = adr_date or datetime.date.today().isoformat()
    if not DATE_RE.match(final_date):
        raise ValueError(f"Invalid ADR date '{final_date}' (expected YYYY-MM-DD)")

    adr_dir = repo_root / ADR_REL_DIR
    adr_dir.mkdir(parents=True, exist_ok=True)

    existing = list_adrs(repo_root)
    next_num = max((r.number for r in existing), default=-1) + 1
    filename = f"{next_num:04d}-{_slugify(clean_title)}.md"
    out_path = adr_dir / filename
    if out_path.exists():
        raise FileExistsError(f"ADR file already exists: {out_path}")

    template_path = adr_dir / ADR_TEMPLATE_NAME
    if not template_path.is_file():
        raise FileNotFoundError(f"ADR template not found: {template_path}")

    rendered = _render_from_template(
        template_path.read_text(encoding="utf-8"),
        title=clean_title,
        status=status.strip().lower(),
        adr_date=final_date,
        decision_makers=decision_makers.strip(),
    )
    out_path.write_text(rendered, encoding="utf-8")
    update_adr_index(repo_root)
    return out_path
