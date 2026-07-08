"""Co-review gate: independent reviewers vote on a semantic-cleanup manifest.

Aggregation is fail-safe — anything short of clear, sufficient agreement is
routed to the human, never auto-executed:
  - action must be in auto_exec_actions (deterministic, reversible), AND
  - >= min_approvals reviewers approve, AND
  - no reviewer rejects
  otherwise -> owner. If fewer reviewers succeed than min_approvals, every item
  drops to owner (a broken/unreachable reviewer must never widen what auto-runs).
"""
from __future__ import annotations

from .adapters.base import build_reviewer

REVIEW_SYS = (
    "You are an independent reviewer for a memory-base cleanup. You get a JSON "
    "manifest; each item has id / action / name / rationale. Action "
    "'archive_orphan' means: move an unreferenced note to an archive folder "
    "(reversible mv, not deletion). Judge each item independently and "
    "CONSERVATIVELY — if you doubt the note is truly disposable, or it might be "
    "referenced in some non-link way, or the rationale is weak, reject. Output a "
    'JSON array only: [{"id":..., "verdict":"approve"|"reject", "reason":"..."}].'
)


def _run_reviewer(spec, items):
    r = build_reviewer(spec)
    try:
        return {"name": r.name, "verdicts": r.review(items, REVIEW_SYS)}, None
    except Exception as e:  # noqa: BLE001
        return None, f"{r.name}: {e}"


def aggregate(items, reviews, min_approvals):
    n = len(reviews)
    out = []
    for it in items:
        votes = [{"name": rv["name"], **(rv["verdicts"].get(it["id"]) or {"verdict": "?"})}
                 for rv in reviews]
        approves = sum(1 for v in votes if v.get("verdict") == "approve")
        rejects = sum(1 for v in votes if v.get("verdict") == "reject")
        if not it.get("auto_executable"):
            status, why = "owner", "content rewrite — always owner"
        elif n < min_approvals:
            status, why = "owner", f"only {n} reviewer(s) < {min_approvals} needed"
        elif rejects:
            status, why = "owner", f"{rejects} reviewer(s) rejected"
        elif approves >= min_approvals:
            status, why = "approved", f"{approves} unanimous approvals"
        else:
            status, why = "owner", "insufficient approvals"
        out.append({**it, "status": status, "review_why": why, "votes": votes})
    return out


def co_review(cfg, manifest):
    rc = cfg.get("review", {})
    specs = rc.get("reviewers", [{"kind": "anthropic"}])
    min_appr = rc.get("min_approvals", 2)
    items = manifest["items"]
    if not items:
        return {"reviewed": [], "reviewers": [], "errors": []}

    reviews, errors = [], []
    for spec in specs:
        res, err = _run_reviewer(spec, items)
        (reviews.append(res) if res else errors.append(err))

    reviewed = aggregate(items, reviews, min_appr)
    return {
        "reviewed": reviewed,
        "reviewers": [r["name"] for r in reviews],
        "errors": errors,
        "approved_count": sum(1 for x in reviewed if x["status"] == "approved"),
        "owner_count": sum(1 for x in reviewed if x["status"] == "owner"),
    }
