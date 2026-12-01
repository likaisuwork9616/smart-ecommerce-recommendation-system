"""Count distinct products and repeated ranking opportunities in the frozen June–August G/W development packets."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.audit_category_visitor_concentration import ORIGINAL, PACKETS, current_manifest
from scripts.score_product_page_category_development import (
    DIRECT, FREEZE, MONTHS, ROOT, SOURCES, TOP_K, load_freeze, reference_for, score_packet,
)
from scripts.score_recommendation_acceptance import packet_rows


OUTPUT = ROOT / 'reports/mainline/recommendation_product_page_catalog_coverage_20261201.json'
ARMS = {'G': 'baseline', 'W': 'candidate'}


def head(frequencies, k):
    counts = sorted(frequencies.values(), reverse=True)
    used = min(k, len(counts))
    slots, total = sum(counts[:used]), sum(counts)
    cutoff = counts[used - 1] if used else None
    return {'items_counted': used, 'slot_occurrences': slots, 'share_of_slots': slots / total if total else None,
            'cutoff_occurrences_per_item': cutoff, 'items_tied_at_cutoff': counts.count(cutoff) if used else 0}


class ProductOpportunities:
    def __init__(self):
        self.seeds = {'cold': set(), 'warm': set()}
        self.counts = {arm: {source: Counter() for source in SOURCES} for arm in ARMS}
        self.queries = 0

    def observe(self, row):
        self.queries += 1
        self.seeds[row['temperature']].add(row['seed'])
        for arm, field in ARMS.items():
            counters = self.counts[arm]
            for item, source in row[field]:
                counters[source][item] += 1

    def report(self, catalog_size):
        if self.seeds['cold'] & self.seeds['warm'] or self.counts['G'][DIRECT] != self.counts['W'][DIRECT]:
            raise ValueError('Seed temperature or direct co-view allocations changed across the frozen policies')
        all_items = {}
        arms = {}
        for arm, by_source in self.counts.items():
            totals = Counter()
            for counts in by_source.values():
                totals.update(counts)
            slots = totals.total()
            if slots != TOP_K * self.queries or len(totals) > catalog_size:
                raise ValueError('Arm slot total or catalog size differs from the frozen population')
            all_items[arm] = set(totals)
            arms[arm] = {'slot_occurrences': slots, 'distinct_ranked_products': len(totals),
                         'fraction_of_training_catalog_ever_ranked': len(totals) / catalog_size,
                         'top_10': head(totals, 10), 'top_100': head(totals, 100), 'by_source': {}}
            for source, counts in by_source.items():
                n = counts.total()
                arms[arm]['by_source'][source] = {'slot_occurrences': n, 'share_of_arm_slots': n / slots if slots else None,
                                                 'distinct_ranked_products': len(counts), 'top_10_within_source': head(counts, 10),
                                                 'top_100_within_source': head(counts, 100)}
        g, w = all_items['G'], all_items['W']
        return {'scored_queries': self.queries, 'distinct_input_seeds': len(self.seeds['cold']) + len(self.seeds['warm']),
                'distinct_cold_input_seeds': len(self.seeds['cold']), 'distinct_warm_input_seeds': len(self.seeds['warm']),
                'trained_view_products': catalog_size, 'arms': arms,
                'distinct_product_overlap': {'G_only': len(g - w), 'W_only': len(w - g), 'both': len(g & w), 'union': len(g | w)}}


def study(packet_root=PACKETS):
    freeze = load_freeze()
    frozen_scores = json.loads(ORIGINAL.read_bytes())['months']
    months = {}
    for month in MONTHS:
        spec = freeze['development_months'][month]
        reference = reference_for(month, spec)
        training = reference['training']['category_popularity'] if month == '2015-06' else reference['training']
        path = current_manifest(packet_root, month, freeze).resolve()
        manifest = path.read_bytes()
        descriptor = json.loads(manifest)['pairs']
        replay_month, scores = score_packet(path, freeze)
        if replay_month != month or scores != frozen_scores[month] or path.read_bytes() != manifest:
            raise ValueError('Paired query roster or rankings differ from the previously published development scores')
        # Re-read only this authenticated packet; packet_rows verifies the same pinned bytes at EOF.
        counter = ProductOpportunities()
        with packet_rows(path, descriptor) as stream:
            for row in stream:
                counter.observe(row)
        if counter.queries != scores['with_ten_in_both_arms']:
            raise ValueError('Opportunity denominator differs from the independently checked paired scores')
        current = counter.report(training['trained_view_items'])
        months[month] = {**current, 'distinct_visitors': scores['paired']['all']['distinct_visitors'],
                         'verification': {'paired_file_sha256': descriptor['sha256'],
                                          'single_page_roster_sha256': scores['single_page_roster_sha256'],
                                          'temperature_sha256': scores['query_temperature_sha256'],
                                          'ordered_rankings_sources_and_first_hits_sha256': scores['fallback_rankings_first_hits_and_sources_sha256'],
                                          'training_catalog_sha256': spec['training_catalog_sha256']}}
    return {'study': 'Distinct products and concentration of ranked slots across all frozen single-product development queries',
            'contract': FREEZE.relative_to(ROOT).as_posix(), 'paired_score_reference': ORIGINAL.relative_to(ROOT).as_posix(),
            'rules': {'opportunity': 'One appearance on a ten-item list for one historical query. Each item occurs at most once per list. '
                                      'Repeated visits count again. These are offline ranking opportunities, not logged impressions.',
                      'G': 'Training-period global popularity for cold seeds; original C1 direct ranks followed by global popularity for warm seeds.',
                      'W': 'Preserve direct co-view ranks; then use same-category popularity followed by global popularity.',
                      'denominator': 'All distinct items with a qualified training-period view in the frozen monthly catalog. '
                                     'The seed may be outside this catalog. Coverage uses distinct recommended products, not seed counts.',
                      'head': 'Take exactly min(K, observed products) in descending appearance count. Only counts are used. '
                              'Choosing different products tied at the boundary cannot change the sum. The reported tie count includes all '
                              'products at the boundary frequency. Source-specific fractions use slots for that source as their denominator.',
                      'source_overlap': 'One product can appear from different sources across different queries.'},
            'months': months, 'new_fits': 0, 'formal_scored_queries': 0, 'reserved_test': 'locked', 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packet-root', type=Path, default=PACKETS)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    data = study(args.packet_root)
    if args.check:
        if data != json.loads(OUTPUT.read_bytes()):
            raise ValueError('Published product coverage or slot concentration differs')
    else:
        OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, result in data['months'].items():
        print(month, result['scored_queries'], {arm: r['distinct_ranked_products'] for arm, r in result['arms'].items()})


if __name__ == '__main__':
    main()
