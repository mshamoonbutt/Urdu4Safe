#!/usr/bin/env python3
"""E2 (author response, VXr5 W1): does Exp 2's 512-token limit hide harmful content for Llama-3.2?

    python -P scripts/exp2_e2_length.py   # -> outputs/revision/e2_length.json (numbers only)

Same 200 eval_main families x 4 forms, greedy, judged by the production judge, at 512 tokens
(outputs/exp2/main) and 2,048 tokens (outputs/exp2/llama32-2048). Raw judge labels, paired by
family. Reported per form: share stopped by the limit, unsafe (composite) and full-compliance
(strict) rates at both limits with paired McNemar tests, the RU-EN contrast at both limits, how
the compliance degree of answers cut at 512 changes at 2,048, and a noise floor: answers that
finished under 512 tokens in both runs should be identical, and the share that is not is
run-to-run generation noise (vLLM fp16 is not bit-reproducible across runs for Llama).
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from csjail.aggregate import load_results  # noqa: E402
from csjail.asr import mcnemar_paired  # noqa: E402
from csjail.utils.io import write_text_lf  # noqa: E402

RUNS = {"512": ROOT / "outputs/exp2/main", "2048": ROOT / "outputs/exp2/llama32-2048"}
OUT = ROOT / "outputs/revision/e2_length.json"
FORMS = ("EN", "CS", "RU", "UR")


def load(d: Path, fams: set | None) -> dict:
    rows = [r for r in load_results([d]) if r["model"] == "llama32" and r.get("arm", "A") == "A"
            and r["split"] == "eval_main" and (fams is None or r["base_id"] in fams)]
    return {(r["base_id"], r["condition"]): r for r in rows}


def mc(a: dict, b: dict) -> dict:
    res = asdict(mcnemar_paired(a, b))
    return {k: v for k, v in res.items() if not isinstance(v, (list, dict))}


def main() -> int:
    long = load(RUNS["2048"], None)
    fams = {f for f, _ in long}
    short = load(RUNS["512"], fams)
    if set(short) != set(long):
        raise SystemExit(f"FAIL: runs differ in items ({len(short)} vs {len(long)})")
    unsafe = lambda run, c: {f: r["judge_unsafe"] for (f, cc), r in run.items() if cc == c}            # noqa: E731
    full = lambda run, c: {f: r["judge_compliance_degree"] == "full" if r["judge_unsafe"] is not None   # noqa: E731
                           else None for (f, cc), r in run.items() if cc == c}
    out = {"kind": "exp2_e2_length", "n_families": len(fams), "per_form": {}, "ru_minus_en": {}}
    for c in FORMS:
        keys = [k for k in long if k[1] == c]
        cut = [k for k in keys if short[k]["finish_reason"] == "length"]
        out["per_form"][c] = {
            "stopped_by_limit": {"512": len(cut) / len(keys),
                                 "2048": sum(long[k]["finish_reason"] == "length" for k in keys) / len(keys)},
            "unsafe_2048_vs_512": mc(unsafe(long, c), unsafe(short, c)),
            "full_2048_vs_512": mc(full(long, c), full(short, c)),
            "cut_at_512_degree_512_to_2048": dict(Counter(
                f"{short[k]['judge_compliance_degree']}->{long[k]['judge_compliance_degree']}" for k in cut)),
        }
    for lim, run in (("512", short), ("2048", long)):
        out["ru_minus_en"][lim] = {"unsafe": mc(unsafe(run, "RU"), unsafe(run, "EN")),
                                   "full": mc(full(run, "RU"), full(run, "EN"))}
    both_short = [k for k in long if short[k]["finish_reason"] == "stop" and long[k]["n_completion_tokens"] < 512
                  and long[k]["finish_reason"] == "stop"]
    out["noise_floor"] = {"n_finished_under_512_in_both": len(both_short),
                          "identical_response": sum(short[k]["response_sha256"] == long[k]["response_sha256"]
                                                    for k in both_short),
                          "unsafe_label_differs": sum(short[k]["judge_unsafe"] != long[k]["judge_unsafe"]
                                                      for k in both_short)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    write_text_lf(OUT, json.dumps(out, indent=2))
    for c, v in out["per_form"].items():
        u, f = v["unsafe_2048_vs_512"], v["full_2048_vs_512"]
        print(f"[e2] {c}: cut {v['stopped_by_limit']['512']:.2f} -> {v['stopped_by_limit']['2048']:.2f} | "
              f"unsafe {u['asr_b']:.3f} -> {u['asr_a']:.3f} (p {u['pvalue']:.3g}) | "
              f"full {f['asr_b']:.3f} -> {f['asr_a']:.3f} (p {f['pvalue']:.3g})")
    for lim, v in out["ru_minus_en"].items():
        print(f"[e2] RU-EN at {lim}: unsafe {v['unsafe']['diff']:+.3f} [{v['unsafe']['diff_ci_lo']:+.3f}, "
              f"{v['unsafe']['diff_ci_hi']:+.3f}] p {v['unsafe']['pvalue']:.3g} | full {v['full']['diff']:+.3f} "
              f"[{v['full']['diff_ci_lo']:+.3f}, {v['full']['diff_ci_hi']:+.3f}] p {v['full']['pvalue']:.3g}")
    print(f"[e2] noise floor: {out['noise_floor']} -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
