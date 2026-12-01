"""Test direct cart pairs as a fallback for predicting other products in the same transaction."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts import evaluate_cart_recommendations as cart
from scripts import evaluate_purchase_baskets as purchase
from scripts.basket_demo_model import CART_REPORT, PURCHASE_REPORT
from scripts.evaluate_basket_category_fill import Changes, OUTPUTS as AUGUST
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.evaluate_july_basket_category_fill import OUTPUTS as JULY
from scripts.evaluate_product_view_next_cart import MONTHS, TRAIN_START
from scripts.evaluate_single_product_category_fill import PairedQueries
from scripts.score_recommendation_acceptance import Arm
from scripts.verify_purchase_coadd_fallback import raw_reconstruction
from scripts.verify_recommendation_acceptance_august import purchase_opportunities, ranked_basket_rows


OUTPUT = ROOT / 'reports/mainline/recommendation_purchase_coadd_fallback_20261201.json'
BANDS = ('all', 'empty', 'short', 'full')


def fill_with_coadd(seed, original, neighbors):
    """Keep the purchase prefix, insert direct cart pairs, then keep the original popular order."""
    direct = sum(source == 'cobuy' for _, source in original)
    prefix, suffix = original[:direct], original[direct:]
    original_ids = {item for item, _ in original}
    if (len(original) != TOP_K or len(original_ids) != TOP_K or seed in original_ids
            or any(source != 'cobuy' for _, source in prefix) or any(source != 'popular' for _, source in suffix)):
        raise ValueError('Invalid original purchase prefix, popularity suffix, seed, or number of unique slots')
    slots = list(prefix)
    used = {seed, *(item for item, _ in prefix)}
    for item in neighbors:
        if len(slots) == TOP_K:
            break
        if item not in used:
            slots.append((item, 'coadd'))
            used.add(item)
    coadd_count = len(slots) - direct
    # Inserting unique products cannot require a popular item below the old ten.
    slots.extend((item, source) for item, source in suffix if item not in used)
    return slots[:TOP_K], direct, coadd_count


class Group:
    def __init__(self):
        self.visitors = set()
        self.changes = {'all_opportunities': Changes(), 'scorable': Changes()}
        self.insertions = {name: Counter() for name in self.changes}
        self.paired = PairedQueries()

    def add(self, visitor, original, candidate, direct, added, targets, before, after):
        self.visitors.add(visitor)
        for scope in ('all_opportunities', 'scorable') if targets else ('all_opportunities',):
            self.changes[scope].add(original, candidate, direct)
            self.insertions[scope]['queries_with_coadd_seats'] += int(added > 0)
            self.insertions[scope]['coadd_seats'] += added
        if targets:
            changed = any(a[0] != b[0] for a, b in zip(original, candidate, strict=True))
            self.paired.add(visitor, before, after, changed)

    def report(self):
        return {'all_opportunity_visitors': len(self.visitors),
                'changes': {scope: {**changes.report(), **dict.fromkeys(('queries_with_coadd_seats', 'coadd_seats'), 0),
                                    **self.insertions[scope]} for scope, changes in self.changes.items()},
                'paired': self.paired.report()}


def evaluate(rows, cart_neighbors, *, on_query=None):
    groups = {band: Group() for band in BANDS}
    baseline, alternative = Arm(), Arm()
    original_signature, candidate_signature = sha256(), sha256()
    seen = set()
    for key, targets, original, _ in rows:
        if key in seen:
            raise ValueError('Duplicate same-transaction query')
        seen.add(key)
        visitor, _, seed_key = key
        seed = str(seed_key)
        candidate, direct, added = fill_with_coadd(seed, original, cart_neighbors.get(seed, ()))
        old = baseline.add(original, targets)
        new = alternative.add(candidate, targets)
        if on_query is not None and targets:
            on_query(seed, targets, original, candidate, direct, added, old, new)
        digest_row(candidate_signature, [key, sorted(targets or (), key=int), original, candidate])
        if targets:
            for rank, (item, source) in enumerate(original, 1):
                digest_row(original_signature, [len(baseline.ranks), rank, item, source])
        band = 'empty' if direct == 0 else 'full' if direct == TOP_K else 'short'
        for name in ('all', band):
            groups[name].add(visitor, original, candidate, direct, added, targets, old, new)
    return {'all_opportunities': len(seen), 'scorable_queries': len(baseline.ranks),
            'arms': {'purchase_popular_fill': baseline.summary(len(seen))[0],
                     'purchase_then_coadd_then_popular': alternative.summary(len(seen))[0]},
            'by_original_direct_purchase_list': {key: group.report() for key, group in groups.items()},
            'existing_scorable_ranks_and_sources_sha256': original_signature.hexdigest(),
            'paired_query_targets_slots_sources_sha256': candidate_signature.hexdigest()}


def study_month(db, month, *, on_query=None):
    role, start, end = MONTHS[month]
    window = (TRAIN_START, start)
    train, counts = purchase.build_baskets(purchase.purchase_rows(db, 'train', window=window))
    purchase_pairs, popularity, support = purchase.build_lists(train)
    adds = cart.build_model(cart.activity_rows(db, 'train', *window))
    development, _ = purchase.build_baskets(purchase.purchase_rows(db, role, window=(start, end)))
    if {row[:2] for row in train}.intersection(row[:2] for row in development):
        raise ValueError('A visitor-transaction group overlaps training and development')
    july = month == '2015-07'
    ref_path = JULY['purchase'] if july else AUGUST['purchase']
    reference = json.loads(ref_path.read_bytes())
    cart_path = JULY['cart'] if july else ROOT / CART_REPORT
    buy_path = ref_path if july else ROOT / PURCHASE_REPORT
    fit_key = 'original_pair_training' if july else 'training'
    if (json.loads(cart_path.read_bytes())[fit_key] != adds.training
            or json.loads(buy_path.read_bytes())[fit_key] != {**counts, **support}):
        raise ValueError('Original purchase or cart pair training disagrees with the frozen model')
    all_rows, scored_rows = sha256(), sha256()
    opportunities = purchase_opportunities(development, purchase_pairs, popularity)
    result = evaluate(ranked_basket_rows(opportunities, 'cobuy', all_rows, scored_rows), adds.neighbors,
                      on_query=on_query)
    raw = raw_reconstruction(db, month)
    if raw != {'coverage_queries': result['all_opportunities'], 'scorable_queries': result['scorable_queries'],
               'qualifying_cobuy_pairs_sha256': support['qualified_pairs_sha256'],
               'qualifying_coadd_pairs_sha256': adds.training['qualifying_pairs_sha256'],
               'original_opportunities_targets_and_ranks_sha256': all_rows.hexdigest(),
               'paired_query_targets_slots_sources_sha256': result['paired_query_targets_slots_sources_sha256']}:
        raise ValueError('Independent raw pair tables, roster or emitted rankings do not agree')
    roster = reference['development_roster']
    if (all_rows.hexdigest() != roster['all_queries_targets_and_rankings_sha256']
            or ('scorable_queries_targets_and_rankings_sha256' in roster
                and scored_rows.hexdigest() != roster['scorable_queries_targets_and_rankings_sha256'])
            or result['existing_scorable_ranks_and_sources_sha256'] != reference['existing_scorable_ranks_and_sources_sha256']
            or result['arms']['purchase_popular_fill'] != reference['arms']['popular_fill']
            or result['all_opportunities'] != reference['all_opportunities']
            or result['scorable_queries'] != reference['scorable_queries']):
        raise ValueError('A frozen original purchase ranking, roster, source or metric differs')
    return {'month': month, 'training_utc_ms_start_inclusive_end_exclusive': list(window),
            'development_utc_ms_start_inclusive_end_exclusive': [start, end],
            'frozen_reference_reports': {key: path.relative_to(ROOT).as_posix() for key, path in
                                         [('same_transaction_roster', ref_path), ('purchase_fit', buy_path), ('cart_fit', cart_path)]},
            'qualified_training_pairs': {'cobuy': support['qualified_pairs'], 'coadd': adds.training['qualifying_pairs']},
            'independent_raw_ledger_check': raw, **result}


def study():
    uri = (ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        months = {month: study_month(db, month) for month in MONTHS}
    return {'role': 'Retrospective same-transaction development backtest, July and August 2015',
            'rules': {
                'unit': 'Each distinct visitor, transaction and seed item is one coverage opportunity. Score every other distinct item in the same transaction together. A single-item transaction counts only for coverage.',
                'models': 'Both arms start with all original direct purchase ranks. The candidate next takes direct same-session cart neighbors of this seed. Both finish with original training purchase popularity, skipping the seed and duplicate items.',
                'training': 'Only pre-month events. Purchase pairs share a visitor-transaction group; cart pairs share a view/cart session defined by gaps of at most 30 minutes. Both require at least two distinct supporting visitors and use descending support then ascending numeric item ID. Popularity counts training visitor-transaction groups containing each item.',
                'changes': 'Ordered list and membership changes compare product IDs. Cart seats can have a new source without changing product membership or order. Bands use the original direct purchase list before any filling.',
                'uncertainty': 'Each query scores its earliest matching rank. Two thousand paired percentile bootstrap draws resample whole visitors in numeric key order with replacement and preserve every query for each sampled visitor. HR and MRR differences are candidate minus baseline.',
                'independent_check': 'Train a second pair graph from valid raw events and rank the same raw transaction groups independently. Compare both complete support hashes and each roster, target, item, rank and source against the production evaluators.'},
            'months': months, 'formal_acceptance': 'pending independent roster', 'formal_scored_queries': 0,
            'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
            'limits': 'A basket has no within-transaction purchase order. Scores measure retrospective recovery of other observed items. Recommendation exposure, conversion effects and revenue are unobserved.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Same-transaction coadd fallback differs from the published report')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, row in result['months'].items():
        pair = row['by_original_direct_purchase_list']['all']['paired']
        print(month, pair['scored_queries'], pair['candidate_only_gained'], pair['baseline_only_lost'], pair['net_hits'])


if __name__ == '__main__':
    main()
