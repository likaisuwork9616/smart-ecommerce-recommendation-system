"""Read only published aggregates to build the public cart-time cross-purchase comparison."""
import argparse
import json
from math import isclose
from pathlib import Path

from scripts.export_first_cart_purchase_summary import REPORT as ORIGINAL, month_summary


ROOT = Path(__file__).resolve().parents[1]
CROSS = ROOT / 'reports/mainline/recommendation_first_cart_cross_purchase_20261201.json'
AUDIT = ROOT / 'reports/mainline/first_cart_cross_gain_audit_20261201.json'
OUTPUT = ROOT / 'docs/view-to-cart/cross-purchase-summary.json'
MONTHS = ('2015-07', '2015-08')


def build(original, cross, audit):
    for report, formal, sealed in ((original,'formal_scored_visitors','reserved_test_ranked_queries'),
                                   (cross,'formal_scored_visitors','reserved_test_ranked_queries'),
                                   (audit,'formal_queries','reserved_test_queries')):
        if set(report['months']) != set(MONTHS) or report[formal] != 0 or report[sealed] != 0:
            raise ValueError('The public panel requires only the frozen July/August development cohorts')
    months = {}
    for month in MONTHS:
        old = original['months'][month]
        previous = month_summary(old)
        study, stress = cross['months'][month], audit['months'][month]
        candidate = study['candidate']
        n, hits = study['scored_visitors'], candidate['hit_queries']
        if (n != previous['scored'] or n != stress['scored']
                or study['eligible_first_carts'] != previous['eligible'] or previous['eligible'] != stress['eligible']
                or study['scored_inside_catalog'] != previous['covered_scored']
                or candidate['with_ten'] != previous['covered_eligible']
                or study['original_roster_sha256'] != old['roster']['sha256']
                or study['original_three_rankings_and_target_sha256'] != old['three_rankings_and_target_sha256']
                or study['cart_time_rankings_sources_targets_sha256'] != stress['cart_time_rankings_sources_targets_sha256']):
            raise ValueError('Cart-time population, coverage or verified rankings disagree across reports')
        contrasts = {}
        for name in ('purchase_fill', 'cart_fill'):
            pair, remove = study['paired']['all'][name], stress['vs_reference'][name]
            gain, loss, net = pair['candidate_only_gained'], pair['baseline_only_lost'], pair['net_hits']
            base = previous['arms'][name]
            if (pair['both_hit'] + gain != hits or pair['both_hit'] + loss != base['hits']
                    or net != gain - loss or (gain, loss, net) != (remove['gained'], remove['lost'], remove['net'])
                    or pair['scored_queries'] != n or pair['both_hit'] + gain + loss + pair['both_missed'] != n
                    or not isclose(pair['mrr_at_10_delta'], candidate['mrr_at_10'] - base['mrr'], abs_tol=1e-14)):
                raise ValueError('Hit counts, first rank or paired changes disagree')
            intervals = pair['visitor_bootstrap']
            hr_ci, mrr_ci = intervals['hit_rate_delta_95_percentage_points'], intervals['mrr_at_10_delta_95_percentile']
            if hr_ci[1] < hr_ci[0] or mrr_ci[1] < mrr_ci[0]:
                raise ValueError('Invalid paired bounds')
            contrasts[name] = {'gained': gain, 'lost': loss, 'hit_rate_ci_pp': hr_ci, 'mrr_delta': pair['mrr_at_10_delta'],
                               'mrr_ci': mrr_ci, 'distinct_gained_products': remove['distinct_first_gained_products'],
                               'most_gained_from_one': max(remove['largest_five_first_gained_product_counts'], default=0),
                               'worst_net_without_one': remove['worst_net_after_excluding_one_actual_product']}
        months[month] = {'scored': n, 'hits': hits, 'mrr': candidate['mrr_at_10'], 'vs_reference': contrasts}
    return {'schema_version': 1, 'months': months}


def load():
    return build(*(json.loads(path.read_bytes()) for path in (ORIGINAL, CROSS, AUDIT)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    data = load()
    if args.check:
        if json.loads(OUTPUT.read_bytes()) != data:
            raise SystemExit('Public cart-time cross-purchase results differ')
    else:
        OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')


if __name__ == '__main__':
    main()
