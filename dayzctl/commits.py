"""Conventional Commits v1.0.0 message validator (stdlib only)."""

from __future__ import annotations

from pathlib import Path
import re

ALLOWED_TYPES = frozenset(
    {
        "feat",
        "fix",
        "build",
        "chore",
        "ci",
        "docs",
        "perf",
        "refactor",
        "revert",
        "style",
        "test",
    }
)
HEADER_RE = re.compile(
    r"^(?P<type>[a-z]+)(?:\((?P<scope>[a-z0-9][a-z0-9._/-]*)\))?(?P<breaking>!)?:\s(?P<description>.+)$"
)
PASSTHROUGH_PREFIXES = ("Merge ", "Revert ", "fixup! ", "squash! ", "amend! ")
SCISSOR_LINE = "# ------------------------ >8 ------------------------"
SPEC_URL = "https://www.conventionalcommits.org/en/v1.0.0/"


def _strip_git_comments(raw: str) -> str:
    """Drop git commit -v scissors/diff section, comment lines, and trailing blank lines."""
    kept: list[str] = []
    for line in raw.splitlines():
        if line == SCISSOR_LINE:
            break
        if line.startswith("#"):
            continue
        kept.append(line.rstrip("\r"))
    while kept and kept[-1] == "":
        kept.pop()
    return "\n".join(kept)


def validate_commit_message(raw_message: str) -> list[str]:
    """Validate a commit message against Conventional Commits v1.0.0."""
    cleaned = _strip_git_comments(raw_message)
    if not cleaned.strip():
        return ["Commit message is empty."]

    lines = cleaned.splitlines()
    header = lines[0]

    if header.startswith(PASSTHROUGH_PREFIXES):
        return []

    errors: list[str] = []
    match = HEADER_RE.match(header)
    if not match:
        errors.append(
            f"Invalid header {header!r}. Expected '<type>[(<scope>)][!]: <description>' "
            f"(with a single space after ':')."
        )
    else:
        commit_type = match.group("type")
        description = match.group("description")
        if commit_type not in ALLOWED_TYPES:
            errors.append(
                f"Invalid commit type '{commit_type}'. "
                f"Allowed types: {', '.join(sorted(ALLOWED_TYPES))}."
            )
        if not description.strip():
            errors.append("Commit description must not be empty.")
        elif description[0].isspace():
            errors.append("Header must have exactly one space after ':'.")

    if len(lines) > 1:
        if lines[1] != "":
            errors.append("Body/footer must be separated from the header by a blank line.")
        for line in lines[2:]:
            if line.startswith("BREAKING CHANGE:") or line.startswith("BREAKING-CHANGE:"):
                _, detail = line.split(":", 1)
                if not detail.strip():
                    errors.append(f"Footer '{line.split(':', 1)[0]}:' must include a description.")

    return errors


def validate_commit_file(path: Path) -> list[str]:
    """Read a commit message file and validate it against Conventional Commits v1.0.0."""
    return validate_commit_message(path.read_text(encoding="utf-8"))
