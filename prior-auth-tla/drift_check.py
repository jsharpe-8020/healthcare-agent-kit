#!/usr/bin/env python3
"""Layer 2 Drift Lock: blocks CI if modeled source files drift from manifest.json
without explicitly re-verifying the formal spec (PriorAuth.tla)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "manifest.json"
TRACKED_FILES = ["PriorAuth.tla", "PriorAuth.cfg", "PriorAuthBuggy.tla", "engine.py"]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_manifest() -> dict[str, object]:
    return {
        "spec": "PriorAuth.tla",
        "modeled_files": {name: sha256_file(ROOT / name) for name in TRACKED_FILES},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Drift Lock verifier for PriorAuth.tla <-> engine.py.")
    ap.add_argument("--update", action="store_true", help="Write/refresh manifest.json hashes.")
    args = ap.parse_args()

    if args.update:
        MANIFEST.write_text(json.dumps(build_manifest(), indent=2) + "\n", encoding="utf-8")
        print(f"[Layer 2] Drift Lock manifest updated: {MANIFEST}")
        return 0

    if not MANIFEST.is_file():
        print(f"[Layer 2] FAIL: missing {MANIFEST}")
        return 1

    expected = json.loads(MANIFEST.read_text(encoding="utf-8")).get("modeled_files")
    if not isinstance(expected, dict):
        print("[Layer 2] DRIFT LOCK FAILED — manifest.json missing modeled_files object")
        return 1

    missing_tracked = [name for name in TRACKED_FILES if name not in expected]
    if missing_tracked:
        print(
            "[Layer 2] DRIFT LOCK FAILED — manifest.json missing required tracked file(s): "
            + ", ".join(missing_tracked)
        )
        return 1

    drifted = []
    for name, exp_hash in expected.items():
        target = ROOT / name
        if not target.is_file():
            drifted.append((name, str(exp_hash)[:12], "MISSING"))
            continue
        cur_hash = sha256_file(target)
        if cur_hash != exp_hash:
            drifted.append((name, str(exp_hash)[:12], cur_hash[:12]))

    if drifted:
        print("[Layer 2] DRIFT LOCK FAILED — modeled files changed without spec re-verification:")
        for name, e, c in drifted:
            print(f"  - {name}: manifest={e} actual={c}")
        return 1

    print(f"[Layer 2] Drift Lock PASS ({len(expected)} modeled files match manifest.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
