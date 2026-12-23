# Architectural Decision Records

This repository records durable architectural decisions using **[MADR 4.0](https://adr.github.io/madr/)** (Markdown Architectural Decision Records).

## When to Write an ADR

Only add an ADR when **all three** criteria apply:

1. **Hard to reverse** — meaningful cost to undo later.
2. **Surprising without context** — a future reader would ask "why was it done this way?".
3. **Real trade-off** — genuine alternatives existed and one was chosen for specific reasons.

## Workflow

```bash
python3 -m dayzctl adr list                       # List all ADRs and their status
python3 -m dayzctl adr new "Short decision title" # Create the next numbered MADR file & update this index
python3 -m dayzctl adr index                      # Rebuild the table below from docs/decisions/*.md
python3 -m dayzctl validate                       # Verify ADR frontmatter, headings, numbering, and index links
```

Start new records from [adr-template.md](adr-template.md) (used automatically by `dayzctl adr new`).

## Decision Log

<!-- adr-index:start -->
| ADR | Title | Status | Date |
| :--- | :--- | :--- | :--- |
| [0000](0000-use-madr.md) | Use MADR 4.0 for architectural decision records | `accepted` | 2026-12-22 |
| [0001](0001-co-host-on-cachyos-with-ccd1-pinning.md) | Co-host native Linux DayZServer on CachyOS with CCD1 pinning | `accepted` | 2026-12-22 |
| [0002](0002-tailscale-node-sharing-for-remote-access.md) | Use Tailscale Node Sharing with ACLs for remote friend access | `accepted` | 2026-12-22 |
| [0003](0003-terjemods-day-zero-persistence-commitment.md) | Commit to TerjeMods from Day 0 of persistence with NoPvP | `accepted` | 2026-12-22 |
| [0004](0004-stdlib-dayzctl-and-immutable-workshop-staging.md) | Use stdlib dayzctl and immutable Workshop staging | `accepted` | 2026-12-22 |
<!-- adr-index:end -->
