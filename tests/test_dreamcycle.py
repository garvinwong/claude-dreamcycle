"""Offline tests: no network, no external services."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dreamcycle import coreview, memscan, sweep  # noqa: E402
from dreamcycle.adapters import base, reviewer  # noqa: E402

VAULT = Path(__file__).resolve().parent.parent / "examples" / "sample_vault"


def test_memscan_orphan_and_dangling():
    r = memscan.scan(str(VAULT), entry_points=["MEMORY.md"])
    assert r["total"] == 6
    assert "orphan_island.md" in r["orphans"]
    # gamma is reachable ONLY via a wikilink -> must not be an orphan
    assert "gamma.md" not in r["orphans"]
    assert any(d["missing"] == "ghost.md" for d in r["dangling"])


def test_verdict_tolerant_parse():
    txt = 'ok:\n[{"id":"x","verdict":"approve","reason":"a"}] done'
    v = reviewer.parse_verdicts(txt)
    assert v["x"]["verdict"] == "approve"


def _items():
    return [{"id": "orphan:a", "action": "archive_orphan", "name": "a", "auto_executable": True},
            {"id": "dup:b", "action": "merge_dup", "name": "b", "auto_executable": False}]


def test_gate_unanimous_approve_auto():
    reviews = [{"name": "r1", "verdicts": {"orphan:a": {"verdict": "approve"}}},
               {"name": "r2", "verdicts": {"orphan:a": {"verdict": "approve"}}}]
    out = {x["id"]: x for x in coreview.aggregate(_items(), reviews, 2)}
    assert out["orphan:a"]["status"] == "approved"
    assert out["dup:b"]["status"] == "owner"  # content rewrite always owner


def test_gate_any_reject_to_owner():
    reviews = [{"name": "r1", "verdicts": {"orphan:a": {"verdict": "approve"}}},
               {"name": "r2", "verdicts": {"orphan:a": {"verdict": "reject"}}}]
    out = {x["id"]: x for x in coreview.aggregate(_items(), reviews, 2)}
    assert out["orphan:a"]["status"] == "owner"


def test_gate_insufficient_reviewers_failsafe():
    # only one reviewer succeeded but 2 required -> everything to owner
    reviews = [{"name": "r1", "verdicts": {"orphan:a": {"verdict": "approve"}}}]
    out = {x["id"]: x for x in coreview.aggregate(_items(), reviews, 2)}
    assert out["orphan:a"]["status"] == "owner"


def test_notifier_factory_and_file(tmp_path):
    p = tmp_path / "n.log"
    n = base.build_notifier({"kind": "file", "path": str(p)})
    n.send_text("hi")
    assert "hi" in p.read_text()


def test_sweep_protects_recent(tmp_path):
    (tmp_path / "junk.tmp").write_text("x")
    cfg = {"paths": {"workspace": str(tmp_path)},
           "sweep": {"protect_recent_days": 3,
                     "rules": [{"cat": "tmp", "root": ".", "recursive": False, "match": r".*\.tmp$"}]}}
    _ws, findings = sweep.scan(cfg)
    assert findings == []  # just-created file is protected
