"""Count every changed popularity-fill seat and its next-view outcomes by inserted item."""
import argparse
from collections import defaultdict
import csv
from dataclasses import astuple, dataclass
import hashlib
import io
import json

from scripts.evaluate_cart_recommendations import ROOT
from scripts.evaluate_returning_product_page_fill_gain_concentration import (
    MONTHS, OUTPUT as GAINS_REPORT, gain_aliases, study as replay,
)


OUTPUT = ROOT / 'reports/mainline/recommendation_returning_product_page_fill_selection_distribution_20261130.json'
DETAIL = ROOT / 'reports/mainline/recommendation_returning_product_page_fill_selection_items_20261130.csv'


@dataclass
class ItemCounts:
    selected: int = 0
    inserted_hits: int = 0
    gains: int = 0
    losses: int = 0

    def add(self, inserted_hit, original_rank, candidate_rank):
        self.selected += 1
        self.inserted_hits += int(inserted_hit)
        self.gains += original_rank is None and candidate_rank is not None
        self.losses += original_rank is not None and candidate_rank is None

    def __add__(self, other):
        return ItemCounts(self.selected + other.selected, self.inserted_hits + other.inserted_hits,
                          self.gains + other.gains, self.losses + other.losses)


def summarize(items):
    frequencies = sorted((row.selected for row in items.values()), reverse=True)
    total = sum(frequencies)
    zero = {item: row.selected for item, row in items.items() if not row.inserted_hits}
    repeat_zero = [count for count in zero.values() if count >= 2]
    max_count = max(frequencies, default=0)
    max_zero = max(zero.values(), default=0)
    concentration = {}
    for k in (1, 3, 10):
        selections = sum(frequencies[:k])
        concentration[str(k)] = {'selected': selections, 'share': selections / total if total else None}
    hits = sum(row.inserted_hits for row in items.values())
    return {
        'selected': total, 'distinct_items': len(items), 'inserted_hits': hits,
        'inserted_hit_rate': hits / total if total else None,
        'gains': sum(row.gains for row in items.values()), 'losses': sum(row.losses for row in items.values()),
        'items_with_hits': len(items) - len(zero), 'items_without_hits': len(zero),
        'selections_of_items_without_hits': sum(zero.values()),
        'repeat_selected_items_without_hits': len(repeat_zero), 'repeat_selections_without_hits': sum(repeat_zero),
        'concentration': concentration, 'max_selections': max_count,
        'most_selected_items': sorted(i for i, r in items.items() if r.selected == max_count),
        'max_selections_without_hit': max_zero,
        'most_selected_items_without_hit': sorted(i for i, n in zero.items() if n == max_zero),
    }


def make_tables(monthly, gain_items):
    aliases = gain_aliases(gain_items)
    all_items = set().union(*(counts.keys() for counts in monthly.values()))
    additional = sorted(all_items.difference(aliases), key=int)
    aliases.update({item: f'S{index:03d}' for index, item in enumerate(additional, 1)})
    by_month = {m: {aliases[k]: v for k, v in monthly[m].items()} for m in MONTHS}
    july, august = (by_month[m] for m in MONTHS)
    empty = ItemCounts()
    pooled = {i: july.get(i, empty) + august.get(i, empty) for i in set(july) | set(august)}
    out = io.StringIO(newline='')
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(['item', *(f'{period}_{field}' for period in ('july', 'august', 'pooled')
                               for field in ItemCounts.__dataclass_fields__)])
    for item in sorted(pooled, key=lambda i: (-pooled[i].selected, i)):
        writer.writerow([item, *astuple(july.get(item, empty)), *astuple(august.get(item, empty)), *astuple(pooled[item])])
    stats = {'months': {m: summarize(counts) for m, counts in by_month.items()},
             'pooled_visitor_months': summarize(pooled), 'selected_items_in_both_months': len(set(july) & set(august))}
    return stats, out.getvalue().encode('utf-8'), aliases


def study():
    monthly = {m: defaultdict(ItemCounts) for m in MONTHS}
    gain_items = set()

    def on_change(month, seed, entered, inserted_hit, before, after):
        monthly[month][entered].add(inserted_hit, before, after)
        if before is None and after is not None:
            gain_items.update((seed, entered))

    previous = replay(on_change=on_change)
    if previous != json.loads(GAINS_REPORT.read_bytes()):
        raise ValueError('Prior item-level gain report differs from the archived report')
    result, detail, aliases = make_tables(monthly, gain_items)
    original = json.loads((ROOT / previous['reference']).read_bytes())['months']
    for month, row in result['months'].items():
        ref = previous['months'][month]
        gains = {aliases[k]: v.gains for k, v in monthly[month].items() if v.gains}
        prior_gains = {r['target']: r['gains_by_month'][month] for r in previous['targets'] if r['gains_by_month'][month]}
        if (row['selected'] != ref['changed_visitors'] or row['gains'] != ref['gains'] or gains != prior_gains
                or row['losses'] != original[month]['paired_vs_baseline']['baseline_only_lost']):
            raise ValueError(f'{month} selection and paired attribution do not match previous reports')
        row.update({k: ref[k] for k in ('eligible_visitors', 'eligible_two_view_roster_sha256',
                                         'three_rank_tens_and_first_hits_sha256', 'utc_windows_start_inclusive_end_exclusive')})
    return {
        'role': 'July and August development distribution of all changed product-page seats',
        'reference': GAINS_REPORT.relative_to(ROOT).as_posix(),
        'detail_csv': DETAIL.relative_to(ROOT).as_posix(), 'detail_csv_sha256': hashlib.sha256(detail).hexdigest(),
        'rules': {
            'population': 'One actually changed popularity-filled tenth seat per eligible visitor per month. The pooled denominator adds visitor-months.',
            'metrics': 'selected counts simulated placements; inserted_hits counts membership in the full next-view target set, even if another rank hits; gains are original misses becoming candidate hits, losses the reverse.',
            'concentration': 'Take at most k distinct items by times selected for each top-k sum; ties cannot change that sum. List all tied leaders. Item hit status is evaluated separately in each scope. Repeat-selected means selected at least twice.',
            'aliases': 'Retain prior P labels for items on either end of a gain; S labels enumerate all other selected items in ascending numeric ID across both months. CSV is sorted by pooled selection count descending, then alias ascending.',
        }, **result, 'formal_acceptance': 'pending independent roster', 'formal_scored_visitors': 0,
        'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }, detail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='recompute and check both published files')
    args = parser.parse_args()
    report, detail = study()
    if args.check:
        # The CSV fingerprint uses UTF-8 and LF, including on Windows CRLF checkouts.
        if report != json.loads(OUTPUT.read_bytes()) or detail != DETAIL.read_text(encoding='utf-8').encode('utf-8'):
            raise SystemExit('Recomputed item selection distribution differs from published data')
    else:
        DETAIL.write_bytes(detail)
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, r in report['months'].items():
        print(month, r['selected'], 'placements,', r['distinct_items'], 'items,', r['inserted_hits'], 'matching placements')


if __name__ == '__main__':
    main()
