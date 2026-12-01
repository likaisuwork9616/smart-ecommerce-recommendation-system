"""Compare frozen product-page lists against other items in the first transaction after a monthly first cart."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from itertools import groupby
import json
from operator import itemgetter
import sqlite3

from scripts.audit_retailrocket_cart_support import DB, GAP_MS, ROOT
from scripts.basket_demo_model import CART_REPORT, PURCHASE_REPORT
from scripts.evaluate_basket_category_fill import OUTPUTS as AUGUST_CATEGORY_REPORTS
from scripts.evaluate_cart_popular_fill import first_hit, popular_fill
from scripts.evaluate_cart_recommendations import TOP_K, activity_rows, build_model, digest_row
from scripts.evaluate_july_basket_category_fill import OUTPUTS as JULY_REPORTS
from scripts.evaluate_june_purchase_fallbacks import JUNE
from scripts.evaluate_product_view_next_cart import MONTHS, OUTPUT as STORE_REFERENCE, TRAIN_START
from scripts.evaluate_purchase_baskets import build_baskets, build_lists, purchase_rows
from scripts.evaluate_single_product_category_fill import PairedQueries


OUTPUT = ROOT / "reports/mainline/recommendation_first_cart_next_purchase_20261201.json"
ARMS = ("popular_purchase", "purchase_fill", "cart_fill")
CONTRASTS = ((0, 1), (0, 2), (2, 1))
REASONS = ("multiple_first_cart_items", "incomplete_follow_up", "no_next_transaction",
           "tied_first_transactions", "transaction_extends_past_horizon", "only_seed", "seed_and_other", "other_only")
SCORED = {"seed_and_other", "other_only"}
CART_MONTHS = {"2015-06": ("train", *JUNE), **MONTHS}


def item_order(items):
    return tuple(sorted(set(items), key=int))


@dataclass(frozen=True)
class Observation:
    visitor: str
    first: int
    added: tuple
    outcome: str
    order_time: int | None = None
    orders: tuple = ()
    last_line_time: int | None = None
    purchased: tuple = ()

    def evidence(self):
        return [self.visitor, self.first, self.added, self.outcome, self.order_time,
                self.orders, self.last_line_time, self.purchased]


def make_observation(visitor, t, added, end, matches):
    """Each match contains one whole visitor/transaction group observed in this month."""
    if len(added) != 1:
        return Observation(visitor, t, added, "multiple_first_cart_items")
    if t + GAP_MS >= end:
        return Observation(visitor, t, added, "incomplete_follow_up")
    if not matches:
        return Observation(visitor, t, added, "no_next_transaction")
    order_time = min(r[1] for r in matches)
    first = [record for record in matches if record[1] == order_time]
    orders = item_order(r[0] for r in first)
    if len(first) > 1:
        return Observation(visitor, t, added, "tied_first_transactions", order_time, orders)
    _, _, last, items = first[0]
    if last > t + GAP_MS:
        return Observation(visitor, t, added, "transaction_extends_past_horizon", order_time, orders, last)
    purchased = item_order(items)
    seed = added[0]
    reason = "only_seed" if purchased == added else "seed_and_other" if seed in purchased else "other_only"
    return Observation(visitor, t, added, reason, order_time, orders, last, purchased)


def observations(events, end):
    for visitor, records in groupby(events, key=itemgetter(0)):
        t = None
        added = set()
        transactions = defaultdict(list)
        for _, clock, action, item, transaction in records:
            if action == "addtocart":
                if t is None:
                    t = clock
                if t == clock:
                    added.add(item)
            elif action == "transaction":
                if not transaction:
                    raise ValueError("Missing transaction key")
                transactions[transaction].append((clock, item))
        if t is None:
            continue
        matches = [(key, rows[0][0], rows[-1][0], (i for _, i in rows)) for key, rows in transactions.items()
                   if t < rows[0][0] <= t + GAP_MS]
        yield make_observation(visitor, t, item_order(added), end, matches)


def raw_observations(db, bounds):
    """Independently group raw rows in SQL, choose the earliest transaction clock, and audit each label."""
    if bounds not in CART_MONTHS.values():
        raise ValueError("Raw development window must be the fixed June, July or August ledger")
    role, start, end = bounds
    rows = db.execute("""
        WITH e AS MATERIALIZED (
            SELECT v,t,e,i,x FROM raw WHERE bad='' AND role=? AND t>=? AND t<? AND e IN ('transaction','addtocart')
        ), first_cart AS (SELECT v,MIN(t) AS t FROM e WHERE e='addtocart' GROUP BY v),
        anchor AS (
            SELECT f.v,f.t,GROUP_CONCAT(DISTINCT e.i) AS seeds,COUNT(DISTINCT e.i) AS n
            FROM first_cart f JOIN e ON e.v=f.v AND e.t=f.t AND e.e='addtocart' GROUP BY f.v,f.t
        ), baskets AS (
            SELECT v,x,MIN(t) AS opened,MAX(t) AS last,GROUP_CONCAT(DISTINCT i) AS items
            FROM e WHERE e='transaction' GROUP BY v,x
        ), first_order AS (
            SELECT a.v,MIN(b.opened) AS opened FROM anchor a JOIN baskets b ON b.v=a.v
            WHERE a.n=1 AND a.t+?<? AND b.opened>a.t AND b.opened<=a.t+? GROUP BY a.v
        )
        SELECT a.v,a.t,a.seeds,f.opened,b.x,b.last,b.items FROM anchor a LEFT JOIN first_order f ON f.v=a.v
        LEFT JOIN baskets b ON b.v=a.v AND b.opened=f.opened ORDER BY a.v,b.x
    """, (role, start, end, GAP_MS, end, GAP_MS))
    for visitor, group in groupby(rows, key=itemgetter(0)):
        selected = list(group)
        _, t, raw_seeds, opened, _, _, _ = selected[0]
        seeds = item_order(raw_seeds.split(","))
        keys = item_order(row[4] for row in selected if row[4] is not None)
        last, targets = None, ()
        if len(seeds) > 1:
            reason = "multiple_first_cart_items"
        elif t + GAP_MS >= end:
            reason = "incomplete_follow_up"
        elif opened is None:
            reason = "no_next_transaction"
        elif len(keys) > 1:
            reason = "tied_first_transactions"
        else:
            last = selected[0][5]
            if last > t + GAP_MS:
                reason = "transaction_extends_past_horizon"
            else:
                targets = item_order(selected[0][6].split(","))
                has_seed = seeds[0] in targets
                reason = "only_seed" if has_seed and len(targets) == 1 else "seed_and_other" if has_seed else "other_only"
        yield Observation(visitor, t, seeds, reason, opened, keys, last, targets)


def raw_roster(db, bounds):
    if bounds not in MONTHS.values():
        raise ValueError("The original comparison uses the fixed July or August ledger")
    digest, counts = sha256(), Counter()
    for row in raw_observations(db, bounds):
        counts[row.outcome] += 1
        digest_row(digest, row.evidence())
    return {"all_visitors": sum(counts.values()), "outcomes": {k: counts[k] for k in REASONS}, "sha256": digest.hexdigest()}


def frozen_lists(db, month, cutoff):
    if month not in MONTHS or cutoff != MONTHS[month][1]:
        raise ValueError("Fitting must finish before the selected July or August development window")
    train = (TRAIN_START, cutoff)
    cart = build_model(activity_rows(db, "train", *train))
    baskets, fit = build_baskets(purchase_rows(db, "train", window=train))
    purchase_neighbors, popular, support = build_lists(baskets)
    trained_store = {row[0] for row in db.execute(
        "SELECT DISTINCT i FROM qualified WHERE role='train' AND t>=? AND t<? AND e IN ('view','addtocart','transaction')",
        train)}
    if month == "2015-07":
        paths = (JULY_REPORTS["cart"], JULY_REPORTS["purchase"])
        evidence = [json.loads(p.read_bytes())["original_pair_training"] for p in paths]
    else:
        paths = (ROOT / CART_REPORT, ROOT / PURCHASE_REPORT)
        evidence = [json.loads(p.read_bytes())["training"] for p in paths]
    catalog_digest, popularity_digest = sha256(), sha256()
    for item in sorted(trained_store, key=int):
        digest_row(catalog_digest, [item])
    buy_counts = Counter(item for _, _, basket in baskets for item in basket)
    for item in popular:
        digest_row(popularity_digest, [item, buy_counts[item]])
    purchase_popularity_reference = (JULY_REPORTS if month == "2015-07" else AUGUST_CATEGORY_REPORTS)["purchase"]
    expected_popularity = json.loads(purchase_popularity_reference.read_bytes())["training"]["ranked_item_counts_sha256"]
    store_reference = json.loads(STORE_REFERENCE.read_bytes())["months"][month]["training"]
    if ([cart.training, {**fit, **support}] != evidence or len(trained_store) != store_reference["store_catalog_items"]
            or cart.training != store_reference["cart"] or len(popular) != store_reference["purchase_items"]
            or popularity_digest.hexdigest() != expected_popularity):
        raise ValueError("Store catalog or basket training does not reproduce the frozen monthly sources")
    purchase_prefix = popular[:TOP_K + 1]

    @lru_cache(maxsize=None)
    def rankings(seed):
        if seed not in trained_store:
            return (), (), ()
        bp = tuple(item for item in purchase_prefix if item != seed)[:TOP_K]
        cobuy = tuple(item for item, _ in popular_fill(purchase_neighbors.get(seed, ()), bp, original="cobuy"))
        coadd = tuple(item for item, _ in popular_fill(*cart.rank(seed), original="coadd"))
        return bp, cobuy, coadd

    return rankings, set(popular), cart.cart_items, {(v, key) for v, key, _ in baskets}, {
        "references": [p.relative_to(ROOT).as_posix() for p in paths], "store_catalog_items": len(trained_store),
        "store_catalog_ids_sha256": catalog_digest.hexdigest(),
        "cart_pair_sha256": cart.training["qualifying_pairs_sha256"], "cart_popularity_sha256": cart.training["popular_counts_sha256"],
        "purchase_pair_sha256": support["qualified_pairs_sha256"], "purchase_popularity_items": len(popular),
        "purchase_popularity_counts_sha256": popularity_digest.hexdigest(),
        "purchase_popularity_reference": purchase_popularity_reference.relative_to(ROOT).as_posix()}


def score(records, rankings, *, purchase_items, cart_items):
    roster, rank_digest = sha256(), sha256()
    counts, coverage, scored_coverage, reach = (Counter() for _ in range(4))
    hist = {k: Counter() for k in ARMS}
    composition = {reason: Counter() for reason in SCORED}
    pairs = {(a, b): PairedQueries() for a, b in CONTRASTS}
    for row in records:
        counts[row.outcome] += 1
        digest_row(roster, row.evidence())
        if row.outcome in ("multiple_first_cart_items", "incomplete_follow_up"):
            continue
        seed = row.added[0]
        lists = rankings(seed)
        if len(lists) != len(ARMS) or any(len(s) != len(lists[0]) or len(s) not in (0, TOP_K)
                                            or len(set(s)) != len(s) or seed in s for s in lists):
            raise ValueError("Three arms must have identical coverage and at most ten distinct non-seed items")
        for arm, items in zip(ARMS, lists):
            coverage[arm] += bool(items)
        if row.outcome not in SCORED:
            continue
        targets = tuple(i for i in row.purchased if i != seed)
        if not targets:
            raise ValueError("A scored purchase must contain at least one different target")
        ranks = tuple(first_hit(items, targets) for items in lists)
        digest_row(rank_digest, [row.visitor, row.first, seed, row.order_time, row.orders[0], targets, *lists, ranks])
        reach["multiple_other_items"] += len(targets) > 1
        reach["no_other_target_in_purchase_training"] += purchase_items.isdisjoint(targets)
        reach["no_other_target_in_cart_training"] += cart_items.isdisjoint(targets)
        composition[row.outcome]["queries"] += 1
        for arm, items, rank in zip(ARMS, lists, ranks):
            hist[arm][rank] += 1
            scored_coverage[arm] += bool(items)
            composition[row.outcome][arm] += rank is not None
        for (a, b), pair in pairs.items():
            pair.add(row.visitor, ranks[a], ranks[b], lists[a] != lists[b])
    total = sum(counts.values())
    eligible = total - counts["multiple_first_cart_items"] - counts["incomplete_follow_up"]
    scored = counts["seed_and_other"] + counts["other_only"]
    summaries = {}
    for arm in ARMS:
        h = hist[arm]
        frequencies = [h[i] for i in range(1, TOP_K + 1)]
        hits = sum(frequencies)
        summaries[arm] = {"all_eligible_with_ten": coverage[arm], "all_eligible_coverage": coverage[arm] / eligible if eligible else None,
                          "scorable_with_ten": scored_coverage[arm], "scorable_coverage": scored_coverage[arm] / scored if scored else None,
                          "hits_at_10": hits, "hr_at_10": hits / scored if scored else None, "first_hit_counts": frequencies,
                          "mrr_at_10": sum(n / i for i, n in enumerate(frequencies, 1)) / scored if scored else None}
    return {"roster": {"all_visitors": total, "outcomes": {k: counts[k] for k in REASONS}, "sha256": roster.hexdigest()},
            "eligible_first_carts": eligible, "with_other_purchased_items": scored,
            "target_reach": {k: reach[k] for k in ("multiple_other_items", "no_other_target_in_purchase_training", "no_other_target_in_cart_training")},
            "composition": {s: {k: composition[s][k] for k in ("queries", *ARMS)} for s in sorted(SCORED)},
            "three_rankings_and_target_sha256": rank_digest.hexdigest(), "arms": summaries,
            "paired": {f"{ARMS[b]}_vs_{ARMS[a]}": p.report() for (a, b), p in pairs.items()}}


def study():
    months = {}
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for month, (role, start, end) in MONTHS.items():
            ranks, purchased, cart_items, old_keys, training = frozen_lists(db, month, start)
            events = db.execute("""SELECT v,t,e,i,x FROM qualified WHERE role=? AND t>=? AND t<?
                               AND e IN ('addtocart','transaction') ORDER BY v,t,i,x""", (role, start, end))
            observed_keys = set(db.execute("SELECT DISTINCT v,x FROM qualified WHERE role=? AND e='transaction' AND t>=? AND t<?",
                                           (role, start, end)))
            if old_keys.intersection(observed_keys):
                raise ValueError("Transaction key spans training and observation months")
            data = score(observations(events, end), ranks, purchase_items=purchased, cart_items=cart_items)
            independently_grouped = raw_roster(db, (role, start, end))
            if data["roster"] != independently_grouped:
                raise ValueError("Raw SQL labels differ from the qualified event reconstruction")
            months[month] = {"fit_ms": [TRAIN_START, start], "development_ms": [start, end], "ledger_role": role,
                             "training": training, "raw_sql_roster_matches": True, **data}
    return {"role": "July and August 2015 retrospective development evaluation, first cart to next transaction",
            "rules": {"anchor": "One anchor per visitor per month: earliest addtocart timestamp with exactly one distinct "
                       "product, with its 30-minute endpoint strictly before month end. Never look for a later replacement anchor.",
                      "order": "Use the minimum timestamp of each visitor/transaction key. Select the first strictly later "
                       "order starting within the inclusive 30-minute limit. Ties across distinct order keys are ambiguous. "
                       "If any observed line of the first order exceeds the limit, withhold that label. Use only this month's events.",
                      "targets": "Distinct products in that complete observed transaction except the anchor product. Report no "
                       "transaction, same-product only, mixed, and exclusively different purchases separately. All mixed and "
                       "exclusively different cases count, even with an unknown seed or out-of-catalog targets.",
                      "rankings": "All arms share the pre-month store catalog of viewed, added or purchased products, exclude "
                       "the seed and duplicates, and return ten items or all return empty. Both fill arms retain direct ranks "
                       "with at least two distinct supporting training visitors and append their own training popular list.",
                      "metrics": "HR@10 and MRR@10 score the first matching rank over all labelled visitors. All three "
                       "pairwise comparisons use exactly that roster and 2,000 paired visitor bootstrap draws."},
            "store_catalog_reference": STORE_REFERENCE.relative_to(ROOT).as_posix(), "months": months,
            "limits": "Observed transaction events are historical. Exposure, incremental purchases, stock at checkout "
                      "and revenue effects are unobserved. These outcomes use development visitors only.",
            "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = study()
    if args.check:
        if json.loads(OUTPUT.read_bytes()) != result:
            raise SystemExit("Frozen first-cart to next-purchase results differ")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, item in result["months"].items():
        print(month, item["eligible_first_carts"], item["with_other_purchased_items"],
              {arm: item["arms"][arm]["hits_at_10"] for arm in ARMS})


if __name__ == "__main__":
    main()
