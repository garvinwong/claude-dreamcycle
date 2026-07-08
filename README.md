# dreamcycle

A **sleep/dream cycle for Claude Code** — the periodic housekeeping pass your
agent's memory and workspace never get on their own.

Claude Code has no native "sleep-time" mechanism. Auto-memory only *writes*;
`/compact` summarizes a single live session and never persists across sessions;
there's no session-end hook suited to consolidation; and `CronCreate` only
fires while a session is open. So a long-lived workspace quietly rots: the
memory index bloats, notes become orphaned, links go dangling, scheduled jobs
die unnoticed, and screenshots/temp files pile up. Nothing is *event* enough to
trigger a fix.

`dreamcycle` fills that gap. Inspired by memory-consolidation work
(OpenClaw's *dreaming*, Letta's *sleep-time compute*, Stanford's generative-agent
*reflection*, Mem0), it runs on a timer and does the four things a good night's
sleep does: **summarize, reflect, consolidate, and let go.**

> Not to be confused with write-time memory compressors (e.g. claude-mem).
> dreamcycle is the *periodic janitor*, not the capture layer.

## Two tiers

| tier | cadence | mutates files? | does |
|------|---------|----------------|------|
| **light** | daily | no (read-only) | health probe + reflection candidates + clutter scan → text digest |
| **deep** | weekly | yes (guarded) | the above + workspace sweep + semantic-cleanup manifest through a **co-review gate** → approval card |

## What makes it safe

- **Shadow-first.** Everything runs report-only until you flip `shadow_default`.
  Even then, execution is per-layer (`workspace_sweep`, `memory_curation`).
- **Forget = move, never delete.** Every "removal" is an `mv` into an archive
  folder. Fully reversible.
- **Co-review gate.** Semantic cleanup (archiving an orphaned note) is proposed
  as a manifest and voted on by ≥2 **independent** reviewers. Only unanimous
  approvals on deterministic actions auto-run; anything else — a rejection,
  disagreement, an unreachable reviewer, or a content rewrite — goes to a human
  **approval queue**, rendered as a grouped, summarized card. Rejections are
  kept on record, never silently dropped.
- **Self-monitoring & sleep-lock.** The health probe watches its own last-run so
  the cycle can't silently become a dead job; a lock skips runs that would race
  a competing process or a `git index.lock`.

## Install

```bash
pip install pyyaml requests
# optional, for the image approval cards:
pip install playwright && playwright install chromium
cp dreamcycle.example.yml dreamcycle.yml   # then edit paths
export ANTHROPIC_API_KEY=...               # for reflection + co-review reviewers
```

## Use

```bash
python -m dreamcycle.core run --mode light --shadow      # daily read-only
python -m dreamcycle.core run --mode deep  --shadow      # weekly, report only
python -m dreamcycle.core queue                          # show approval queue
python -m dreamcycle.core approve A,3                    # approve group A + item 3
python -m dreamcycle.core reject 9 --reason "still used" # reject (kept on record)
```

Wire the tiers to `systemd` timers (templates in `systemd/`) or any scheduler.

## Adapters (bring your own everything)

The core is provider-agnostic; all outside I/O goes through three small
interfaces with batteries-included defaults:

- **Notifier** — `console` / `file` / `telegram`
- **Reviewer** — `anthropic` (Messages API) / `command` (any CLI on stdin)
- **LLM** — `anthropic` / `command`

Subclass and register your own in `dreamcycle/adapters/`.

## Not included (extension points)

Semantic *rewriting* of note content (trimming, merging) is intentionally out of
scope — it's the part most specific to your memory conventions. dreamcycle
detects orphans/duplicates and proposes archiving; **bring your own curator** for
in-place content surgery, triggered from the approval queue's `merge_dup` items.

## License

MIT
