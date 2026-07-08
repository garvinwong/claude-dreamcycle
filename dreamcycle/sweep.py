"""Workspace clutter sweep.

Config-driven rules identify disposable files (screenshots, caches, temp
scripts, ...). Conservative by construction: skips recently-modified files and
symlinks, and *moves* matches into the archive dir — never deletes.
"""
from __future__ import annotations

import os
import re
import shutil
import time
from collections import defaultdict
from pathlib import Path

from . import config


def scan(cfg):
    ws = Path(cfg["paths"]["workspace"]).resolve()
    sc = cfg.get("sweep", {})
    protect_recent = sc.get("protect_recent_days", 3)
    now = time.time()
    findings = []
    for rule in sc.get("rules", []):
        root = (ws / rule["root"]).resolve()
        if not root.exists():
            continue
        pat = re.compile(rule["match"])
        walker = (os.walk(root) if rule.get("recursive")
                  else [(str(root), [], [f.name for f in root.iterdir() if f.is_file()])])
        for dpath, _dirs, files in walker:
            for fn in files:
                if not pat.match(fn):
                    continue
                fp = os.path.join(dpath, fn)
                if os.path.islink(fp):
                    continue
                try:
                    idle = (now - os.path.getmtime(fp)) / 86400
                    size = os.path.getsize(fp)
                except OSError:
                    continue
                if idle < protect_recent:
                    continue
                findings.append({"cat": rule["cat"], "path": os.path.relpath(fp, ws),
                                 "size": size, "idle_days": int(idle)})
    return ws, findings


def summarize(findings):
    by = defaultdict(lambda: {"n": 0, "bytes": 0})
    for f in findings:
        by[f["cat"]]["n"] += 1
        by[f["cat"]]["bytes"] += f["size"]
    return dict(by)


def apply_sweep(cfg, ws, findings):
    """mv each finding into archive_dir/sweep_<date>/<cat>/<relpath>. Never rm."""
    stamp = config.today().strftime("%Y%m%d")
    dest_root = Path(cfg["paths"]["archive_dir"]) / f"sweep_{stamp}"
    moved = []
    for f in findings:
        src = Path(ws) / f["path"]
        if not src.exists():
            continue
        dst = dest_root / f["cat"] / f["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        moved.append({"from": f["path"], "to": str(dst.relative_to(ws))})
    return moved
