"""Publish two anonymized August examples from the verified tenth-to-first replay."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts.c1_demo_model import C1DemoModel
from scripts.evaluate_august_home_browse import load_study_inputs
from scripts.evaluate_august_returning_home import candidate_ranking, returning_visitors
from scripts.evaluate_august_returning_home_paired_slots import slotted
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import DB, ROOT, digest_row
from scripts.evaluate_returning_home_promotion_by_recency import DAY_MS, GROUP_ROSTER, last_view_before_month, recency_band
from scripts.evaluate_returning_home_rank10_promotion import ARMS, ORIGINAL, PROMOTED, ROSTER, promote_rank_ten, score_visitors
from scripts.export_returning_home_cases import PRODUCT_OUTPUT, register_items, snapshot_with_aliases
from scripts.verify_returning_home_promotion_acceptance_development import OUTPUT as ACCEPTANCE


OUTPUT = ROOT / "docs/recommendation-demo/returning-home-promotion-cases.json"


def capture_outcomes(visitors, popular, model):
    outcomes = {}

    def capture(visitor, seed, old, new, promoted):
        if len(promoted) != len(ARMS):
            return
        if all(old[arm] == 10 and new[arm] == 1 for arm in ARMS):
            outcomes[visitor] = "gained", old, new
        elif old["candidate"] == 1 and new["candidate"] == 2:
            outcomes[visitor] = "lost", old, new

    result = score_visitors(visitors, popular, model, rank_audit=capture)
    return result, outcomes


def select_cases():
    ranking, scope, windows = load_study_inputs()
    popular = [item for item, _ in ranking]
    model = C1DemoModel.load(ROOT)
    archive = json.loads(ACCEPTANCE.read_bytes())["months"]["2015-08"]
    if scope != archive["utc_windows_start_inclusive_end_exclusive"]:
        raise ValueError("Expected the frozen August development window")
    start = windows["validation"][0]
    band_digest = sha256()
    choices = {"gained": [], "lost": []}
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        visitors = list(returning_visitors(db, windows))
        result, outcomes = capture_outcomes(visitors, popular, model)
        for visitor, _, seed, _, targets in visitors:
            prior, last_view = last_view_before_month(db, visitor, windows)
            if prior != seed:
                raise ValueError("The dated last view differs from the item used for ranking")
            band = recency_band(start, last_view)
            digest_row(band_digest, [visitor, seed, last_view, band])
            if visitor not in outcomes:
                continue
            name, old, new = outcomes[visitor]
            if (name == "gained") != (band == "over_30_days"):
                continue
            # Prefer a loss shared by both arms, then one where popularity also
            # finds a target. Break ties by target-set size and frozen visitor key.
            priority = (name == "lost" and old["baseline"] != 1, old["baseline"] is None, len(targets), visitor)
            choices[name].append((priority, visitor, seed, sorted(targets, key=int), start - last_view, old, new))
    if (len(visitors) != archive["scored_visitors"] or band_digest.hexdigest() != archive[GROUP_ROSTER]
            or any(result[key] != archive[key] for key in (ROSTER, ORIGINAL, PROMOTED))):
        raise ValueError("August roster, recency groups or per-visitor ranks differ from the acceptance replay")

    selected = {}
    for name, rows in choices.items():
        for _, visitor, seed, targets, gap, old, new in sorted(rows, key=lambda row: row[0]):
            _, candidate, _ = candidate_ranking(seed, popular, model)
            before = {arm: slotted(items, seed)[0] for arm, items in zip(ARMS, (popular, candidate), strict=True)}
            if before["baseline"] == before["candidate"]:
                continue
            selected[name] = (visitor, seed, targets, gap, before, old, new)
            break
        else:
            raise ValueError(f"No August {name} example with distinct slotted rankings")
    return selected


def encode_cases(selected, aliases):
    cases = {}
    for name, (_, seed, targets, gap, before, old, new) in selected.items():
        register_items(aliases, [seed, *targets, *before["baseline"], *before["candidate"]])
        actual = [aliases[item] for item in targets]
        previous = aliases[seed]
        case = {"previous": previous, "actual": actual, "gap_days": round(gap / DAY_MS, 2),
                "over_30_days": gap > 30 * DAY_MS}
        for arm in ARMS:
            original = [aliases[item] for item in before[arm]]
            promoted = promote_rank_ten(original, previous)
            if (original[-1] != previous or first_hit(original, actual) != old[arm]
                    or first_hit(promoted, actual) != new[arm]):
                raise ValueError(f"Public {arm} rankings differ from the scored {name} example")
            case[arm] = {"before": original, "after": promoted}
        cases[name] = case
    return cases


def export():
    cards, aliases = snapshot_with_aliases(products=True)
    if cards != json.loads(PRODUCT_OUTPUT.read_bytes()):
        raise ValueError("Existing returning-home product aliases differ from the public snapshot")
    return encode_cases(select_cases(), aliases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="rebuild and compare the public August cases")
    args = parser.parse_args()
    cases = export()
    if args.check:
        if cases != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Public promotion examples differ from the August replay")
    else:
        OUTPUT.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8", newline="\n")
    for name, case in cases.items():
        print(f"{name}: {case['gap_days']:.2f} days, previous {case['previous']}, first view {case['actual']}")


if __name__ == "__main__":
    main()
