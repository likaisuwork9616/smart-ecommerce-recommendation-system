"""Rebuild two anonymous same-transaction examples and verify the complete frozen monthly rankings."""
import argparse
from contextlib import closing
import json
import sqlite3

from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K
from scripts.evaluate_purchase_coadd_fallback import OUTPUT as SOURCE, study_month


DEST = ROOT / "docs/purchase-fallback"
CASES = {"2015-08": "august-gain", "2015-07": "july-loss"}


def public_case(key, seed, targets, original, candidate, direct, added, old, new):
    ordered_targets = sorted(targets, key=int)
    items = dict.fromkeys([seed, *ordered_targets, *(item for item, _ in original), *(item for item, _ in candidate)])
    prefix = "A" if key == "august-gain" else "J"
    labels = {item: f"{prefix}{i:02d}" for i, item in enumerate(items, 1)}

    def arm(slots, hit):
        return {"first_hit_rank": hit, "slots": [
            {"rank": i, "item": labels[item], "source": source, "in_transaction_targets": item in targets}
            for i, (item, source) in enumerate(slots, 1)
        ]}

    return {"case": key, "seed": labels[seed], "transaction_targets": [labels[item] for item in ordered_targets],
            "preserved_purchase_seats": direct, "inserted_cart_seats": added,
            "baseline": arm(original, old), "candidate": arm(candidate, new)}


class Selection:
    def __init__(self, key):
        self.key = key
        self.matched = 0
        self.priority = None
        self.selected = None

    def observe(self, seed, targets, original, candidate, direct, added, old, new):
        if self.key == "august-gain":
            if (not 0 < direct < TOP_K or old is not None or new is None
                    or candidate[new - 1][1] != "coadd"):
                return
            # Prefer a simple basket and then the earliest new hit. Ties retain the original frozen-row order.
            priority = (len(targets), new)
        else:
            if old is None or new is not None:
                return
            priority = ()
        self.matched += 1
        if self.priority is None or priority < self.priority:
            self.priority = priority
            self.selected = public_case(self.key, seed, targets, original, candidate, direct, added, old, new)


def export():
    original = json.loads(SOURCE.read_bytes())
    result = {}
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        for month, key in CASES.items():
            selector = Selection(key)
            record = study_month(db, month, on_query=selector.observe)
            if record != original["months"][month]:
                raise ValueError(f"Frozen {month} training, full roster, rankings, sources or metrics differ")
            bands = record["by_original_direct_purchase_list"]
            scored = bands["all"]["paired"]
            expected = (bands["short"]["paired"]["candidate_only_gained"] if key == "august-gain"
                        else scored["baseline_only_lost"])
            if selector.selected is None or selector.matched != expected or (key == "july-loss" and expected != 1):
                raise ValueError(f"Cannot reconcile selected {month} example with the full development population")
            result[key] = {
                "schema_version": 1, "month": month, **selector.selected,
                "development_month": {
                    "scored_queries": record["scorable_queries"], "gained": scored["candidate_only_gained"],
                    "lost": scored["baseline_only_lost"], "eligible_examples": selector.matched,
                    "original_rankings_sha256": record["existing_scorable_ranks_and_sources_sha256"],
                    "paired_roster_rankings_sha256": record["paired_query_targets_slots_sources_sha256"],
                },
            }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    cases = export()
    if not args.check:
        DEST.mkdir(exist_ok=True, parents=True)
    for key, case in cases.items():
        target = DEST / (key + ".json")
        if args.check:
            if json.loads(target.read_bytes()) != case:
                raise SystemExit(f"Rebuilt example differs from {target.name}")
        else:
            target.write_text(json.dumps(case, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
        print(key, case["baseline"]["first_hit_rank"], case["candidate"]["first_hit_rank"])


if __name__ == "__main__":
    main()
