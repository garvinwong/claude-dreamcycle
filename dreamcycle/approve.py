"""Owner approval queue + executor.

The co-review gate parks anything not auto-approved into a pending queue
(reports_dir/pending.json). The operator then approves/rejects by group id,
sequence number, or 'all'. Approving an archive_orphan moves the file to the
archive (reversible); merge_dup is marked for a human/agent to do the content
merge. Rejections are kept on record — never silently dropped.
"""
from __future__ import annotations

import json
import re
import shutil
from collections import defaultdict
from pathlib import Path

from . import config

PENDING = "pending.json"


def _pending_path(cfg):
    return Path(cfg["paths"]["reports_dir"]) / PENDING


def load(cfg):
    p = _pending_path(cfg)
    if not p.exists():
        return {"updated_at": None, "items": []}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"updated_at": None, "items": []}


def save(cfg, data):
    data["updated_at"] = config.now_iso()
    p = _pending_path(cfg)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# --- grouping + summaries (make the queue reviewable, not a wall of text) ---

def _groups(cfg):
    return cfg.get("review", {}).get("groups", [
        {"id": "C", "title": "Review each", "match": ".*", "rec": "read summary, decide",
         "kind": "review"}])


def classify(cfg, it):
    if it["action"] == "merge_dup":
        return "D"
    for g in _groups(cfg):
        if re.search(g["match"], it["name"]):
            return g["id"]
    return "?"


def group_meta(cfg, gid):
    if gid == "D":
        return {"title": "Merge (content surgery)", "rec": "approve, then merge by hand/agent",
                "kind": "manual"}
    for g in _groups(cfg):
        if g["id"] == gid:
            return g
    return {"title": "Other", "rec": "review", "kind": "review"}


def file_summary(target, limit=72):
    try:
        p = Path(target if isinstance(target, str) else target[0])
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[:40]
    except Exception:  # noqa: BLE001
        return "(unreadable)"
    desc = title = body = None
    in_fm = False
    for i, ln in enumerate(lines):
        s = ln.strip()
        if i == 0 and s == "---":
            in_fm = True; continue
        if in_fm:
            if s == "---":
                in_fm = False; continue
            if s.startswith("description:"):
                desc = s.split(":", 1)[1].strip().strip('"')
            continue
        if not s:
            continue
        if s.startswith("#") and title is None:
            title = s.lstrip("# ").strip()
        elif body is None and not s.startswith(("|", "-", "*", ">", "`", "[")):
            body = s
        if title and body:
            break
    out = desc or (f"{title}: {body}" if title and body else title or body or "(empty)")
    return out[:limit] + ("…" if len(out) > limit else "")


def enrich(cfg, items):
    changed = False
    for it in items:
        if it.get("status") != "pending":
            continue
        if "group" not in it:
            it["group"] = classify(cfg, it); changed = True
        if "summary" not in it:
            it["summary"] = file_summary(it["target"]); changed = True
    return changed


def add_items(cfg, owner_items):
    data = load(cfg)
    live = {it["id"] for it in data["items"] if it.get("status") == "pending"}
    seq = max((it.get("seq", 0) for it in data["items"]), default=0)
    added = 0
    for it in owner_items:
        if it["id"] in live:
            continue
        seq += 1
        data["items"].append({
            "seq": seq, "id": it["id"], "action": it["action"], "name": it["name"],
            "target": it["target"], "rationale": it.get("rationale", ""),
            "votes": it.get("votes", []), "review_why": it.get("review_why", ""),
            "status": "pending", "added_at": config.now_iso()})
        added += 1
    enrich(cfg, data["items"])
    save(cfg, data)
    return added, [it for it in data["items"] if it["status"] == "pending"]


# --- execution -------------------------------------------------------------

def _dest_root(cfg):
    return Path(cfg["paths"]["archive_dir"]) / f"curate_{config.today():%Y%m%d}"


def _exec(cfg, it, dry=False):
    if it["action"] == "archive_orphan":
        src = Path(it["target"])
        if not src.exists():
            return "failed", f"source missing: {src}"
        dst = _dest_root(cfg) / src.name
        if dry:
            return "approved", f"[dry] would mv -> {dst}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        it["to"] = str(dst)
        return "executed", f"archived -> {dst.name} (mv, reversible)"
    if it["action"] == "merge_dup":
        return ("approved" if dry else "approved_manual",
                "authorized; content merge to be done by a human/agent")
    return "failed", f"unknown action {it['action']}"


def _select(spec, cfg, items):
    pend = [it for it in items if it["status"] == "pending"]
    if spec.strip().lower() == "all":
        return pend
    enrich(cfg, pend)
    seqs, groups = set(), set()
    for tok in spec.replace(",", " ").split():
        if tok.isdigit():
            seqs.add(int(tok))
        else:
            groups.add(tok.upper())
    return [it for it in pend if it["seq"] in seqs or str(it.get("group")).upper() in groups]


def approve(cfg, spec, dry=False):
    data = load(cfg)
    chosen = _select(spec, cfg, data["items"])
    out = []
    for it in chosen:
        status, note = _exec(cfg, it, dry=dry)
        if not dry:
            it["status"], it["decided_at"], it["exec_note"] = status, config.now_iso(), note
        out.append((it["seq"], it["name"], note))
    if not dry:
        save(cfg, data)
    return out


def reject(cfg, spec, reason=""):
    data = load(cfg)
    chosen = _select(spec, cfg, data["items"])
    for it in chosen:
        it["status"], it["decided_at"], it["reject_reason"] = "rejected", config.now_iso(), reason
    save(cfg, data)
    return [(it["seq"], it["name"]) for it in chosen]


# --- text rendering (fallback; image card is in render.py) -----------------

def _vote_label(it):
    vs = [v.get("verdict") for v in it.get("votes", [])]
    a, r = vs.count("approve"), vs.count("reject")
    if not vs:
        return "no review"
    if not r:
        return f"{a} approve"
    if not a:
        return f"{r} reject"
    return f"split {a}a/{r}r"


def fmt_list(cfg, data):
    pend = [it for it in data["items"] if it["status"] == "pending"]
    if not pend:
        return "Approval queue: empty"
    enrich(cfg, pend)
    by = defaultdict(list)
    for it in pend:
        by[it.get("group", "?")].append(it)
    lines = [f"Approval queue: {len(pend)} item(s) in {len(by)} group(s)",
             "reply: approve A  |  approve 1,3  |  approve all  |  reject 2 reason", ""]
    for g in sorted(by):
        gm = group_meta(cfg, g)
        lines.append(f"[{g}] {gm['title']} ({len(by[g])}) — {gm['rec']}")
        for it in by[g]:
            lines.append(f"  {it['seq']}. {it['name']} — {it.get('summary','')} ({_vote_label(it)})")
        lines.append("")
    return "\n".join(lines).rstrip()
