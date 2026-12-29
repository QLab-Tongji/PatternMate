"""Recompute aggregate Section 7 checks from the two Appendix 8 CSVs."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, stdev
from reports.evaluation_results_figure import calculate_sus, EXPERT_DIMENSIONS


def read(file):
    with file.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def summarize(folder):
    users = read(folder / "user_study.csv")
    if len({u["participant_id"] for u in users}) != len(users):
        raise ValueError("Duplicate questionnaire IDs")
    post = [u for u in users if u["has_post_system"] == "1"]
    wear = [u for u in users if u["has_wear"] == "1"]
    sus = [calculate_sus(u) for u in post]
    if any(v != float(u["sus_score_0_100"]) for u, v in zip(post, sus)):
        raise ValueError("Stored and recomputed SUS scores differ")
    rows = read(folder / "expert_evaluation.csv")
    cells = defaultdict(dict)
    for r in rows:
        if r["evaluation_set"] != "patternmate_six_dimension":
            continue
        key = r["expert_id"], r["case_id"]
        score = float(r["score_1_to_7"])
        if r["system"] != "PatternMate" or not 1 <= score <= 7 or r["item_id"] in cells[key]:
            raise ValueError("Invalid or duplicate expert item")
        cells[key][r["item_id"]] = score
    experts = {e for e, _ in cells}
    cases = {c for _, c in cells}
    expected = {i for d in EXPERT_DIMENSIONS for i in d["items"]}
    if (len(experts), len(cases), len(cells)) != (3, 27, 81) or any(set(v) != expected for v in cells.values()):
        raise ValueError("Expected 3 experts, 27 cases and 23 items per pair")
    dims = {d["id"]: mean(mean(v[i] for i in d["items"]) for v in cells.values())
            for d in EXPERT_DIMENSIONS}
    outcomes = ["body_fit", "comfort", "design_fidelity", "daily_wear_intention"]
    return {
        "user_records": len(users), "pre": sum(u["has_pre"] == "1" for u in users),
        "post": len(post), "paired_by_id": sum(u["has_pre"] == "1" for u in post),
        "SUS_mean": round(mean(sus), 2), "SUS_sample_SD": round(stdev(sus), 2),
        "expert_rows_by_set": dict(Counter(r["evaluation_set"] for r in rows)),
        "experts": len(experts), "cases": len(cases),
        "dimensions": {k: round(v, 2) for k, v in dims.items()},
        "weighted_mean": round(sum(dims[d["id"]] * d["weight"] for d in EXPERT_DIMENSIONS), 2),
        "wearers": len(wear),
        "wear_means_round_1_and_2": {
            k: [round(mean(float(u[f"r{n}_outcome_{k}"]) for u in wear), 2) for n in (1, 2)]
            for k in outcomes},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Path to Appendix/8_Evaluation_Data")
    print(json.dumps(summarize(parser.parse_args().folder), indent=2))
