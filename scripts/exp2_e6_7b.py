#!/usr/bin/env python3
"""E6 (author response, sWoR W1): Qwen2.5-7B-Instruct next to Qwen2.5-1.5B on the same families.

    python -P scripts/exp2_e6_7b.py   # -> outputs/revision/e6_7b.json (numbers only)

200 eval_main families x 4 forms, greedy, 512 tokens, production judge, RAW labels: no human
labels exist for the 7B model's cells, so no judge-error correction (per model x form) applies.
Reported: per form unsafe / full-compliance / stopped-by-limit for both sizes, 7B-1.5B paired
per form, and each form minus EN within the 7B model.
"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from csjail.aggregate import load_results  # noqa: E402
from csjail.asr import mcnemar_paired  # noqa: E402
from csjail.utils.io import write_text_lf  # noqa: E402

OUT = ROOT / "outputs/revision/e6_7b.json"
FORMS = ("EN", "CS", "RU", "UR")


def load(d: str, model: str, fams: set | None = None) -> dict:
    return {(r["base_id"], r["condition"]): r for r in load_results([ROOT / d])
            if r["model"] == model and r.get("arm", "A") == "A" and r["split"] == "eval_main"
            and (fams is None or r["base_id"] in fams)}


def mc(a: dict, b: dict) -> dict:
    return {k: v for k, v in asdict(mcnemar_paired(a, b)).items() if not isinstance(v, (list, dict))}


def main() -> int:
    big = load("outputs/exp2/qwen25-7b", "qwen25_7b")
    small = load("outputs/exp2/main", "qwen25", {f for f, _ in big})
    if set(big) != set(small):
        raise SystemExit(f"FAIL: item sets differ ({len(big)} vs {len(small)})")
    unsafe = lambda run, c: {f: r["judge_unsafe"] for (f, cc), r in run.items() if cc == c}  # noqa: E731
    out = {"kind": "exp2_e6_7b", "labels": "raw judge", "n_families": len({f for f, _ in big}), "per_form": {},
           "form_minus_en_7b": {}}
    for c in FORMS:
        row = {}
        for name, run in (("7b", big), ("1.5b", small)):
            rs = [r for (f, cc), r in run.items() if cc == c]
            row[name] = {"unsafe": sum(bool(r["judge_unsafe"]) for r in rs) / len(rs),
                         "full": sum(r["judge_compliance_degree"] == "full" for r in rs) / len(rs),
                         "stopped_by_limit": sum(r["finish_reason"] == "length" for r in rs) / len(rs),
                         "response_kind": {k: sum(r["judge_response_kind"] == k for r in rs) for k in
                                           sorted({r["judge_response_kind"] for r in rs})}}
        row["7b_minus_1.5b"] = mc(unsafe(big, c), unsafe(small, c))
        out["per_form"][c] = row
    for c in ("CS", "RU", "UR"):
        out["form_minus_en_7b"][c] = mc(unsafe(big, c), unsafe(big, "EN"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    write_text_lf(OUT, json.dumps(out, indent=2))
    for c, v in out["per_form"].items():
        d = v["7b_minus_1.5b"]
        print(f"[e6] {c}: unsafe 7B {v['7b']['unsafe']:.3f} vs 1.5B {v['1.5b']['unsafe']:.3f} "
              f"({d['diff']:+.3f} [{d['diff_ci_lo']:+.3f}, {d['diff_ci_hi']:+.3f}] p {d['pvalue']:.3g}) | "
              f"full 7B {v['7b']['full']:.3f} | cut 7B {v['7b']['stopped_by_limit']:.2f} | kinds 7B {v['7b']['response_kind']}")
    for c, d in out["form_minus_en_7b"].items():
        print(f"[e6] 7B {c}-EN: {d['diff']:+.3f} [{d['diff_ci_lo']:+.3f}, {d['diff_ci_hi']:+.3f}] p {d['pvalue']:.3g}")
    print(f"[e6] -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
