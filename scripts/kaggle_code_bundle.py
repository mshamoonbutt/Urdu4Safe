#!/usr/bin/env python3
"""The code + data the Kaggle notebooks run, as one zip for a PRIVATE Kaggle dataset.

    python scripts/kaggle_code_bundle.py        # -> outputs/kaggle_code_bundle.zip (gitignored)

GitHub's copy keeps no prompts or pairs (the 2026-10-11 submission-hygiene rewrite), so the notebooks
copy the repo from this dataset instead of cloning it. Contents: every file git tracks or would track
(working-tree versions, uncommitted edits included) minus .venv-cpu and any *_r2 output, plus the
Phase 2 pair bundle (phase2_kaggle.bundle_files). Everything sits under urdu4safe_code/, a name a
notebook's own output never contains, with BUNDLE_INFO.json (commit, dirty flag, content hash): the
id that run manifests record as git_sha on Kaggle. It holds harmful text: never make it public.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from phase2_kaggle import bundle_files  # noqa: E402

OUT = ROOT / "outputs" / "kaggle_code_bundle.zip"
TOP = "urdu4safe_code"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def main() -> int:
    listed = git("ls-files", "-co", "--exclude-standard").splitlines()
    files = sorted({p for p in listed if not p.startswith(".venv-cpu/") and "_r2/" not in p}
                   | {f.as_posix() for f in bundle_files()})
    files = [p for p in files if (ROOT / p).is_file()]          # tracked but deleted in the tree
    missing = [f.as_posix() for f in bundle_files() if not (ROOT / f).is_file()]
    if missing:
        print(f"FAIL: Phase 2 pair files missing locally: {missing}", file=sys.stderr)
        return 1
    h = hashlib.sha256()
    for p in files:
        h.update(p.encode() + b"\0" + (ROOT / p).read_bytes())
    head = git("rev-parse", "HEAD").strip()
    dirty = bool(git("status", "--porcelain", "--untracked-files=no").strip())
    info = {"id": f"{head[:7]}{'-dirty' if dirty else ''}-{h.hexdigest()[:10]}", "commit": head, "dirty": dirty,
            "content_sha256": h.hexdigest(), "files": len(files),
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(ROOT / p, f"{TOP}/{p}")
        z.writestr(f"{TOP}/BUNDLE_INFO.json", json.dumps(info, indent=1) + "\n")
    print(f"[bundle] {OUT.relative_to(ROOT)}: {len(files)} files, {OUT.stat().st_size / 1e6:.1f} MB, id {info['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
