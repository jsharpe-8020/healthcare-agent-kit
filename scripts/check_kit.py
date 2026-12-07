#!/usr/bin/env python3
"""Self-contained verification script for healthcare-agent-kit."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent


def check_hcl_files() -> list[str]:
    errs = []
    tf_files = sorted((KIT / "terraform").rglob("*.tf"))
    if len(tf_files) < 6:
        return [f"Expected >= 6 .tf files, found {len(tf_files)}"]
    for tf in tf_files:
        txt = tf.read_text(encoding="utf-8")
        if txt.count("{") != txt.count("}"):
            errs.append(f"{tf}: unbalanced braces")
        if re.search(r"sk-ant-(?:api|admin)[A-Za-z0-9_-]{16,}", txt):
            errs.append(f"{tf}: hardcoded Anthropic key detected")
    s1 = (KIT / "terraform/stage1-workspace/main.tf").read_text(encoding="utf-8")
    s2 = (KIT / "terraform/stage2-agents/main.tf").read_text(encoding="utf-8")
    for needle in (
        "anthropics/anthropic",
        "anthropic_workspace",
        "anthropic_workspace_member",
        "workspace_role",
        "deletion_protection = true",
        "prevent_destroy = true",
    ):
        if needle not in s1:
            errs.append(f"stage1-workspace/main.tf missing {needle}")
    for forbidden in ("ANTHROPIC_ADMIN_API_KEY",):
        if forbidden in s1:
            errs.append(f"stage1-workspace/main.tf uses invalid env var {forbidden}")
    for needle in (
        "anthropics/anthropic",
        "anthropic_beta_environment",
        "anthropic_beta_vault",
        "display_name",
        "anthropic_beta_agent",
        "model = {",
        "system =",
        "deletion_protection = true",
        "prevent_destroy = true",
    ):
        if needle not in s2:
            errs.append(f"stage2-agents/main.tf missing {needle}")
    for forbidden in ("system_prompt", "environment_id"):
        if forbidden in s2:
            errs.append(f"stage2-agents/main.tf uses invalid 0.1.0 schema field {forbidden}")
    return errs


def main() -> int:
    failures = 0

    hcl_errs = check_hcl_files()
    print(f"[1/4] Terraform HCL structure & secret check: {'PASS' if not hcl_errs else 'FAIL'}")
    for e in hcl_errs:
        print(" ", e)
        failures += 1

    r = subprocess.run([sys.executable, str(KIT / "prior-auth-tla/drift_check.py")], capture_output=True, text=True)
    print(f"[2/4] Prior-Auth Drift Lock: {'PASS' if r.returncode == 0 else 'FAIL'} ({r.stdout.strip()})")
    if r.returncode != 0:
        failures += 1

    with tempfile.TemporaryDirectory() as td:
        tmp_tla = Path(td) / "prior-auth-tla"
        shutil.copytree(KIT / "prior-auth-tla", tmp_tla)
        engine_path = tmp_tla / "engine.py"
        engine_path.write_text(engine_path.read_text(encoding="utf-8") + "\n# tamper\n", encoding="utf-8")
        r_neg = subprocess.run([sys.executable, str(tmp_tla / "drift_check.py")], capture_output=True, text=True)
        drift_caught = (r_neg.returncode == 1) and ("DRIFT LOCK FAILED" in r_neg.stdout)

        tmp_empty = Path(td) / "prior-auth-tla-empty"
        shutil.copytree(KIT / "prior-auth-tla", tmp_empty)
        (tmp_empty / "manifest.json").write_text('{"spec": "PriorAuth.tla", "modeled_files": {}}\n', encoding="utf-8")
        r_empty = subprocess.run([sys.executable, str(tmp_empty / "drift_check.py")], capture_output=True, text=True)
        empty_caught = (r_empty.returncode == 1) and ("DRIFT LOCK FAILED" in r_empty.stdout)

        ok_neg = drift_caught and empty_caught
        print(f"[3/4] Prior-Auth Drift Lock negative oracles (tamper + empty manifest): {'PASS (caught)' if ok_neg else 'FAIL'}")
        if not ok_neg:
            failures += 1

    r = subprocess.run([sys.executable, str(KIT / "prior-auth-tla/trace_checker.py")], capture_output=True, text=True)
    print(f"[4/4] Prior-Auth 3-Layer TLA+/SQLite verifier: {'PASS' if r.returncode == 0 else 'FAIL'}")
    for line in r.stdout.strip().splitlines():
        print(" ", line)
    if r.returncode != 0:
        failures += 1

    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
