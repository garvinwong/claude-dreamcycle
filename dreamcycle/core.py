"""dreamcycle orchestrator + CLI.

Two tiers:
  light : read-only probe + reflection candidates + clutter scan  -> text digest
  deep  : the above + workspace sweep + semantic-cleanup manifest through the
          co-review gate -> approval card; unresolved items -> owner queue

Safety:
  --shadow / execute.shadow_default : report only, never mutate
  a sleep-lock skips the run if a competing process or a git index.lock is active

Sub-commands:
  run --mode light|deep [--shadow]     run a cycle
  queue                                show the owner approval queue
  approve <spec> [--dry]               approve items (group id / seq / all)
  reject <spec> [--reason ...]         reject items (kept on record)
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import approve as approve_mod
from . import config, coreview, health, manifest, reflect, render, sweep
from .adapters.base import build_notifier


# --- sleep lock ------------------------------------------------------------
def acquire_lock(cfg):
    lk = cfg.get("lock", {})
    kin = {os.getpid(), os.getppid()}
    for pat in lk.get("check_processes", []):
        r = subprocess.run(["pgrep", "-f", pat], capture_output=True, text=True)
        if r.returncode == 0:
            pids = [int(x) for x in r.stdout.split() if x.strip().isdigit() and int(x) not in kin]
            if pids:
                return False, f"'{pat}' is running (pid {pids[0]}); skipping to avoid concurrent writes"
    if lk.get("check_git_index_lock"):
        if (Path(cfg["paths"]["workspace"]) / ".git" / "index.lock").exists():
            return False, ".git/index.lock present; skipping"
    return True, "ok"


# --- semantic-cleanup via co-review gate -----------------------------------
def run_curation(cfg, do_exec):
    mf = manifest.build(cfg)
    review = coreview.co_review(cfg, mf)
    auto = set(cfg.get("review", {}).get("auto_exec_actions", ["archive_orphan"]))
    dest = Path(cfg["paths"]["archive_dir"]) / f"curate_{config.today():%Y%m%d}"

    executed, owner_items = [], []
    for it in review["reviewed"]:
        if it["status"] == "approved" and it["action"] in auto:
            if not do_exec:
                executed.append({**it, "exec": "shadow"}); continue
            src = Path(it["target"])
            if not src.exists():
                continue
            try:
                import shutil
                dst = dest / src.name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
                executed.append({**it, "exec": "moved", "to": str(dst)})
            except Exception as e:  # noqa: BLE001
                owner_items.append({**it, "exec_error": str(e)})
        else:
            owner_items.append(it)

    added, live = approve_mod.add_items(cfg, owner_items) if owner_items else (0, [])
    return {"kpi": mf["kpi"], "reviewers": review["reviewers"], "errors": review["errors"],
            "executed": executed, "owner_pending": live,
            "note": f"reviewed by {review['reviewers']}; "
                    f"{'archived' if do_exec else 'would archive'} {len(executed)}, "
                    f"{len(owner_items)} to owner"}


# --- tiers ------------------------------------------------------------------
def run(cfg, mode, shadow):
    ex = cfg.get("execute", {})
    shadow = shadow or ex.get("shadow_default", True)
    notifier = build_notifier(cfg.get("notifier", {"kind": "console"}))

    h = health.probe(cfg)
    lines = [f"dreamcycle {mode} ({'shadow' if shadow else 'execute'})",
             health.summarize(h)]

    if mode == "light":
        sc = sweep.summarize(sweep.scan(cfg)[1])
        rf = reflect.reflect(cfg, cfg.get("reflect", {}).get("days_light", 1))
        lines.append(f"clutter: {sum(v['n'] for v in sc.values())} file(s)")
        lines.append(f"reflection: {len(rf['candidates'])} candidate(s)")
        notifier.send_text("\n".join(lines))
        return {"mode": mode, "health": h}

    # deep
    do_sweep = (not shadow) and ex.get("workspace_sweep", False)
    ws, findings = sweep.scan(cfg)
    if do_sweep:
        moved = sweep.apply_sweep(cfg, ws, findings)
        lines.append(f"swept {len(moved)} file(s) -> archive")
    else:
        lines.append(f"clutter: {len(findings)} file(s) (shadow)")

    cur = None
    if ex.get("memory_curation") == "coreview":
        cur = run_curation(cfg, do_exec=not shadow)
        lines.append(f"curation: {cur['note']}")

    notifier.send_text("\n".join(lines))

    # approval card for anything routed to the owner
    if cur and cur["owner_pending"]:
        png = render.render_card(cfg) if cfg.get("output", {}).get("render_images", True) else None
        if png:
            notifier.send_image(png, caption=f"Approval queue: {len(cur['owner_pending'])} items")
        else:
            notifier.send_text(approve_mod.fmt_list(cfg, approve_mod.load(cfg)))
    return {"mode": mode, "health": h, "curation": cur}


# --- CLI --------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(prog="dreamcycle")
    ap.add_argument("--config", default="dreamcycle.yml")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("run"); p.add_argument("--mode", choices=["light", "deep"], required=True)
    p.add_argument("--shadow", action="store_true"); p.add_argument("--force", action="store_true")
    sub.add_parser("queue")
    pa = sub.add_parser("approve"); pa.add_argument("spec"); pa.add_argument("--dry", action="store_true")
    pr = sub.add_parser("reject"); pr.add_argument("spec"); pr.add_argument("--reason", default="")
    a = ap.parse_args(argv)

    cfg = config.load(a.config)

    if a.cmd == "run":
        if not a.force:
            ok, why = acquire_lock(cfg)
            if not ok:
                print(f"skip: {why}"); return
        run(cfg, a.mode, a.shadow)
    elif a.cmd == "queue":
        print(approve_mod.fmt_list(cfg, approve_mod.load(cfg)))
    elif a.cmd == "approve":
        for seq, name, note in approve_mod.approve(cfg, a.spec, dry=a.dry):
            print(f"[{seq}] {name}: {note}")
    elif a.cmd == "reject":
        for seq, name in approve_mod.reject(cfg, a.spec, reason=a.reason):
            print(f"[{seq}] {name}: rejected")


if __name__ == "__main__":
    main()
