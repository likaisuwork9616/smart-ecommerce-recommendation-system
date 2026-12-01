"""Classify the targets of every three-list purchase miss by pre-month training evidence."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
from itertools import combinations, groupby
import json
from operator import itemgetter
import sqlite3

from scripts import evaluate_cart_recommendations as cart
from scripts import evaluate_purchase_baskets as purchase
from scripts.audit_retailrocket_cart_support import cart_sessions
from scripts.compare_purchase_fallbacks import OUTPUT as JULY_AUGUST
from scripts.evaluate_basket_category_fill import category_ranking, training_lists
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_june_purchase_fallbacks import JUNE, MAY, OUTPUT as JUNE_REPORT
from scripts.evaluate_product_view_next_cart import MONTHS, TRAIN_START
from scripts.evaluate_purchase_coadd_fallback import OUTPUT as COADD_REPORT, fill_with_coadd
from scripts.verify_purchase_coadd_fallback import pair_table
from scripts.verify_recommendation_acceptance_august import purchase_opportunities, ranked_basket_rows


OUTPUT = ROOT / 'reports/mainline/recommendation_purchase_fallback_misses_20261201.json'
PERIODS = {'2015-06': ('train', *JUNE), **MONTHS}
LEVELS = ('purchased', 'cart_no_purchase', 'view_only', 'unseen')
SIGNALS = ('any_cobuy_pair', 'cobuy_at_least_two_visitors', 'coadd_at_least_two_visitors',
           'frozen_cobuy_top_ten', 'frozen_coadd_top_ten')


def pair_key(left, right):
    return (left, right) if int(left) < int(right) else (right, left)


def historical_level(item, catalogs):
    return next((i for i, catalog in enumerate(catalogs) if item in catalog), 3)


def pair_signals(evidence):
    """One query can have several signals. Count any matching target once per signal."""
    return dict(zip(SIGNALS, (any(row[2] >= 1 for row in evidence), any(row[2] >= 2 for row in evidence),
                              any(row[3] >= 2 for row in evidence), any(row[4] for row in evidence),
                              any(row[5] for row in evidence)), strict=True))


class Stratum:
    def __init__(self):
        self.queries = 0
        self.visitors = set()
        self.targets = set()
        self.target_counts = Counter()
        self.any_signals = Counter()
        self.purchased_signals = Counter()

    def add(self, visitor, evidence):
        self.queries += 1
        self.visitors.add(visitor)
        self.targets.update(row[0] for row in evidence)
        self.target_counts.update(row[1] for row in evidence)
        self.any_signals.update(pair_signals(evidence))
        self.purchased_signals.update(pair_signals([row for row in evidence if row[1] == 0]))

    def report(self, all_misses, scored):
        return {'queries': self.queries, 'distinct_visitors': len(self.visitors),
                'share_of_all_triple_misses': self.queries / all_misses if all_misses else None,
                'share_of_all_scorable_queries': self.queries / scored if scored else None,
                'distinct_target_items': len(self.targets), 'target_occurrences': self.target_counts.total(),
                'target_occurrences_by_own_evidence': {name: self.target_counts[i] for i, name in enumerate(LEVELS)},
                'queries_with_any_target_pair_signal': {s: self.any_signals[s] for s in SIGNALS},
                'queries_with_purchased_target_pair_signal': {s: self.purchased_signals[s] for s in SIGNALS}}


class MissAudit:
    def __init__(self, catalogs, buy_votes, cart_votes, buy_neighbors, cart_neighbors):
        self.catalogs = catalogs
        self.buy_votes, self.cart_votes = buy_votes, cart_votes
        self.buy_neighbors, self.cart_neighbors = buy_neighbors, cart_neighbors
        self.groups = [Stratum() for _ in LEVELS]
        self.visitors = set()
        self.digest = sha256()

    def add(self, key, targets):
        if not targets:
            raise ValueError('A missed scored query requires at least one other item')
        seed = str(key[2])
        if seed in targets:
            raise ValueError('The seed is not an other-item target')
        evidence = []
        for item in sorted(targets, key=int):
            pair = pair_key(seed, item)
            evidence.append([item, historical_level(item, self.catalogs), self.buy_votes[pair], self.cart_votes[pair],
                             item in self.buy_neighbors.get(seed, ()), item in self.cart_neighbors.get(seed, ())])
        level = min(row[1] for row in evidence)
        self.groups[level].add(key[0], evidence)
        self.visitors.add(key[0])
        digest_row(self.digest, [key, level, evidence])

    def report(self, scored):
        misses = sum(group.queries for group in self.groups)
        groups = {name: group.report(misses, scored) for name, group in zip(LEVELS, self.groups, strict=True)}
        return {'triple_miss_queries': misses, 'triple_miss_visitors': len(self.visitors),
                'share_of_scorable_queries_with_triple_miss': misses / scored if scored else None,
                'by_highest_pre_month_evidence': groups, 'triple_miss_evidence_sha256': self.digest.hexdigest()}


def pre_month_training(db, cutoff):
    window = (TRAIN_START, cutoff)
    baskets, _ = purchase.build_baskets(purchase.purchase_rows(db, 'train', window=window))
    buys, popular, buy_fit = purchase.build_lists(baskets)
    buy_votes = Counter()
    for _, orders in groupby(baskets, itemgetter(0)):
        seen = set()
        for _, _, items in orders:
            seen.update(combinations(items, 2))
        buy_votes.update(seen)
    rebuilt_buys, buys_hash = pair_table(buy_votes)
    if buys_hash != buy_fit['qualified_pairs_sha256'] or rebuilt_buys != {k: list(v) for k, v in buys.items()}:
        raise ValueError('Purchase support before and after the two-visitor cutoff differs')
    event_items = {'view': Counter(), 'addtocart': Counter()}
    cart_votes = Counter()
    for _, activity in groupby(cart.activity_rows(db, 'train', *window), itemgetter(0)):
        seen = set()
        for _, _, added in cart_sessions(activity, event_items):
            seen.update(combinations(sorted(added, key=int), 2))
        cart_votes.update(seen)
    adds, adds_hash = pair_table(cart_votes)
    catalogs = (set(popular), set(event_items['addtocart']), set(event_items['view']))
    audit = MissAudit(catalogs, buy_votes, cart_votes, buys, adds)
    return audit, popular, {'cobuy': buys_hash, 'coadd': adds_hash}, {
        'training_purchase_items': len(catalogs[0]), 'training_cart_items': len(catalogs[1]),
        'training_view_items': len(catalogs[2]), 'distinct_pre_month_items_across_three_actions': len(set.union(*catalogs))}


def study_month(db, month, archived):
    role, start, end = PERIODS[month]
    audit, popularity, pair_hashes, catalogs = pre_month_training(db, start)
    if month == '2015-06':
        expected_hashes = json.loads(JUNE_REPORT.read_bytes())['independent_raw_ledger_check']
        expected_hashes = {key: expected_hashes[key + '_pairs_sha256'] for key in ('cobuy', 'coadd')}
    else:
        expected_hashes = json.loads(COADD_REPORT.read_bytes())['months'][month]['independent_raw_ledger_check']
        expected_hashes = {key: expected_hashes['qualifying_' + key + '_pairs_sha256'] for key in ('cobuy', 'coadd')}
    if pair_hashes != expected_hashes:
        raise ValueError('Pre-month supporting purchase or cart pairs differ from the verified model')
    prefix, categories, _ = training_lists(db, 'purchase', (TRAIN_START, start))
    events = purchase.purchase_rows(db, role, window=(start, end))
    baskets, _ = purchase.build_baskets(events)
    clocks = {}
    for visitor, transaction, _, time in events:
        order_key = int(visitor), int(transaction)
        clocks[order_key] = min(clocks.get(order_key, time), time)
    listings_sha = sha256()
    opportunities = purchase_opportunities(baskets, audit.buy_neighbors, popularity)
    total = scored = 0
    scored_visitors = set()
    for key, targets, original, _ in ranked_basket_rows(opportunities, 'cobuy', sha256(), sha256()):
        seed, time = str(key[2]), clocks[key[:2]]
        coadd, direct, _ = fill_with_coadd(seed, original, audit.cart_neighbors.get(seed, ()))
        category = category_as_of(db, seed, time)[0] if direct < TOP_K else None
        category_slots, _ = category_ranking(seed, original, 'cobuy', prefix, categories.get(category, ()))
        digest_row(listings_sha, [key, time, sorted(targets or (), key=int), category, original, coadd, category_slots])
        total += 1
        if not targets:
            continue
        scored += 1
        scored_visitors.add(key[0])
        if all(targets.isdisjoint(item for item, _ in slots) for slots in (original, coadd, category_slots)):
            audit.add(key, targets)
    report = audit.report(scored)
    all_orders = archived['by_original_direct_purchase_list']['all']
    if (total != archived['all_opportunities'] or scored != all_orders['scorable_queries']
            or len(scored_visitors) != all_orders['paired']['category_fill_to_coadd_fill']['distinct_visitors']
            or report['triple_miss_queries'] != all_orders['query_counts_by_hit_combination'].get('none', 0)
            or listings_sha.hexdigest() != archived['joint_slots_sources_and_targets_sha256']):
        raise ValueError('The complete three-list roster, rankings or missed population differs')
    return {'training_utc_ms_start_inclusive_end_exclusive': [TRAIN_START, start],
            'development_utc_ms_start_inclusive_end_exclusive': [start, end],
            'all_opportunities': total, 'all_opportunity_visitors': all_orders['all_opportunity_visitors'],
            'scorable_queries': scored, 'scorable_visitors': len(scored_visitors), 'pre_month_catalogs': catalogs,
            'frozen_pair_sha256': pair_hashes, 'joint_slots_sources_and_targets_sha256': listings_sha.hexdigest(),
            **report}


def study():
    june = json.loads(JUNE_REPORT.read_bytes())
    if tuple(june['training_utc_ms_start_inclusive_end_exclusive']) != MAY:
        raise ValueError('Unexpected June fit window')
    archives = {'2015-06': june['june'], **json.loads(JULY_AUGUST.read_bytes())['months']}
    uri = (ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        results = {m: study_month(db, m, archives[m]) for m in PERIODS}
    return {'role': 'Diagnostic of missed same-transaction targets in the June, July and August 2015 development sets',
            'frozen_three_list_reports': [path.relative_to(ROOT).as_posix() for path in (JUNE_REPORT, JULY_AUGUST)],
            'unit': 'One distinct seed per visitor and transaction with at least one other item. Include a query only when none of the three existing top tens contains any other target.',
            'evidence': 'Read only the original training interval from May 4 UTC up to but strictly before the evaluated month. A query belongs to the strongest pre-month evidence of any target: purchase, cart without purchase, view without purchase or cart, or no observation in these three actions. Each individual target occurrence also receives its own evidence level. The same item may occur in several queries.',
            'pair_signals': 'Support counts distinct visitors with the pair in a single transaction or cart session. An observed purchase pair can have just one visitor. Qualifying full-graph support (at least two) includes pairs beyond the top ten. Frozen top-ten signals refer to the standalone direct graph before either fill. An inserted cart list can truncate those direct cart neighbors. Each signal counts a query once and signals overlap. Purchased-target signals restrict the matched item itself to the purchase catalog.',
            'denominators': 'The four query strata partition the triple misses. Visitor counts and distinct target products can overlap across strata. Percentages use all triple misses or all scored same-transaction queries of the stated month.',
            'months': results, 'limits': 'Historical catalog or pair membership establishes training evidence, not an actual displayed rank or an observed effect on sales. Later events and the reserved September set are excluded.',
            'new_models_or_candidates': 0, 'formal_scored_queries': 0, 'reserved_test': 'locked', 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Purchase miss evidence differs from the published report')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for m, row in result['months'].items():
        print(m, row['triple_miss_queries'], {g:s['queries'] for g,s in row['by_highest_pre_month_evidence'].items()})


if __name__ == '__main__':
    main()
