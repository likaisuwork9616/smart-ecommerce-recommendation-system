"""Keep the frozen direct basket ranking and test category popularity before global fill."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
import math
import sqlite3

from scripts.evaluate_cart_popular_fill import compare, popular_fill
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, WINDOWS, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_single_product_category_fill import PairedQueries, warm_fallback
from scripts.score_recommendation_acceptance import Arm, FREEZE
from scripts.verify_recommendation_acceptance_august import cart_rows, purchase_rows


SCENARIOS = {'cart': ('coadd', cart_rows, 'all_cart_opportunities'), 'purchase': ('cobuy', purchase_rows, 'all_item_occurrences')}
OUTPUTS = {name: ROOT / f'reports/mainline/recommendation_{name}_category_fill_20261201.json' for name in SCENARIOS}


def training_lists(db, scenario, bounds=WINDOWS['train']):
    if not WINDOWS['train'][0] <= bounds[0] < bounds[1] <= WINDOWS['train'][1]:
        raise ValueError('Basket category fitting must stay within the frozen training period')
    if scenario == 'cart':
        source = "SELECT i FROM qualified WHERE role='train' AND e='addtocart' AND t>=? AND t<?"
    else:
        source = "SELECT DISTINCT v,x,i FROM qualified WHERE role='train' AND e='transaction' AND t>=? AND t<?"
    sql = f'SELECT i,COUNT(*) AS n FROM ({source}) GROUP BY i ORDER BY n DESC, CAST(i AS INTEGER)'
    cutoff = bounds[1]
    popular = []
    categories = defaultdict(list)
    ranks, labels = hashlib.sha256(), hashlib.sha256()
    n_items = total = known = 0
    for item, n in db.execute(sql, bounds):
        category = category_as_of(db, item, cutoff)[0]
        digest_row(ranks, [item, n])
        digest_row(labels, [item, n, category])
        n_items += 1
        total += n
        known += category is not None
        if len(popular) <= TOP_K:
            popular.append(item)
        if category is not None and len(categories[category]) <= TOP_K:
            categories[category].append(item)
    return popular, categories, {
        'distinct_items': n_items, 'observed_events_or_basket_item_occurrences': total,
        'items_with_known_training_category': known, 'categories_with_candidates': len(categories),
        'ranked_item_counts_sha256': ranks.hexdigest(), 'ranked_item_counts_and_categories_sha256': labels.hexdigest(),
    }


def category_ranking(seed, original, direct_source, popular, category_items):
    direct = [item for item, source in original if source == direct_source]
    base_items = tuple(item for item, _ in original)
    global_list = [item for item in popular if item != seed][:TOP_K]
    if list(original) != popular_fill(direct, global_list, original=direct_source):
        raise ValueError('Rebuilt basket popularity or direct prefix differs from the archived ranking')
    mixed, n_category = warm_fallback(seed, base_items, len(direct), category_items)
    sources = [direct_source] * len(direct) + ['category'] * n_category + ['popular'] * (TOP_K - len(direct) - n_category)
    if len(set(mixed)) != TOP_K or seed in mixed or mixed[:len(direct)] != tuple(direct):
        raise ValueError('A basket category list broke the original direct prefix, seed exclusion or coverage')
    return list(zip(mixed, sources, strict=True)), len(direct)


class Changes:
    def __init__(self):
        self.counts = Counter()
        self.by_rank = Counter()

    def add(self, original, new, direct):
        old_items = [item for item, _ in original]
        new_items = [item for item, _ in new]
        changed = old_items != new_items
        self.counts['queries'] += 1
        self.counts['changed_ordered_lists'] += changed
        self.counts['same_members_different_order'] += changed and set(old_items) == set(new_items)
        self.counts['changed_membership'] += set(old_items) != set(new_items)
        self.counts['protected_direct_slots'] += direct
        for rank, (old, replacement) in enumerate(zip(old_items, new_items, strict=True), 1):
            self.by_rank[rank] += old != replacement

    def report(self):
        return {**{key: self.counts[key] for key in ('queries', 'changed_ordered_lists', 'changed_membership',
                                                      'same_members_different_order', 'protected_direct_slots')},
                'changed_item_at_rank_1_to_10': [self.by_rank[i] for i in range(1, TOP_K + 1)]}


def evaluate(rows, direct_source, popular, by_category, query_time, category_lookup, *, on_scorable=None):
    baseline, candidate = Arm(), Arm()
    seen = set()
    all_changes, scored_changes = Changes(), Changes()
    paired = {band: PairedQueries() for band in ('all', 'empty', 'short', 'full')}
    first_rank_digest, rank_digest = hashlib.sha256(), hashlib.sha256()
    labelled_slots = Counter()
    for key, targets, original, _ in rows:
        if key in seen:
            raise ValueError('Duplicate original basket query key')
        seen.add(key)
        visitor, _, seed_id = key
        seed = str(seed_id)
        when = query_time(key)
        direct = sum(source == direct_source for _, source in original)
        category = category_lookup(seed, when) if direct < TOP_K else None
        new, direct = category_ranking(seed, original, direct_source, popular, by_category.get(category, ()))
        old_rank = baseline.add(original, targets)
        new_rank = candidate.add(new, targets)
        all_changes.add(original, new, direct)
        digest_row(rank_digest, [key, when, sorted(targets or (), key=int), category, original, new])
        if targets is None:
            continue
        if on_scorable is not None:
            on_scorable(key, targets, original, new, old_rank, new_rank)
        scored_changes.add(original, new, direct)
        index = len(baseline.ranks)
        for rank, (item, source) in enumerate(original, 1):
            labelled_slots[source] += 1
            digest_row(first_rank_digest, [index, rank, item, source])
        group = 'empty' if not direct else 'full' if direct == TOP_K else 'short'
        changed = [item for item, _ in original] != [item for item, _ in new]
        for band in ('all', group):
            paired[band].add(visitor, old_rank, new_rank, changed)
    coverage = len(seen)
    return {
        'all_opportunities': coverage, 'scorable_queries': len(baseline.ranks),
        'arms': {'popular_fill': baseline.summary(coverage)[0], 'category_fill': candidate.summary(coverage)[0]},
        'rank_changes': {'all_opportunities': all_changes.report(), 'scorable': scored_changes.report(),
                         'paired_first_hit_changes': compare(baseline.ranks, candidate.ranks)},
        'paired_by_original_direct_list': {band: pair.report() for band, pair in paired.items()},
        'existing_slots_on_scorable_by_source': dict(sorted(labelled_slots.items())),
        'existing_scorable_ranks_and_sources_sha256': first_rank_digest.hexdigest(),
        'all_category_and_original_rankings_sha256': rank_digest.hexdigest(),
    }


def study(scenario, *, on_scorable=None):
    direct, reader, all_key = SCENARIOS[scenario]
    reference_path = ROOT / f'reports/stage13/retailrocket_{scenario}_popular_fill_201508.json'
    reference = json.loads(reference_path.read_bytes())
    old = reference['scorable']
    original = json.loads((ROOT / reference['baseline_report']).read_bytes())['training']
    roster = json.loads(FREEZE.read_bytes())['scenarios'][scenario]['development_roster']
    start, end = WINDOWS['validation']
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        popular, categories, training = training_lists(db, scenario)
        if scenario == 'cart':
            if (training['ranked_item_counts_sha256'] != original['popular_counts_sha256']
                    or training['observed_events_or_basket_item_occurrences'] != original['events']['addtocart']):
                raise ValueError('Cart popularity differs from the frozen training counts')
            query_time = lambda key: key[1]
        else:
            if (training['distinct_items'] != original['distinct_items']
                    or training['observed_events_or_basket_item_occurrences'] != original['item_occurrences_in_transaction_groups']):
                raise ValueError('Purchase popularity differs from the frozen transaction training counts')
            clocks = {(int(v), int(x)): t for v, x, t in db.execute("""
                SELECT v,x,MIN(t) FROM qualified WHERE role='validation' AND e='transaction' AND t>=? AND t<? GROUP BY v,x
            """, (start, end))}
            query_time = lambda key: clocks[key[:2]]
        result = evaluate(reader(db, roster, start, end), direct, popular, categories, query_time,
                          lambda seed, when: category_as_of(db, seed, when)[0], on_scorable=on_scorable)
    previous = result['arms']['popular_fill']
    if (result['all_opportunities'] != reference[all_key]['queries'] or result['scorable_queries'] != old['queries']
            or result['existing_scorable_ranks_and_sources_sha256'] != old['mixed_query_slot_item_and_source_sha256']
            or result['existing_slots_on_scorable_by_source'] != old['popular_fill_slots_by_source']
            or previous['first_hits_by_source'] != old['popular_fill_first_hits_by_source']
            or previous['first_hit_counts_rank_1_to_10'] != old['arms']['popular_fill']['first_hit_counts_rank_1_to_10']
            or previous['hit_queries'] != old['arms']['popular_fill']['hit_queries']
            or not math.isclose(previous['mrr_at_10'], old['arms']['popular_fill']['mrr_at_10'], abs_tol=1e-14)):
        raise ValueError('Original full popularity-fill model or scoring differs from the frozen scenario')
    return {
        'role': 'August 2015 retrospective development backtest', 'scenario': scenario,
        'frozen_original_report': reference_path.relative_to(ROOT).as_posix(), 'development_roster': roster,
        'utc_windows_start_inclusive_end_exclusive': reference['windows_utc_start_inclusive_end_exclusive'],
        'rules': {
            'unit_and_target': ('Each distinct seed item at an add-to-cart timestamp; score all other items in the immediately following cart timestamp of the same view/add session.'
                                if scenario == 'cart' else 'Each distinct seed item of a visitor and transaction group; score every other distinct item in that same group, without temporal ordering.'),
            'query_category_time': ('Strictly before the seed add-to-cart timestamp.' if scenario == 'cart' else
                                    'Strictly before the earliest recorded timestamp of the visitor and transaction group, shared by every seed in that group.'),
            'popularity': ('Training add-to-cart event count.' if scenario == 'cart' else
                           'Number of distinct training visitor-transaction groups containing each product.'),
            'alternative': 'Keep all original direct co-pair ranks; insert distinct items from the exact same category in descending frozen scenario popularity, breaking ties by smaller numeric item ID, and then retain eligible items in original global order. Always exclude the seed and duplicate items.',
            'categories': 'Candidate categories use the latest property version strictly before the training cutoff. A query uses the version strictly before its anchor. Missing, unknown, conflicting and orphan versions have no matches.',
            'scope': 'Coverage and ordered list changes include every original opportunity; scoring needs at least one recorded other target. Compare earliest matching rank and resample whole visitors with all their labelled queries, in the original numeric visitor order.',
        }, 'training': training, **result, 'formal_acceptance': 'pending independent roster',
        'formal_scored_queries': 0, 'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', choices=SCENARIOS, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study(args.scenario)
    output = OUTPUTS[args.scenario]
    if args.check:
        if report != json.loads(output.read_bytes()):
            raise SystemExit('Recomputed basket category results differ from the published report')
    else:
        output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print(args.scenario, report['scorable_queries'], {arm: row['hit_queries'] for arm, row in report['arms'].items()})


if __name__ == '__main__':
    main()
