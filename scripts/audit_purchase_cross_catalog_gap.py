"""Summarize the August purchase queries outside the existing training product catalog."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts.audit_purchase_fallback_misses import OUTPUT as MISSES
from scripts.c1_demo_model import RELEASE, SUPPORT, read_counts
from scripts.compare_purchase_fallbacks import OUTPUT as EARLIER
from scripts.evaluate_cart_recommendations import DB, ROOT, WINDOWS, digest_row
from scripts.evaluate_purchase_category_to_item import CROSS, OUTPUT as POLICY, study_month
from scripts.verify_local_purchase_cross_category import OUTPUT as HTTP


OUTPUT = ROOT / 'reports/mainline/purchase_cross_catalog_gap_20261201.json'
MONTH = '2015-08'


def study():
    policy = json.loads(POLICY.read_bytes())['months'][MONTH]
    http = json.loads(HTTP.read_bytes())
    source = next(r for r in json.loads((ROOT / RELEASE).read_bytes())['sources'] if r['path'] == SUPPORT)
    support = ROOT / SUPPORT
    with support.open('rb') as stream:
        if support.stat().st_size != source['bytes'] or sha256(stream.read()).hexdigest() != source['sha256']:
            raise ValueError('Training browse catalog differs from the service release')
    registry = set(read_counts(support, 'support'))
    counts, gained_sources, lost_sources = Counter(), Counter(), Counter()
    visitors, seeds = set(), set()
    proof = sha256()

    def observe(*, key, when, category, targets, baseline, candidate, old, new, **_):
        counts['scored'] += 1
        seed = str(key[2])
        if seed in registry:
            counts['served_baseline_hits'] += old is not None
            counts['served_candidate_hits'] += new is not None
            return
        if any(source == 'cobuy' for _, source in baseline):
            raise ValueError('An out-of-catalog seed has a direct training purchase pair')
        visitors.add(key[0])
        seeds.add(seed)
        cross = sum(source == CROSS for _, source in candidate)
        counts.update({'outside': 1, 'known_category': category is not None, 'used_cross': cross > 0,
                       'cross_seats': cross, 'baseline_hits': old is not None, 'candidate_hits': new is not None})
        counts[old is not None, new is not None] += 1
        if old is None and new is not None:
            gained_sources[candidate[new - 1][1]] += 1
        if new is None and old is not None:
            lost_sources[baseline[old - 1][1]] += 1
        digest_row(proof, [key, when, sorted(targets, key=int), category, baseline, candidate, old, new])

    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        # BasketDemoModel.item_ids is exactly distinct training cart items union distinct training purchase items.
        registry.update(row[0] for row in db.execute("""
            SELECT DISTINCT i FROM qualified WHERE role='train' AND e IN ('addtocart','transaction') AND t>=? AND t<?
        """, WINDOWS['train']))
        archive = json.loads(EARLIER.read_bytes())['months'][MONTH]
        misses = json.loads(MISSES.read_bytes())['months'][MONTH]
        rebuilt = study_month(db, MONTH, archive, misses, policy['frozen_purchase_counts_and_categories_sha256'],
                              observe=observe)
    if (rebuilt != policy or counts['scored'] != http['scorable_august_queries_compared_at_transaction_time']
            or counts['outside'] != http['historical_queries_http_404_also_absent_from_original_product_catalog']
            or len(seeds) != http['distinct_outside_catalog_seeds_http_404']
            or counts['scored'] - counts['outside'] != http['historical_queries_http_200_with_matching_rankings_and_support']
            or counts['served_baseline_hits'] + counts['baseline_hits'] != policy['paired']['baseline']['hits_at_10']
            or counts['served_candidate_hits'] + counts['candidate_hits'] != policy['paired']['candidate']['hits_at_10']):
        raise ValueError('The August rankings or original HTTP eligibility counts differ')
    return {
        'scope': 'August 2015 retrospective same-transaction development queries outside both training catalogs. '
                 'One distinct seed per visitor-transaction with at least one other purchased item.',
        'source_reports': [p.relative_to(ROOT).as_posix() for p in (POLICY, HTTP)],
        'registry': 'Exact IDs from the released pre-August C1 session-support file plus distinct qualifying training cart or purchase items.',
        'scorable_roster': counts['scored'], 'original_http_200': counts['scored'] - counts['outside'],
        'original_http_404': counts['outside'], 'distinct_outside_catalog_items': len(seeds), 'distinct_visitors': len(visitors),
        'queries_with_known_seed_category': counts['known_category'],
        'queries_with_unknown_seed_category': counts['outside'] - counts['known_category'],
        'known_seed_category_without_cross_seats': counts['known_category'] - counts['used_cross'],
        'queries_using_cross_seats': counts['used_cross'], 'cross_seats': counts['cross_seats'],
        'baseline_top_ten_hits': counts['baseline_hits'], 'candidate_top_ten_hits': counts['candidate_hits'],
        'both_hit': counts[True, True], 'candidate_only_gained': counts[False, True],
        'baseline_only_lost': counts[True, False], 'both_missed': counts[False, False],
        'net_hits': counts['candidate_hits'] - counts['baseline_hits'],
        'historical_queries_available_via_http': {
            'queries': counts['scored'] - counts['outside'], 'baseline_top_ten_hits': counts['served_baseline_hits'],
            'candidate_top_ten_hits': counts['served_candidate_hits'],
            'net_hits': counts['served_candidate_hits'] - counts['served_baseline_hits'],
        },
        'gained_by_first_source': dict(sorted(gained_sources.items())), 'lost_by_first_source': dict(sorted(lost_sources.items())),
        'roster_rankings_targets_and_first_hits_sha256': proof.hexdigest(),
        'limits': 'Offline rankings only. The actual product endpoint still returns HTTP 404 for these queries. '
                  'No September queries, live exposures or purchases attributed to recommendations.',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('The August catalog-gap audit differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print(result['original_http_404'], result['queries_with_known_seed_category'], result['queries_using_cross_seats'],
          result['baseline_top_ten_hits'], result['candidate_top_ten_hits'], result['net_hits'])


if __name__ == '__main__':
    main()
