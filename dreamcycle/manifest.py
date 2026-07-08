"""Build the semantic-cleanup manifest from a memscan result.

Two action types in the MVP:
  archive_orphan : an unreferenced note -> archive (deterministic, reversible;
                   may auto-execute if the co-review gate approves)
  merge_dup      : same-named notes in >1 place -> content merge (a rewrite;
                   always routed to the human, never auto-run)

Content trimming/merging execution is out of scope (BYO curator); the manifest
only *proposes*.
"""
from __future__ import annotations

import os
import time

from . import memscan


def build(cfg):
    m = cfg.get("memory", {})
    root = cfg["paths"]["workspace"]
    res = memscan.scan(root,
                       entry_points=m.get("entry_points", ["MEMORY.md", "README.md"]),
                       index_dirs=m.get("index_dirs", []))
    protect_recent = cfg.get("sweep", {}).get("protect_recent_days", 3)
    now = time.time()

    items = []
    for path in res["orphan_paths"]:
        name = os.path.basename(path)
        try:
            idle = (now - os.path.getmtime(path)) / 86400
        except OSError:
            idle = 999
        if idle < protect_recent:
            continue
        items.append({
            "id": f"orphan:{name}", "action": "archive_orphan",
            "target": path, "name": name,
            "rationale": f"orphan: unreachable from entry points; idle {int(idle)}d; "
                         "archive is reversible (mv, not delete)",
            "auto_executable": True,
        })
    for name, paths in res["duplicates"].items():
        items.append({
            "id": f"dup:{name}", "action": "merge_dup",
            "target": paths, "name": name,
            "rationale": f"{len(paths)} copies with the same name; possible merge (content rewrite)",
            "auto_executable": False,
        })
    return {
        "kpi": {"total": res["total"], "reachable": res["reachable"],
                "reach_pct": res["reach_pct"], "orphans": len(res["orphans"]),
                "dups": len(res["duplicates"])},
        "items": items,
    }
