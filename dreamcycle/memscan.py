"""Generic Markdown knowledge-base scanner.

Builds a link graph over a folder of Markdown notes and reports:
  - reachability from entry points (which notes are findable by following links)
  - orphans   : notes reachable from nothing (candidate islands)
  - dangling  : links that point at a note/file that does not exist
  - duplicates: same basename in more than one place

Link kinds understood:
  [text](path.md)      markdown links
  `path.md`            inline-code file references
  [[wikilink]]         wiki-style links (followed in reachability)

This replaces any host-specific curator for the "find what's disconnected"
job. Semantic rewriting (trimming/merging note *content*) is intentionally out
of scope — see the "bring your own curator" extension point in the README.
"""
from __future__ import annotations

import os
import re
from collections import defaultdict
from pathlib import Path

MD_LINK = re.compile(r"\]\(([^)]+)\)")
CODE_REF = re.compile(r"`([^`]+\.md)`")
WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")

# tokens that are clearly placeholders/globs, not real filenames
NOISE = ("*", "{", "}", "…", "YYYY", "MM-DD", "<", ">")

DEFAULT_SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".cache"}


def _clean_target(raw: str) -> str | None:
    if raw.startswith(("http://", "https://", "mailto:", "#")):
        return None
    t = raw.split("#")[0].strip()
    if " " in t:  # e.g. "@import path.md" -> take the .md token
        toks = [x for x in t.split() if x.endswith(".md")]
        if not toks:
            return None
        t = toks[-1]
    if not t.endswith(".md"):
        return None
    if any(n in t for n in NOISE):
        return None
    return t


def scan(root, entry_points=("MEMORY.md", "README.md"),
         index_dirs=None, skip_dirs=None):
    """Scan `root` (recursively) plus any `index_dirs` (for basename fallback,
    e.g. sibling folders that legitimately hold referenced files).

    Returns a dict with counts and lists; see keys at the bottom.
    """
    root = Path(root).resolve()
    skip = set(DEFAULT_SKIP_DIRS) | set(skip_dirs or [])

    files: dict[str, dict] = {}
    for dpath, dirs, fnames in os.walk(root):
        dirs[:] = [d for d in dirs if d not in skip]
        for fn in fnames:
            if not fn.endswith(".md") or ".bak" in fn:
                continue
            fp = os.path.join(dpath, fn)
            try:
                content = Path(fp).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            links = MD_LINK.findall(content) + CODE_REF.findall(content)
            wikis = WIKILINK.findall(content)
            files[fp] = {
                "name": fn,
                "chars": len(content),
                "links": links,
                "wikis": [w.split("|")[0].split("#")[0].strip() for w in wikis],
            }

    # basename index: everything under root (+ index_dirs), for link resolution
    bn_index = {m["name"].lower() for m in files.values()}
    for d in (index_dirs or []):
        dp = Path(d)
        if not dp.exists():
            continue
        for f in dp.rglob("*.md"):
            if ".bak" not in f.name:
                bn_index.add(f.name.lower())

    reachable, hops = _reachability(files, entry_points)
    orphans = [m["name"] for p, m in files.items() if p not in reachable]
    dangling = _dangling(files, root, bn_index)
    dups = _duplicates(files)

    return {
        "root": str(root),
        "total": len(files),
        "reachable": len(reachable),
        "reach_pct": round(len(reachable) / max(len(files), 1) * 100, 1),
        "orphans": orphans,
        "orphan_paths": [p for p in files if p not in reachable],
        "dangling": dangling,
        "duplicates": dups,
        "files": files,
    }


def _reachability(files, entry_points):
    by_name = defaultdict(list)
    for p, m in files.items():
        by_name[m["name"].lower()].append(p)

    reachable, hops, queue = set(), {}, []
    for entry in entry_points:
        for p in by_name.get(entry.lower(), []):
            if p not in reachable:
                reachable.add(p); hops[p] = 0; queue.append(p)

    while queue:
        cur = queue.pop(0)
        m = files[cur]
        # follow markdown/code refs and wikilinks alike
        targets = [os.path.basename(x) for x in m["links"]]
        targets += [w if w.endswith(".md") else w + ".md" for w in m["wikis"]]
        for bn in targets:
            for tgt in by_name.get(bn.lower(), []):
                if tgt not in reachable:
                    reachable.add(tgt); hops[tgt] = hops[cur] + 1; queue.append(tgt)
    return reachable, hops


def _dangling(files, root, bn_index):
    out, seen = [], set()
    for p, m in files.items():
        src_dir = Path(p).parent
        for raw in m["links"]:
            target = _clean_target(raw)
            if not target:
                continue
            expanded = os.path.expanduser(target)
            bn = os.path.basename(target).lower()
            found = False
            if os.path.isabs(expanded):
                found = os.path.exists(expanded)
                if not found and not expanded.startswith(str(root)):
                    continue  # external absolute path: not our concern
            else:
                for base in (src_dir, root):
                    if (base / target).resolve().exists():
                        found = True
                        break
            if not found and bn in bn_index:
                found = True
            if not found:
                key = (m["name"], bn)
                if key in seen:
                    continue
                seen.add(key)
                out.append({"source": m["name"], "missing": os.path.basename(target)})
    return out


def _duplicates(files):
    by_name = defaultdict(list)
    for p, m in files.items():
        by_name[m["name"]].append(p)
    return {n: ps for n, ps in by_name.items() if len(ps) > 1}


if __name__ == "__main__":
    import argparse
    import json
    ap = argparse.ArgumentParser(description="Scan a Markdown KB for orphans/dangling/dupes")
    ap.add_argument("root")
    ap.add_argument("--entry", nargs="*", default=["MEMORY.md", "README.md"])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = scan(a.root, entry_points=a.entry)
    if a.json:
        print(json.dumps({k: v for k, v in r.items() if k != "files"},
                         ensure_ascii=False, indent=2))
    else:
        print(f"{r['total']} notes | reachable {r['reachable']} ({r['reach_pct']}%) | "
              f"orphans {len(r['orphans'])} | dangling {len(r['dangling'])} | "
              f"dup-names {len(r['duplicates'])}")
        for d in r["dangling"][:20]:
            print(f"  dangling: {d['source']} -> {d['missing']}")
        for o in r["orphans"][:20]:
            print(f"  orphan:   {o}")
