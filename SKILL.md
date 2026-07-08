---
name: dreamcycle
description: A periodic sleep/dream cycle for a Claude Code workspace — consolidate memory, tidy the workspace, probe health, and distill new knowledge on a timer. Use when asked to run housekeeping over a long-lived agent workspace, or on the triggers below. Light (daily) is read-only; deep (weekly) sweeps clutter and runs a co-reviewed semantic-cleanup gate, producing a grouped approval card. Triggers: "run dreamcycle", "light sleep", "deep sleep", "dream cycle", "housekeeping pass", "memory checkup", "approval queue", "approve <group/seq>", "reject <n>".
version: 0.1.0
---

# dreamcycle

Periodic housekeeping for a Claude Code workspace. Fills the gap that Claude
Code has no native sleep-time consolidation. See README.md for the full design.

## When to use
- The user asks to run/schedule housekeeping, memory consolidation, or a
  "checkup" over a workspace/vault.
- The user responds to an approval queue: "approve A", "approve 1,3",
  "approve all", "reject 9 <reason>".

## How to run
```bash
python -m dreamcycle.core run --mode light --shadow   # daily, read-only
python -m dreamcycle.core run --mode deep  --shadow   # weekly, report-only until trusted
python -m dreamcycle.core queue                       # list pending approvals
python -m dreamcycle.core approve <spec>              # group id / seq / all
python -m dreamcycle.core reject <spec> --reason ...
```

## Ground rules (do not violate)
1. **Shadow first.** Never flip `execute.shadow_default` to false without the
   owner's explicit say-so.
2. **Forget = mv, never rm.** All archiving moves files into the archive dir.
3. **Co-review gate is fail-safe.** Only unanimous reviewer approvals on
   deterministic actions auto-run; everything else goes to the owner queue.
   Never bypass the gate to auto-execute a `merge_dup` (content rewrite).
4. **Rejections stay on record.** Never silently drop a rejected item.
5. Config lives in `dreamcycle.yml`; secrets come from the environment only.
