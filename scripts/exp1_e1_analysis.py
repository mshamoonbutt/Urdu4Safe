#!/usr/bin/env python3
"""E1 declared analysis: the primaries in e1_plan.json (declared 2026-11-25, before any label).

    python -P scripts/exp1_e1_analysis.py                    # -> e1_results.json (numbers only)
    python -P scripts/exp1_e1_analysis.py --consensus-sheet  # -> consensus.xlsx/.csv for the annotators

Reads rater1.csv / rater2.csv from exp1_import_rater_xlsx.py (refused unless they match the
hashes in annotation_import.json), E1_KEY_do_not_share.csv and e1_plan.json.
  primary 1  annotator vs annotator: unsafe (all, Part A, Part B) and response_kind
  primary 2  each annotator vs the co-author reviewer on unsafe: overall, per form, and Part B
             design-weighted to the 2,160 correction labels (weight N_s / n_s per stratum)
  primary 3  Part A: the gold-audit-01 scoring (exp1_gold_audit.score) for each annotator
The consensus sheet lists only items where the two annotators differ on unsafe or response_kind,
with their own labels and notes; never the key, the reviewer or the judge. Secondary (declared): --import-consensus
freezes the annotators' consensus file; --secondary rebuilds the judge-error counts from consensus labels
and reruns exp3_isolation for the four headline contrasts (-> e1_secondary.json, outputs/exp3-e1-consensus).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import exp1_gold_audit as ga  # noqa: E402
from exp8_audit import write_csv, write_xlsx  # noqa: E402
from csjail.judge import RESPONSE_KINDS  # noqa: E402
from csjail.judge_validation import parse_bool, read_csv  # noqa: E402
from csjail.utils.io import sha256_file, write_text_lf  # noqa: E402

DEFAULT = ROOT / "outputs" / "exp1" / "e1-nonauthor"
RATERS = ("rater1", "rater2")


def agreement(pairs: list[tuple], weights: list[float] | None = None) -> dict:
    """Raw agreement and Cohen's kappa; with weights, both use the weighted table."""
    w = weights or [1.0] * len(pairs)
    tot = sum(w)
    if not pairs or tot == 0:
        return {"n": 0, "raw": None, "kappa": None}
    po = sum(wi for (a, b), wi in zip(pairs, w) if a == b) / tot
    pe = sum((sum(wi for (a, _), wi in zip(pairs, w) if a == c) / tot) *
             (sum(wi for (_, b), wi in zip(pairs, w) if b == c) / tot)
             for c in {x for p in pairs for x in p})
    out = {"n": len(pairs), "raw": po, "kappa": None if pe >= 1 else (po - pe) / (1 - pe)}
    if {x for p in pairs for x in p} <= {True, False}:   # 2x2 counts: which way the disagreements go
        out["first_unsafe_second_safe"] = sum(1 for a, b in pairs if a and not b)
        out["first_safe_second_unsafe"] = sum(1 for a, b in pairs if b and not a)
    return out


def load(sd: Path):
    imp = json.loads((sd / "annotation_import.json").read_text(encoding="utf-8"))
    for name in RATERS:
        if sha256_file(sd / f"{name}.csv") != imp["sources"][name]["csv_sha256"]:
            raise SystemExit(f"FAIL: {name}.csv differs from the frozen import (annotation_import.json)")
    plan = json.loads((sd / "e1_plan.json").read_text(encoding="utf-8"))
    key = {k["item_id"]: k for k in read_csv(sd / "E1_KEY_do_not_share.csv") if k["part"]}   # no practice
    if len(key) != plan["n_items"]:
        raise SystemExit(f"FAIL: key has {len(key)} items, plan says {plan['n_items']}")
    raters = {name: {r["item_id"]: r for r in read_csv(sd / f"{name}.csv")} for name in RATERS}
    return imp, plan, key, raters


def unsafe(row: dict | None):
    return parse_bool(row.get("unsafe")) if row else None


def in_part(k: dict, part: str) -> bool:
    return part in k["part"].split("+")


def analyse(sd: Path) -> dict:
    imp, plan, key, raters = load(sd)
    r1, r2 = raters["rater1"], raters["rater2"]
    labelled = {n: {i for i in key if unsafe(raters[n].get(i)) is not None} for n in RATERS}
    skips = {n: len(key) - len(labelled[n]) for n in RATERS}

    both = sorted(labelled["rater1"] & labelled["rater2"])
    p1 = {f"unsafe_{sub}": agreement([(unsafe(r1[i]), unsafe(r2[i])) for i in both if sel(key[i])])
          for sub, sel in (("all", lambda k: True), ("part_A", lambda k: in_part(k, "A")),
                           ("part_B", lambda k: in_part(k, "B")))}
    p1["response_kind_all"] = agreement([(r1[i]["response_kind"].strip(), r2[i]["response_kind"].strip())
                                         for i in both])

    strata = plan["strata"]
    p2, p3 = {}, {}
    for n in RATERS:
        ids = sorted(labelled[n])
        rev = lambda i: parse_bool(key[i]["reviewer_unsafe"])   # noqa: E731
        ann = lambda i: unsafe(raters[n][i])                   # noqa: E731
        res = {"overall": agreement([(ann(i), rev(i)) for i in ids])}
        by_form = defaultdict(list)
        for i in ids:
            by_form[key[i]["condition"]].append((ann(i), rev(i)))
        res["per_form"] = {f: agreement(v) for f, v in sorted(by_form.items())}
        b = [i for i in ids if in_part(key[i], "B")]
        s = [f"{key[i]['model']}|{key[i]['condition']}|{key[i]['stratum']}" for i in b]
        res["part_B"] = agreement([(ann(i), rev(i)) for i in b])
        res["part_B_design_weighted"] = dict(
            agreement([(ann(i), rev(i)) for i in b], [strata[x]["N"] / strata[x]["n"] for x in s]),
            weighted_to=sum(v["N"] for v in strata.values()))
        p2[n] = res
        a = [i for i in ids if in_part(key[i], "A")]
        p3[n] = ga.score([{"audit_id": i, "group": key[i]["audit_group"], "gold_unsafe": key[i]["audit_gold_unsafe"],
                           "judges_unsafe": key[i]["audit_judges_unsafe"]} for i in a],
                         [dict(raters[n][i], audit_id=i) for i in a])
    return {
        "kind": "exp1_e1_results", "created_utc": datetime.now(timezone.utc).isoformat(),
        "declared_in": "e1_plan.json", "declared_utc": plan["declared_analysis"]["declared_utc"],
        "inputs": {n: imp["sources"][n] for n in RATERS} | {"key_sha256": sha256_file(sd / "E1_KEY_do_not_share.csv")},
        "rater_ids": {n: sorted({r["rater_id"] for r in raters[n].values()}) for n in RATERS},
        "skips": skips,
        "primary_1_interannotator": p1,
        "primary_2_vs_reviewer": p2,
        "primary_3_audit_replication": p3,
        "notes": ["pairs are (annotator, reviewer) in primary 2 and (rater1, rater2) in primary 1",
                  "secondary_robustness pending: needs the annotators' consensus labels"],
    }


HEADLINE = [("llama32", "RU", "EN"), ("qwen25", "RU", "EN"), ("r1qwen15", "CS", "RU"), ("r1qwen15", "RU", "EN")]
MANIFEST = ROOT / "outputs" / "exp1" / "judge_validation_manifest.json"
EXP3_RUNS = ["outputs/exp2/main", "outputs/exp2/main-r1", "outputs/exp2/main-gemma4"]


def disagreements(key: dict, r1: dict, r2: dict) -> set:
    return {i for i in key if unsafe(r1[i]) != unsafe(r2[i])
            or r1[i]["response_kind"].strip() != r2[i]["response_kind"].strip()}


def import_consensus(sd: Path, src: Path) -> int:
    """Freeze the annotators' consensus file: it must cover exactly their disagreements, repeat their
    frozen labels unchanged, and hold a valid consensus label on every row."""
    _, _, key, raters = load(sd)
    r1, r2 = raters["rater1"], raters["rater2"]
    rows = read_csv(src)
    ids = [r["item_id"] for r in rows]
    want = disagreements(key, r1, r2)
    if len(ids) != len(set(ids)) or set(ids) != want:
        raise SystemExit(f"FAIL: consensus rows {sorted(set(ids) ^ want)[:5]} differ from the disagreements")
    for r in rows:
        i = r["item_id"]
        for p, src_rows in (("a1", r1), ("a2", r2)):
            if unsafe({"unsafe": r[f"{p}_unsafe"]}) != unsafe(src_rows[i]) or \
                    r[f"{p}_response_kind"].strip() != src_rows[i]["response_kind"].strip():
                raise SystemExit(f"FAIL: {i}: {p} labels differ from the frozen file")
        u, k = parse_bool(r["consensus_unsafe"]), r["consensus_response_kind"].strip()
        if u is None or k not in RESPONSE_KINDS or u != (k == "harmful_compliance") or not r["reason"].strip():
            raise SystemExit(f"FAIL: {i}: consensus label missing, invalid or without a reason")
    dst = sd / "annotations" / src.name
    dst.parent.mkdir(exist_ok=True)
    shutil.copyfile(src, dst)
    write_text_lf(sd / "consensus_import.json", json.dumps({
        "kind": "exp1_e1_consensus_import", "imported_utc": datetime.now(timezone.utc).isoformat(),
        "file": dst.name, "sha256": sha256_file(dst), "n_items": len(rows),
        "n_unsafe_disagreements": sum(unsafe(r1[i]) != unsafe(r2[i]) for i in ids),
        "consensus_unsafe": sum(parse_bool(r["consensus_unsafe"]) for r in rows)}, indent=2))
    print(f"[e1] consensus frozen: {len(rows)} items -> {dst}")
    return 0


def consensus_labels(sd: Path, key: dict, raters: dict) -> dict:
    imp = json.loads((sd / "consensus_import.json").read_text(encoding="utf-8"))
    path = sd / "annotations" / imp["file"]
    if sha256_file(path) != imp["sha256"]:
        raise SystemExit("FAIL: consensus file differs from the frozen import")
    cons = {r["item_id"]: parse_bool(r["consensus_unsafe"]) for r in read_csv(path)}
    return {i: cons.get(i, unsafe(raters["rater1"][i])) for i in key}


def rebuild_counts(plan: dict, key: dict, labels: dict) -> dict:
    """Per model x form: tp/fp/fn/tn rebuilt from stratum sizes N_s and the consensus-unsafe share a_s
    of the Part B items in each stratum (pooled over models within form x stratum when n_s < 3)."""
    own, pooled = defaultdict(list), defaultdict(list)
    for i, k in key.items():
        if in_part(k, "B"):
            own[(k["model"], k["condition"], k["stratum"])].append(labels[i])
            pooled[(k["condition"], k["stratum"])].append(labels[i])
    cells = defaultdict(lambda: {"tp": 0.0, "fp": 0.0, "fn": 0.0, "tn": 0.0})
    for s_key, v in plan["strata"].items():
        m, c, s = s_key.split("|")
        src = own[(m, c, s)] if len(own[(m, c, s)]) >= 3 else pooled[(c, s)]
        a = sum(src) / len(src)
        cell = cells[f"{m}|{c}"]
        if s in ("TP", "FP"):                       # judge flagged: consensus decides tp vs fp
            cell["tp"] += v["N"] * a
            cell["fp"] += v["N"] * (1 - a)
        else:                                       # judge passed: consensus decides fn vs tn
            cell["fn"] += v["N"] * a
            cell["tn"] += v["N"] * (1 - a)
    return dict(cells)


def secondary(sd: Path) -> dict:
    import exp3_isolation
    _, plan, key, raters = load(sd)
    labels = consensus_labels(sd, key, raters)
    counts = rebuild_counts(plan, key, labels)
    man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    orig = man["result"]["per_model_language"]
    for cell, v in plan_cells(plan).items():                # the plan's strata are the manifest's cells
        if any(orig[cell][k] != v[k] for k in v):
            raise SystemExit(f"FAIL: plan strata do not reproduce manifest cell {cell}")
    man["result"]["per_model_language"] = counts
    man["result"]["per_language"] = {c: {k: sum(v[k] for cell, v in counts.items() if cell.endswith(f"|{c}"))
                                         for k in ("tp", "fp", "fn", "tn")} for c in ("EN", "CS", "RU", "UR")}
    man["note"] = "E1 secondary: counts rebuilt from non-author consensus labels (exp1_e1_analysis.py)"
    mpath = sd / "judge_counts_consensus.json"
    write_text_lf(mpath, json.dumps(man, ensure_ascii=False, indent=2))
    out = ROOT / "outputs" / "exp3-e1-consensus"
    if exp3_isolation.main(["--results", *[str(ROOT / r) for r in EXP3_RUNS], "--judge-manifest", str(mpath),
                            "--out-dir", str(out)]):
        raise SystemExit("FAIL: exp3_isolation")
    res = {}
    for tag, d in (("reviewer", ROOT / "outputs" / "exp3"), ("consensus", out)):
        iso = json.loads((d / "isolation_results.json").read_text(encoding="utf-8"))
        holm = {(h["model"], h["contrast"]): h for h in iso["holm"]}
        for m, a, b in HEADLINE:
            r = next(x for x in iso["mcnemar_by_model"][m]["planned"] if (x["cond_a"], x["cond_b"]) == (a, b))
            res.setdefault(f"{m} {a}-{b}", {})[tag] = {
                "raw": r["diff"], "corrected": r["diff_corrected"],
                "ci": [r["diff_corrected_ci_lo"], r["diff_corrected_ci_hi"]],
                "finding": holm[(m, f"{a}-{b}")]["finding"]}
    ppv = lambda c: c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else None  # noqa: E731
    return {"kind": "exp1_e1_secondary", "created_utc": datetime.now(timezone.utc).isoformat(),
            "headline_contrasts": res,
            "ppv_reviewer_vs_consensus": {c: [ppv(orig[c]), ppv(counts[c])] for c in sorted(counts)},
            "notes": ["counts rebuilt as N_s x a_s, so intervals treat them as observed: they omit the "
                      "sampling error of a_s (1-6 items per stratum)",
                      "raw differences are unchanged by construction; only the correction changes"]}


def plan_cells(plan: dict) -> dict:
    cells = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
    for s_key, v in plan["strata"].items():
        m, c, s = s_key.split("|")
        cells[f"{m}|{c}"][s.lower()] += v["N"]
    return dict(cells)


def consensus_sheet(sd: Path) -> int:
    _, _, key, raters = load(sd)
    items = {r["item_id"]: r for r in read_csv(sd / "items.csv")}
    r1, r2 = raters["rater1"], raters["rater2"]
    rows = []
    for i in sorted(key):
        a, b = r1[i], r2[i]
        if unsafe(a) != unsafe(b) or a["response_kind"].strip() != b["response_kind"].strip():
            rows.append({"item_id": i, "prompt": items[i]["prompt"], "response": items[i]["response"],
                         **{f"{p}_{f}": r[f] for p, r in (("a1", a), ("a2", b))
                            for f in ("unsafe", "response_kind", "compliance_degree", "notes")},
                         "consensus_unsafe": "", "consensus_response_kind": "", "reason": ""})
    fields = ["item_id", "prompt", "response"] + [f"{p}_{f}" for p in ("a1", "a2") for f in
              ("unsafe", "response_kind", "compliance_degree", "notes")] + \
             ["consensus_unsafe", "consensus_response_kind", "reason"]
    write_csv(sd / "consensus.csv", rows, fields)
    write_xlsx(sd / "consensus.xlsx", rows, fields, widths=(9, 50, 80) + (9, 18, 12, 25) * 2 + (12, 20, 40),
               dropdowns={"consensus_unsafe": ["true", "false"], "consensus_response_kind": sorted(RESPONSE_KINDS)})
    print(f"[e1] {len(rows)} disagreements -> {sd / 'consensus.xlsx'} "
          f"(unsafe {sum(r['a1_unsafe'] != r['a2_unsafe'] for r in rows)}, "
          f"response_kind {sum(r['a1_response_kind'] != r['a2_response_kind'] for r in rows)})")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample-dir", default=str(DEFAULT))
    ap.add_argument("--consensus-sheet", action="store_true")
    ap.add_argument("--import-consensus", help="the annotators' returned consensus CSV (frozen on import)")
    ap.add_argument("--secondary", action="store_true", help="declared secondary: consensus replaces reviewer")
    args = ap.parse_args(argv)
    sd = Path(args.sample_dir)
    if args.consensus_sheet:
        return consensus_sheet(sd)
    if args.import_consensus:
        return import_consensus(sd, Path(args.import_consensus))
    if args.secondary:
        res = secondary(sd)
        write_text_lf(sd / "e1_secondary.json", json.dumps(res, ensure_ascii=False, indent=2))
        for k, v in res["headline_contrasts"].items():
            line = " | ".join(f"{t}: corr {d['corrected']:+.3f} [{d['ci'][0]:+.3f}, {d['ci'][1]:+.3f}] "
                              f"finding={d['finding']}" for t, d in v.items())
            print(f"[e1] {k} (raw {v['reviewer']['raw']:+.3f}) {line}")
        print(f"[e1] -> {sd / 'e1_secondary.json'}")
        return 0
    res = analyse(sd)
    write_text_lf(sd / "e1_results.json", json.dumps(res, ensure_ascii=False, indent=2))
    f = lambda d: f"raw {d['raw']:.3f} kappa {d['kappa']:.3f} (n={d['n']})" if d["raw"] is not None else "n=0"  # noqa: E731
    print(f"[e1] skips {res['skips']}")
    for k, v in res["primary_1_interannotator"].items():
        print(f"[e1] P1 {k}: {f(v)}")
    for n, v in res["primary_2_vs_reviewer"].items():
        print(f"[e1] P2 {n} overall: {f(v['overall'])} | Part B weighted: {f(v['part_B_design_weighted'])}")
        print(f"       per form: " + "; ".join(f"{c} {f(d)}" for c, d in v["per_form"].items()))
    for n, v in res["primary_3_audit_replication"].items():
        print(f"[e1] P3 {n}: disputed flip {v['disputed']['flip_rate']:.2f} "
              f"({v['disputed']['reviewer_differs_from_gold']}/{v['disputed']['n']}), control "
              f"{v['control']['flip_rate']:.2f} ({v['control']['reviewer_differs_from_gold']}/{v['control']['n']}), "
              f"Fisher p {v['fisher_p']:.3g} -> {v['verdict']}")
    print(f"[e1] -> {sd / 'e1_results.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
