---
status: "accepted"
date: 2026-12-22
decision-makers: repository maintainer
consulted: ""
informed: ""
---

# Use MADR 4.0 for architectural decision records

## Context and Problem Statement

`dayz-server-ops` encodes several non-obvious, hard-to-reverse choices across hardware pinning, networking, persistence lifecycle, and tooling. Keeping the "why" solely inside a living implementation plan makes it harder to distinguish durable decisions from transient rollout tasks and to see why alternatives were rejected. How should we record architectural decisions in this repository?

## Decision Drivers

* Version-controlled Markdown next to code with zero external dependencies
* Consistent metadata (`status`, `date`) and headings so `dayzctl validate` can check records automatically
* Low friction for authoring new decisions while keeping a high bar against noise

## Considered Options

* MADR 4.0 under `docs/decisions/` with `dayzctl adr` tooling
* Nygard-style ADRs without standardized frontmatter
* Embedding all rationale solely inside `docs/implementation-plan.md`

## Decision Outcome

Chosen option: "MADR 4.0 under `docs/decisions/` with `dayzctl adr` tooling", because it provides a well-known, tool-friendly Markdown format (YAML frontmatter + structured sections) that fits cleanly into the repository's existing stdlib `dayzctl validate` workflow.

Only record an ADR when **all three** hold:
1. **Hard to reverse** — meaningful cost to change later.
2. **Surprising without context** — a future reader would ask "why was it done this way?".
3. **Real trade-off** — genuine alternatives existed and one was chosen for specific reasons.

### Consequences

* Good, because durable rationale and rejected alternatives live in immutable, numbered records under `docs/decisions/` separate from phased rollout steps.
* Good, because `dayzctl validate` catches broken frontmatter, duplicate numbers, missing sections, and stale index links automatically.
* Bad, because architectural changes require updating or superseding an ADR in addition to changing code and docs.

### Confirmation

Confirmed by `python3 -m dayzctl validate`, `python3 -m dayzctl adr list`, and unit tests in `tests/test_dayzctl.py`.

## Pros and Cons of the Options

### MADR 4.0 under `docs/decisions/` with `dayzctl adr` tooling

* Good, because widely recognized standard with explicit `status`, `date`, `Considered Options`, and `Confirmation` fields.
* Good, because simple enough to parse and validate using only Python's standard library.
* Bad, because slightly more structured boilerplate than a free-form single paragraph.

### Nygard-style ADRs without standardized frontmatter

* Good, because minimal boilerplate.
* Bad, because inconsistent status/date metadata makes automated indexing and validation harder.

### Embedding all rationale solely inside `docs/implementation-plan.md`

* Good, because fewer files to maintain initially.
* Bad, because rollout instructions change over time and obscure which decisions are permanent and why alternatives were rejected.

## More Information

* [MADR specification](https://adr.github.io/madr/)
* [docs/decisions/README.md](README.md)
* [docs/decisions/adr-template.md](adr-template.md)
