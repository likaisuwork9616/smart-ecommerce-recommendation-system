"""Export the small public cart-to-purchase panel using only the verified aggregate report."""
import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/mainline/recommendation_first_cart_next_purchase_20261201.json"
OUTPUT = ROOT / "docs/view-to-cart/purchase-summary.json"
ARMS = ("popular_purchase", "purchase_fill", "cart_fill")


def month_summary(month):
    partition = month["roster"]["outcomes"]
    eligible, scored = month["eligible_first_carts"], month["with_other_purchased_items"]
    total = month["roster"]["all_visitors"]
    if (sum(partition.values()) != total or eligible != total - partition["multiple_first_cart_items"] - partition["incomplete_follow_up"]
            or scored != partition["seed_and_other"] + partition["other_only"] or not scored):
        raise ValueError("The cart cohort and scored transaction denominators do not reconcile")
    arms = month["arms"]
    common = {(arms[arm]["all_eligible_with_ten"], arms[arm]["scorable_with_ten"]) for arm in ARMS}
    if len(common) != 1:
        raise ValueError("The three displayed arms do not share the same coverage")
    all_covered, scored_covered = common.pop()
    original = month["paired"]["purchase_fill_vs_cart_fill"]
    gain, loss = original["baseline_only_lost"], original["candidate_only_gained"]
    if (original["scored_queries"] != scored or gain - loss != arms["cart_fill"]["hits_at_10"] - arms["purchase_fill"]["hits_at_10"]
            or original["baseline"]["mrr_at_10"] != arms["cart_fill"]["mrr_at_10"]
            or original["candidate"]["mrr_at_10"] != arms["purchase_fill"]["mrr_at_10"]):
        raise ValueError("The candidate/baseline comparison differs from the two displayed models")
    boot = original["visitor_bootstrap"]
    # Report source orientation is purchase minus cart; publish every contrast as cart minus purchase.
    def reverse_bounds(field):
        low, high = boot[field]
        if high < low:
            raise ValueError("Invalid paired interval")
        return [-high, -low]
    return {
        "first_carts": total, "eligible": eligible, "scored": scored, "outcomes": partition,
        "covered_eligible": all_covered, "covered_scored": scored_covered,
        "arms": {arm: {"hits": arms[arm]["hits_at_10"], "mrr": arms[arm]["mrr_at_10"]} for arm in ARMS},
        "cart_vs_purchase": {"gained": gain, "lost": loss, "hit_rate_ci_pp": reverse_bounds("hit_rate_delta_95_percentage_points"),
                             "mrr_delta": -original["mrr_at_10_delta"], "mrr_ci": reverse_bounds("mrr_at_10_delta_95_percentile")},
    }


def export(report):
    months = ("2015-07", "2015-08")
    if (set(report["months"]) != set(months) or report["formal_scored_visitors"] != 0
            or report["reserved_test"] != "locked" or report["reserved_test_ranked_queries"] != 0):
        raise ValueError("Public display requires the verified July/August development report")
    return {"schema_version": 1, "months": {month: month_summary(report["months"][month]) for month in months}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = export(json.loads(REPORT.read_bytes()))
    if args.check:
        if json.loads(OUTPUT.read_bytes()) != data:
            raise SystemExit("Public purchase panel differs from the source report")
    else:
        OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
