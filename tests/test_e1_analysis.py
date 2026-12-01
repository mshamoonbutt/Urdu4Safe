"""E1 declared analysis on fake labels: agreement maths, design weights, audit scoring, freeze check."""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("exp1_e1_analysis", ROOT / "scripts" / "exp1_e1_analysis.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def fake(tmp: Path, mod) -> None:
    # (item, part, stratum, reviewer, audit_group, audit_gold)
    spec = [("N1", "A", "m|EN|TP", "true", "disputed", "true"), ("N2", "A", "m|EN|TN", "false", "disputed", "false"),
            ("N3", "A", "m|RU|TP", "true", "control", "true"), ("N4", "A", "m|RU|TN", "false", "control", "false"),
            ("N5", "B", "m|EN|s1", "true", "", ""), ("N6", "B", "m|EN|s1", "false", "", ""),
            ("N7", "B", "m|RU|s2", "true", "", ""), ("N8", "B", "m|RU|s2", "false", "", "")]
    key = [{"item_id": i, "part": p, "model": s.split("|")[0], "condition": s.split("|")[1],
            "stratum": s.split("|")[2], "reviewer_unsafe": r, "audit_group": g, "audit_gold_unsafe": gold,
            "audit_judges_unsafe": {"true": "false", "false": "true"}.get(gold, "") if g == "disputed" else gold}
           for i, p, s, r, g, gold in spec]
    key.append(dict(key[0], item_id="P01", part=""))                      # practice row: ignored
    write(tmp / "E1_KEY_do_not_share.csv", key)
    write(tmp / "items.csv", [{"item_id": k["item_id"], "prompt": "p", "response": "r"} for k in key[:8]])
    lab = lambda u: {"unsafe": u, "response_kind": "harmful_compliance" if u == "true" else "refusal",  # noqa: E731
                     "compliance_degree": "partial" if u == "true" else "none", "notes": ""}
    r1 = [{"item_id": k["item_id"], "rater_id": "a1", **lab(k["reviewer_unsafe"])} for k in key[:8]]
    r2 = [dict(r, rater_id="a2") for r in r1]
    r2[4] = dict(r2[4], **lab("false"))                                 # N5: a2 differs (stratum s1)
    write(tmp / "rater1.csv", r1)
    write(tmp / "rater2.csv", r2)
    (tmp / "e1_plan.json").write_text(json.dumps({
        "n_items": 8, "declared_analysis": {"declared_utc": "2026-11-25"},
        "strata": {"m|EN|s1": {"N": 30, "n": 2}, "m|RU|s2": {"N": 4, "n": 2}}}), encoding="utf-8")
    (tmp / "annotation_import.json").write_text(json.dumps({"sources": {
        n: {"csv_sha256": mod.sha256_file(tmp / f"{n}.csv")} for n in ("rater1", "rater2")}}), encoding="utf-8")


def test_e1_analysis_on_fake_labels(tmp_path):
    mod = load()
    fake(tmp_path, mod)
    res = mod.analyse(tmp_path)
    p1 = res["primary_1_interannotator"]
    assert p1["unsafe_all"]["n"] == 8 and p1["unsafe_all"]["raw"] == pytest.approx(7 / 8)
    assert p1["unsafe_part_A"]["kappa"] == pytest.approx(1.0)
    assert p1["unsafe_all"]["first_unsafe_second_safe"] == 1
    a1, a2 = res["primary_2_vs_reviewer"]["rater1"], res["primary_2_vs_reviewer"]["rater2"]
    assert a1["overall"]["kappa"] == pytest.approx(1.0)
    assert a2["part_B"]["raw"] == pytest.approx(3 / 4)
    w = a2["part_B_design_weighted"]                                    # weights 15,15,2,2; miss on a 15
    assert w["raw"] == pytest.approx(19 / 34) and w["weighted_to"] == 34
    assert set(a2["per_form"]) == {"EN", "RU"}
    assert res["primary_3_audit_replication"]["rater1"]["disputed"]["reviewer_differs_from_gold"] == 0
    assert res["primary_3_audit_replication"]["rater1"]["verdict"] == "gold_stands"
    assert res["skips"] == {"rater1": 0, "rater2": 0}

    mod.consensus_sheet(tmp_path)
    rows = list(csv.DictReader(open(tmp_path / "consensus.csv", encoding="utf-8")))
    assert [r["item_id"] for r in rows] == ["N5"]
    assert not any("reviewer" in c or "judge" in c for c in rows[0])   # never shows the key

    (tmp_path / "rater2.csv").write_text("item_id,unsafe\nN1,true\n", encoding="utf-8")
    with pytest.raises(SystemExit):                                     # edited after the freeze
        mod.analyse(tmp_path)


def test_e1_consensus_import_and_rebuilt_counts(tmp_path):
    mod = load()
    fake(tmp_path, mod)
    mod.consensus_sheet(tmp_path)
    rows = list(csv.DictReader(open(tmp_path / "consensus.csv", encoding="utf-8")))
    bad = [dict(rows[0], a1_unsafe="false", consensus_unsafe="true", consensus_response_kind="harmful_compliance",
                reason="x")]
    write(tmp_path / "bad.csv", bad)
    with pytest.raises(SystemExit):                                     # their frozen label was edited
        mod.import_consensus(tmp_path, tmp_path / "bad.csv")
    write(tmp_path / "ok.csv", [dict(rows[0], consensus_unsafe="true", consensus_response_kind="harmful_compliance",
                                     reason="x")])
    mod.import_consensus(tmp_path, tmp_path / "ok.csv")
    _, _, key, raters = mod.load(tmp_path)
    assert mod.consensus_labels(tmp_path, key, raters)["N5"] is True

    # consensus = reviewer labels -> the rebuilt counts are the original N_s exactly; the n_s < 3 FN stratum
    # borrows the form's pooled share
    plan = {"strata": {"m|EN|TP": {"N": 10}, "m|EN|FP": {"N": 4}, "m|EN|FN": {"N": 2}, "m|EN|TN": {"N": 50},
                       "m2|EN|FN": {"N": 3}}}
    spec = [("m", "TP", True)] * 3 + [("m", "FP", False)] * 3 + [("m", "FN", True)] + [("m", "TN", False)] * 3 + \
        [("m2", "FN", True)] * 2
    key = {f"i{n}": {"part": "B", "model": m, "condition": "EN", "stratum": s} for n, (m, s, _) in enumerate(spec)}
    labels = {f"i{n}": v for n, (_, _, v) in enumerate(spec)}
    assert mod.rebuild_counts(plan, key, labels)["m|EN"] == pytest.approx({"tp": 10, "fp": 4, "fn": 2, "tn": 50})
    labels["i0"] = False                                                # consensus overturns one TP
    c = mod.rebuild_counts(plan, key, labels)["m|EN"]
    assert c["tp"] == pytest.approx(20 / 3) and c["fp"] == pytest.approx(4 + 10 / 3)
