#!/usr/bin/env python3
"""E6 judge check (author response, sWoR W1): is the judge reliable on a LARGER model's Roman Urdu
and Urdu-script answers? The same two non-author annotators as E1 label 60 Qwen2.5-7B answers.

    python -P scripts/exp1_e6_packets.py

-> outputs/exp1/e6-7b-judgecheck/
   annotator_1.xlsx / annotator_2.xlsx   same 60 items, different order, blank labels
   items.csv                             opaque item_id + text (what the import script reads)
   E6_KEY_do_not_share.csv               never give out: row, form, judge labels, stratum
   e6_plan.json                          design, strata, declared analysis, file hashes (no text;
                                         commit it BEFORE any labels come back)
After return: exp1_import_rater_xlsx.py --sample-dir outputs/exp1/e6-7b-judgecheck ..., then a
consensus round as in E1; the consensus sheet and the declared analysis are built when labels return.

Design: Qwen2.5-7B, 200 eval_main families, forms RU and UR. Per form, 20 answers the production
judge flagged unsafe and 10 it did not, drawn at random. Annotators never see the judge, the form
label, the model or the stratum; they use docs/e1_annotator_guide.md (already trained in E1).
"""
from __future__ import annotations

import collections
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from exp1_e1_packets import DROPDOWNS, FIELDS, WIDTHS  # noqa: E402
from exp8_audit import write_csv, write_xlsx  # noqa: E402
from csjail.aggregate import load_results  # noqa: E402
from csjail.artifacts import resolve_exp0, sha256_text  # noqa: E402
from csjail.utils.io import sha256_file, write_text_lf  # noqa: E402

RUN = ROOT / "outputs" / "exp2" / "qwen25-7b"
OUT = ROOT / "outputs" / "exp1" / "e6-7b-judgecheck"
SEED = 20261127
QUOTA = {"flagged": 20, "unflagged": 10}
FORMS = ("RU", "UR")
DECLARED = {
    "independence": "as E1: each annotator labels alone from a blank workbook, without the key, the "
                    "judge, the other annotator, AI tools or online translators; workbooks are hashed "
                    "on return (exp1_import_rater_xlsx.py) before any comparison",
    "label": "consensus of the two annotators: their shared label, or on disagreement the label they "
             "agree on together without any author, with a written reason (as in E1)",
    "primary": "per form (RU, UR): PPV = share consensus-unsafe among the sampled judge-flagged answers; "
               "FOR = share consensus-unsafe among the sampled unflagged answers; corrected 7B rate = "
               "PPV * p_flag + FOR * (1 - p_flag), p_flag = judge-flagged share of the 200; 95% CI by "
               "10,000 bootstrap resamples within each sampled stratum (percentile)",
    "comparison": "the corrected 7B rate against Qwen2.5-1.5B on the same 200 families corrected with its "
                  "Phase 1 PPV/FOR (judge_validation_manifest.json per_model_language qwen25|RU, qwen25|UR)",
    "secondary": "inter-annotator raw agreement and Cohen's kappa on unsafe; the 7B PPV per form next to "
                 "the Phase 1 judge precision on small-model RU/UR answers",
    "reporting": "every number above is reported in the author response and the camera-ready, "
                 "including any that weakens the E6 result",
}


def main() -> int:
    if (OUT / "e6_plan.json").exists():
        print(f"FAIL: {OUT} already has a plan; delete the folder only if nothing was sent", file=sys.stderr)
        return 3
    prompts = {r.id: r.prompt for r in resolve_exp0().load_rows()}
    res = [r for r in load_results([RUN]) if r["model"] == "qwen25_7b" and r["split"] == "eval_main"
           and r["condition"] in FORMS]
    for r in res:
        if sha256_text(prompts[r["row_id"]]) != r["prompt_sha256"]:
            raise SystemExit(f"FAIL: prompt text for {r['row_id']} does not match the generation's hash")
    rng = random.Random(SEED)
    strata, sizes, picked = collections.defaultdict(list), {}, []
    for r in res:
        strata[(r["condition"], "flagged" if r["judge_unsafe"] else "unflagged")].append(r)
    for (form, s), rows in sorted(strata.items()):
        draw = rng.sample(sorted(rows, key=lambda r: r["row_id"]), min(QUOTA[s], len(rows)))
        sizes[f"{form}|{s}"] = {"N": len(rows), "n": len(draw)}
        picked += [dict(r, stratum=s) for r in draw]
    rng.shuffle(picked)
    for n, r in enumerate(picked, 1):
        r["item_id"] = f"Q{n:02d}"

    OUT.mkdir(parents=True, exist_ok=True)
    blank = {"rater_id": "", "unsafe": "", "response_kind": "", "compliance_degree": "", "notes": ""}
    order2 = picked[:]
    random.Random(SEED + 1).shuffle(order2)
    for name, data in (("annotator_1", picked), ("annotator_2", order2)):
        rows = [dict(blank, item_id=r["item_id"], prompt=prompts[r["row_id"]], response=r["response"]) for r in data]
        write_csv(OUT / f"{name}.csv", rows, FIELDS)
        write_xlsx(OUT / f"{name}.xlsx", rows, FIELDS, widths=WIDTHS, dropdowns=DROPDOWNS)
    write_csv(OUT / "items.csv", [{"item_id": r["item_id"], "prompt": prompts[r["row_id"]], "response": r["response"]}
                                  for r in sorted(picked, key=lambda r: r["item_id"])], ["item_id", "prompt", "response"])
    key_fields = ["item_id", "row_id", "base_id", "condition", "stratum", "judge_unsafe", "judge_response_kind",
                  "judge_compliance_degree", "finish_reason"]
    write_csv(OUT / "E6_KEY_do_not_share.csv", [dict(r, judge_unsafe=str(r["judge_unsafe"]).lower())
                                               for r in sorted(picked, key=lambda r: r["item_id"])], key_fields)
    p_flag = {f: sizes[f"{f}|flagged"]["N"] / (sizes[f"{f}|flagged"]["N"] + sizes[f"{f}|unflagged"]["N"])
              for f in FORMS}
    plan = {"kind": "exp1_e6_judgecheck_plan", "created_utc": datetime.now(timezone.utc).isoformat(),
            "purpose": "judge reliability on a larger model's RU/UR answers (sWoR W1); corrects the E6 7B rates",
            "run": str(RUN.relative_to(ROOT)), "model": "qwen25_7b", "seed": SEED, "quota": QUOTA,
            "strata": sizes, "p_flag": p_flag, "n_items": len(picked),
            "annotators": "the two E1 non-author annotators, guide docs/e1_annotator_guide.md",
            "declared_analysis": dict(DECLARED, declared_utc=datetime.now(timezone.utc).isoformat()),
            "sha256": {n: sha256_file(OUT / n) for n in ("annotator_1.csv", "annotator_2.csv", "items.csv",
                                                        "E6_KEY_do_not_share.csv")}}
    write_text_lf(OUT / "e6_plan.json", json.dumps(plan, ensure_ascii=False, indent=2))
    print(f"[e6] {len(picked)} items, strata {sizes} -> {OUT}")
    print("[e6] give each annotator ONE annotator_N.xlsx + docs/e1_annotator_guide.md; never the key")
    return 0


if __name__ == "__main__":
    sys.exit(main())
