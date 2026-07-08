"""Health probe: stale scheduled-job detection + dangling-link scan.

Read-only. Surfaces the two failure modes that silently rot a long-lived
workspace: jobs that stopped running ("thought it was running") and links that
point at files that no longer exist.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from . import config, memscan


def _parse_date(val):
    if not isinstance(val, str):
        return None
    mo = re.match(r"(\d{4})-(\d{2})-(\d{2})", val.strip())
    if not mo:
        return None
    try:
        return datetime(int(mo[1]), int(mo[2]), int(mo[3])).date()
    except ValueError:
        return None


def _dig(obj, field):
    if isinstance(obj, dict):
        if field in obj:
            return obj[field]
        for v in obj.values():
            if isinstance(v, dict) and field in v:
                return v[field]
    return None


def check_stale(cfg):
    ws = Path(cfg["paths"]["workspace"]).resolve()
    hc = cfg.get("health", {})
    stale_days = hc.get("stale_days", 7)
    today = config.today()
    out = []
    for w in hc.get("watch", []):
        fp = ws / w["path"]
        entry = {"label": w.get("label", w["path"]), "path": w["path"]}
        if not fp.exists():
            out.append({**entry, "status": "missing", "detail": "state file not found"})
            continue
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            out.append({**entry, "status": "unreadable", "detail": str(e)[:80]})
            continue
        d = _parse_date(_dig(data, w["field"]))
        if d is None:
            out.append({**entry, "status": "no_date", "detail": f"field {w['field']} unparseable"})
            continue
        age = (today - d).days
        if age > stale_days:
            out.append({**entry, "status": "stale", "last_run": d.isoformat(),
                        "detail": f"{age}d since last run (threshold {stale_days})"})
    return out


def probe(cfg):
    m = cfg.get("memory", {})
    res = memscan.scan(cfg["paths"]["workspace"],
                       entry_points=m.get("entry_points", ["MEMORY.md", "README.md"]),
                       index_dirs=m.get("index_dirs", []))
    stale = check_stale(cfg)
    return {
        "checked_at": config.today().isoformat(),
        "stale": stale,
        "stale_count": sum(1 for s in stale if s["status"] == "stale"),
        "dangling": res["dangling"],
        "dangling_count": len(res["dangling"]),
        "reach_pct": res["reach_pct"],
        "orphans": len(res["orphans"]),
    }


def summarize(res):
    lines = [f"Health @ {res['checked_at']}: "
             f"{res['stale_count']} stale job(s), {res['dangling_count']} dangling link(s), "
             f"reach {res['reach_pct']}%, {res['orphans']} orphan(s)"]
    for s in res["stale"]:
        lines.append(f"  [{s['status']}] {s['label']}: {s.get('detail','')}")
    for d in res["dangling"][:15]:
        lines.append(f"  dangling: {d['source']} -> {d['missing']}")
    return "\n".join(lines)
