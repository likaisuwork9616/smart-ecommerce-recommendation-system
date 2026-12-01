"""Create a small public comparison from the frozen, aggregate development reports."""
import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports/mainline"
OUTPUT = ROOT / "docs/category-fill/scores.json"


def load(name):
    path = REPORTS / ("recommendation_" + name + "_20261201.json")
    return json.loads(path.read_bytes()), path.relative_to(ROOT).as_posix()


def card(score, path):
    baseline, candidate = score["baseline"], score["candidate"]
    gained, lost = score["candidate_only_gained"], score["baseline_only_lost"]
    base_hits, new_hits = baseline["hits_at_10"], candidate["hits_at_10"]
    if (base_hits + gained - lost != new_hits or gained - lost != score["net_hits"]
            or sum((score["both_hit"], gained, lost, score["both_missed"])) != score["scored_queries"]):
        raise ValueError("Paired outcomes do not reconcile with the source denominators")
    ci = score["visitor_bootstrap"]
    return {
        "queries": score["scored_queries"], "visitors": score["distinct_visitors"],
        "baseline_hits": base_hits, "candidate_hits": new_hits,
        "gained": gained, "lost": lost, "net": score["net_hits"],
        "hit_rate_delta_pp": score["hit_rate_change_percentage_points"],
        "hit_rate_ci_pp": ci["hit_rate_delta_95_percentage_points"],
        "mrr_delta": score["mrr_at_10_delta"], "mrr_ci": ci["mrr_at_10_delta_95_percentile"],
        "report": path,
    }


def export():
    result = {key: {} for key in ("cold", "warm", "cart", "purchase")}
    june, june_path = load("june_single_product_category_fill")
    later, later_path = load("single_product_category_fill")
    months = {"2015-06": (june["june"], june_path),
              **{m: (record, later_path) for m, record in later["months"].items()}}
    for month, (record, path) in months.items():
        for key, scope in (("cold_category_vs_cold_global", "cold"), ("warm_category_vs_cold_category", "warm")):
            result[scope][month] = card(record["comparisons"][key][scope], path)
    for scenario in ("cart", "purchase"):
        for prefix, month in (("july_", "2015-07"), ("", "2015-08")):
            record, path = load(prefix + scenario + "_category_fill")
            result[scenario][month] = card(record["paired_by_original_direct_list"]["all"], path)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = export()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Public scorecards differ from their frozen reports")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
