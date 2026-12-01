"""Compare the last strictly earlier available property with observed cart and transaction events."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
from itertools import groupby, zip_longest
import json
import sqlite3
from statistics import median

from scripts.audit_retailrocket_cart_support import CONTRACT, DB, ROOT
from scripts.evaluate_cart_recommendations import digest_row


OUTPUT = ROOT / "reports/mainline/recommendation_available_at_commerce_events_20261201.json"
MONTHS = {
    "2015-06": ("train", 1433116800000, 1435708800000),
    "2015-07": ("train", 1435708800000, 1438387200000),
    "2015-08": ("validation", 1438387200000, 1441065600000),
}
ACTIONS = ("addtocart", "transaction")
STATES = ("known_zero", "known_one", "unknown")
DAY = 86_400_000
AGE_BANDS = ("through_1_day", "over_1_through_7_days", "over_7_through_30_days", "over_30_days")


def age_summary(ages):
    counts = Counter()
    for age in ages:
        if age <= 0:
            raise ValueError("The observation must be strictly earlier than the event")
        index = (age > DAY) + (age > 7 * DAY) + (age > 30 * DAY)
        counts[AGE_BANDS[index]] += 1
    middle = median(ages) if ages else None
    return {"with_prior_version": len(ages), "median_ms": middle,
            "median_days": middle / DAY if middle is not None else None,
            "buckets": {key: counts[key] for key in AGE_BANDS}}


def earlier_version(db, item, timestamp):
    row = db.execute("""SELECT t,state,value,orphan FROM versions
        WHERE i=? AND p='available' AND t<? ORDER BY t DESC LIMIT 1""", (item, timestamp)).fetchone()
    if row is None:
        return "unknown", None, "no_prior_version"
    version, state, value, orphan = row
    if orphan:
        raise ValueError("The orphan flag belongs to categoryid, not available")
    if state == "known" and value in ("0", "1"):
        return ("known_one" if value == "1" else "known_zero"), version, None
    return "unknown", version, "invalid_value" if state == "known" else state


def score_action(db, month, action):
    if month not in MONTHS or action not in ACTIONS:
        raise ValueError("Only June, July and August development commerce events are supported")
    role, start, end = MONTHS[month]
    bounds = role, start, end, action
    qualified = db.execute("""SELECT v,t,i,x FROM qualified WHERE role=? AND t>=? AND t<? AND e=?
                              ORDER BY v,t,i,x""", bounds)
    raw = db.execute("""SELECT v,t,i,COUNT(*),COUNT(DISTINCT x) FROM raw
                        WHERE role=? AND t>=? AND t<? AND e=? AND bad='' GROUP BY v,t,i ORDER BY v,t,i""", bounds)
    visitors = {s: set() for s in STATES}
    items = {s: set() for s in STATES}
    transactions = set()
    counts, reasons = Counter(), Counter()
    ages = {s: [] for s in STATES}
    digest = sha256()
    raw_rows = qualified_rows = multiple_transactions = 0
    for group, raw_row in zip_longest(groupby(qualified, key=lambda row: row[:3]), raw):
        if group is None or raw_row is None or group[0] != raw_row[:3]:
            raise ValueError("Qualified commerce-event keys differ from independently grouped raw events")
        (visitor, timestamp, item), records = group
        event_transactions = [r[3] for r in records]
        distinct_transactions = set(event_transactions)
        if len(event_transactions) != len(distinct_transactions) or len(distinct_transactions) != raw_row[4]:
            raise ValueError("Qualified events differ from distinct original transaction keys at this anchor")
        if action == "transaction":
            if not all(distinct_transactions):
                raise ValueError("Missing source transaction key")
            transactions.update((visitor, key) for key in distinct_transactions)
            multiple_transactions += len(distinct_transactions) > 1
        elif distinct_transactions != {""}:
            raise ValueError("Unexpected transaction key on an add-to-cart event")
        qualified_rows += len(event_transactions)
        raw_rows += raw_row[3]
        state, version, reason = earlier_version(db, item, timestamp)
        counts[state] += 1
        visitors[state].add(visitor)
        items[state].add(item)
        if version is not None:
            ages[state].append(timestamp - version)
        if reason is not None:
            reasons[reason] += 1
        digest_row(digest, [visitor, timestamp, item, {"known_zero": 0, "known_one": 1, "unknown": None}[state], version])
    n = sum(counts.values())
    known = counts["known_one"] + counts["known_zero"]
    visitor_count = len(set.union(*visitors.values()))
    item_count = len(set.union(*items.values()))
    groups = {s: {"events": counts[s], "distinct_visitors": len(visitors[s]), "distinct_items": len(items[s]),
                  "event_share": counts[s] / n if n else None,
                  "share_of_visitors_with_this_state": len(visitors[s]) / visitor_count if visitor_count else None,
                  "share_of_items_with_this_state": len(items[s]) / item_count if item_count else None,
                  "last_version_age": age_summary(ages[s])} for s in STATES}
    return {"raw_events_with_valid_keys": raw_rows, "qualified_events": qualified_rows,
            "canonical_duplicates_removed": raw_rows - qualified_rows, "visitor_time_item_anchors": n,
            "distinct_visitors": visitor_count, "distinct_items": item_count,
            "distinct_visitor_transaction_pairs": len(transactions) if action == "transaction" else None,
            "anchors_with_multiple_transaction_keys": multiple_transactions if action == "transaction" else None,
            "zero_share_of_all_anchors": counts["known_zero"] / n if n else None,
            "zero_share_of_known_anchors": counts["known_zero"] / known if known else None,
            "by_available": groups, "unknown_reasons": dict(sorted(reasons.items())),
            "event_key_and_prior_property_sha256": digest.hexdigest()}


def study():
    contract = json.loads((ROOT / CONTRACT).read_bytes())
    meta = json.loads((ROOT / "data/raw/retailrocket/metadata.json").read_bytes())
    if (meta["id"], meta["currentVersionNumber"]) != (1031, 2) or (
            contract["source"]["dataset_id"], contract["source"]["dataset_version"]) != (1031, 2):
        raise ValueError("Expected the archived publisher metadata and Retailrocket v2 contract")
    description_sha = sha256(meta["description"].encode("utf-8")).hexdigest()
    if description_sha != "23900c6c11c70c425ca83f2892b80de00188132c9d8e38959e9d238d3f7aebe7":
        raise ValueError("The publisher's frozen description of the weekly property snapshots changed")
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        months = {month: {"ledger_role": role, "development_ms": [start, end],
                           **{action: score_action(db, month, action) for action in ACTIONS}}
                  for month, (role, start, end) in MONTHS.items()}
    return {
        "role": "retrospective source diagnostic on observed June-August 2015 addtocart and transaction events",
        "source": {"contract": CONTRACT, "publisher": meta["creatorName"], "dataset_id": meta["id"],
                   "dataset_version": meta["currentVersionNumber"], "url": contract["source"]["page"],
                   "publisher_description_sha256": description_sha,
                   "original_catalog_diagnostic": contract["candidate_catalog"]["availability_diagnostic"],
                   "available": "The publisher describes a binary availability observation (1 or 0) in weekly "
                                "property snapshots. Consecutive equal values are compressed. Age is measured since "
                                "the last recorded property version; there is no continuous inventory feed."},
        "rules": {
            "anchor": "Within each month and action, count a visitor, UTC millisecond, item once after canonical "
                      "exact-event deduplication. The same product in another millisecond or another visitor is "
                      "another event. Simultaneous different product IDs each receive a separate observation.",
            "purchase": "A source transaction event is an observed purchase action. At one visitor, timestamp and "
                        "item, coalesce even different transaction IDs and separately report the count of such "
                        "anchors and all distinct visitor/transaction pairs. These are not payment or delivery records.",
            "as_of": "Use only the latest available version strictly before the event. Missing, conflicting or "
                     "invalid values remain unknown. Never substitute an earlier known or later corrected value.",
            "denominators": "Shares use visitor/time/item anchors. Both all-event and known-state denominators are "
                            "provided for zero. Distinct visitors and items can appear under multiple states.",
            "age": "Positive milliseconds since the latest strictly preceding recorded version. Buckets end at "
                   "1, 7 and 30 exact days, inclusive. Unknown with no prior version has no age."
        },
        "months": months, "models_trained": 0, "formal_scored_queries": 0,
        "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = study()
    if args.check:
        if json.loads(OUTPUT.read_bytes()) != output:
            raise SystemExit("The published commerce-event diagnostic differs from its source")
    else:
        OUTPUT.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, results in output["months"].items():
        for action in ACTIONS:
            values = results[action]
            print(month, action, values["by_available"]["known_zero"]["events"], "/", values["visitor_time_item_anchors"])


if __name__ == "__main__":
    main()
