"""Explain the three most frequent fill-only tenth-seat winners in the development replay."""
import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict, dataclass, fields
import hashlib
import io
import json

from scripts.evaluate_cart_recommendations import ROOT
from scripts.evaluate_returning_product_page_fill_selection_distribution import (
    DETAIL as SELECTION_CSV, MONTHS, OUTPUT as SELECTION_REPORT, ItemCounts, make_tables,
)
from scripts.evaluate_returning_product_page_indirect_fill_slot import (
    AUGUST_REPORT, COVERAGE_REPORT, JULY_REPORT, OUTPUT as FILL_REPORT, UNRESTRICTED_REPORT,
    august_study, compare_month, july_study,
)


OUTPUT = ROOT / 'reports/mainline/recommendation_returning_product_page_fill_top_three_decisions_20261201.json'
DETAIL = ROOT / 'reports/mainline/recommendation_returning_product_page_fill_top_three_routes_20261201.csv'
FOCUS = ('S287', 'S012', 'S065')
RULES = ('only_candidate', 'bridge_count', 'popularity', 'numeric_id')


@dataclass(frozen=True)
class WinningDecision:
    rule: str
    eligible_candidates: int
    winner_bridges: int
    best_other_bridges: int | None
    top_bridge_candidates: int
    winner_train_views: int
    top_popularity_finalists: int


def explain_choice(winner, bridges, views):
    """Find the last comparison needed to pick the winner from the actual eligible pool."""
    best_bridges = max(bridges.values())
    leaders = [item for item, score in bridges.items() if score == best_bridges]
    best_views = max(views[item] for item in leaders)
    finalists = [item for item in leaders if views[item] == best_views]
    if min(finalists, key=int) != winner:
        raise ValueError('Stage-by-stage decision disagrees with the replay winner')
    if len(bridges) == 1:
        rule = 'only_candidate'
    elif len(leaders) == 1:
        rule = 'bridge_count'
    elif len(finalists) == 1:
        rule = 'popularity'
    else:
        rule = 'numeric_id'
    runner_up = max((score for item, score in bridges.items() if item != winner), default=None)
    return WinningDecision(rule, len(bridges), best_bridges, runner_up, len(leaders), best_views, len(finalists))


def replay_month(month, replay, journey_report, coverage, unrestricted, archive):
    decisions = {}
    routes = defaultdict(ItemCounts)
    items = defaultdict(ItemCounts)
    gain_items = set()

    def inspect(seed, winner, bridges, views):
        decisions[seed, winner] = explain_choice(winner, bridges, views)

    def count_change(scored_month, seed, entered, hit, before, after):
        if scored_month != month or (seed, entered) not in decisions:
            raise ValueError('Missing the training-stage decision for a changed seat')
        routes[seed, entered].add(hit, before, after)
        items[entered].add(hit, before, after)
        if before is None and after is not None:
            gain_items.update((seed, entered))

    actual = compare_month(month, replay, journey_report, coverage, unrestricted, on_change=count_change,
                           inspect_fill_choice=inspect)
    if actual != archive:
        raise ValueError(f'{month} three-way replay differs from its archived results')
    return decisions, routes, items, gain_items


def summarize(rows):
    selections = 0
    hits = 0
    by_seed = Counter()
    by_rule = Counter()
    by_bridge_count = Counter()
    for row in rows:
        weight = row['selections']
        selections += weight
        hits += row['inserted_hits']
        by_seed[row['seed']] += weight
        by_rule[row['rule']] += weight
        by_bridge_count[row['winner_bridges']] += weight
    largest = max(by_seed.values(), default=0)
    return {
        'selections': selections, 'inserted_hits': hits, 'distinct_seeds': len(by_seed),
        'largest_seed_selections': largest,
        'largest_seeds': sorted(seed for seed, count in by_seed.items() if count == largest),
        'deciding_rule_counts': {rule: by_rule[rule] for rule in RULES},
        'winning_bridge_counts': {str(score): by_bridge_count[score] for score in sorted(by_bridge_count)},
    }


def study():
    coverage = json.loads(COVERAGE_REPORT.read_bytes())['months']
    unrestricted = json.loads(UNRESTRICTED_REPORT.read_bytes())['months']
    fill = json.loads(FILL_REPORT.read_bytes())['months']
    distribution = json.loads(SELECTION_REPORT.read_bytes())
    routes_by_month = {}
    decisions_by_month = {}
    items_by_month = {}
    gain_items = set()
    for month, replay, journey in ((MONTHS[0], july_study, JULY_REPORT), (MONTHS[1], august_study, AUGUST_REPORT)):
        decisions, routes, items, gained = replay_month(month, replay, journey, coverage[month],
                                                       unrestricted[month], fill[month])
        routes_by_month[month] = routes
        decisions_by_month[month] = decisions
        items_by_month[month] = items
        gain_items.update(gained)

    stats, prior_csv, aliases = make_tables(items_by_month, gain_items)
    if (prior_csv != SELECTION_CSV.read_text(encoding='utf-8').encode('utf-8')
            or hashlib.sha256(prior_csv).hexdigest() != distribution['detail_csv_sha256']
            or stats['pooled_visitor_months'] != distribution['pooled_visitor_months']
            or stats['selected_items_in_both_months'] != distribution['selected_items_in_both_months']):
        raise ValueError('Reconstructed all-item counts or alias assignment differs from the selection report')
    reference = list(csv.DictReader(io.StringIO(prior_csv.decode('utf-8'))))
    if tuple(row['item'] for row in reference[:3]) != FOCUS:
        raise ValueError('Expected the three selected products to lead the pooled selection report')
    focused = [(month, seed, target, counts) for month, routes in routes_by_month.items()
               for (seed, target), counts in routes.items() if aliases[target] in FOCUS]
    new_seeds = sorted({seed for _, seed, _, _ in focused}.difference(aliases), key=int)
    aliases.update({seed: f'R{index:03d}' for index, seed in enumerate(new_seeds, 1)})
    rows = []
    for month, seed, target, counts in focused:
        rows.append({'month': month, 'target': aliases[target], 'seed': aliases[seed],
                     'selections': counts.selected, 'inserted_hits': counts.inserted_hits,
                     **asdict(decisions_by_month[month][seed, target])})
    rows.sort(key=lambda row: (FOCUS.index(row['target']), row['month'], -row['selections'], row['seed']))
    output = io.StringIO(newline='')
    columns = ['month', 'target', 'seed', 'selections', 'inserted_hits', *[f.name for f in fields(WinningDecision)]]
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    detail = output.getvalue().encode('utf-8')

    def breakdown(scope):
        return {'all_three': summarize(scope),
                'items': {target: summarize(row for row in scope if row['target'] == target) for target in FOCUS}}

    months = {}
    for month in MONTHS:
        expected = distribution['months'][month]
        if any(expected[k] != v for k, v in stats['months'][month].items()):
            raise ValueError(f'{month} all-item selection distribution differs from the archived report')
        months[month] = breakdown([row for row in rows if row['month'] == month])
        for key in ('eligible_visitors', 'eligible_two_view_roster_sha256', 'three_rank_tens_and_first_hits_sha256',
                    'utc_windows_start_inclusive_end_exclusive'):
            if expected[key] != fill[month][key]:
                raise ValueError(f'{month} roster or training window differs from the selection report')
            months[month][key] = expected[key]
    return {
        'role': 'July and August 2015 development diagnosis of the three most selected fill-only tenth seats',
        'selection_reference': SELECTION_REPORT.relative_to(ROOT).as_posix(),
        'selection_detail_csv_sha256': distribution['detail_csv_sha256'],
        'detail_csv': DETAIL.relative_to(ROOT).as_posix(), 'detail_csv_sha256': hashlib.sha256(detail).hexdigest(),
        'rules': {
            'focus': 'Three most selected inserted products in the pooled development fill-only replay.',
            'population': 'One selection per actual replacement with a focused winner per eligible returning visitor per month. Pooling adds visitor-months. Each monthly seed-to-winner route uses the frozen training graph.',
            'eligibility': 'Positive two-hop candidates excluding the seed, direct neighbors and the original ten. The original tenth must be popularity fill.',
            'deciding_rule': 'only_candidate: no eligible alternative; bridge_count: sole maximum number of distinct common training neighbors among multiple candidates; popularity: multiple bridge leaders, unique highest training view count; numeric_id: smallest numeric item ID among highest-view bridge leaders.',
            'route_columns': 'best_other_bridges is empty when no alternative exists. top_bridge_candidates and top_popularity_finalists include the winner. Counts of deciding rules and bridge strengths are weighted by selections.',
            'aliases': 'Reuse P and S item aliases from the all-selection report. R aliases index remaining focused-route seeds by ascending numeric ID across both months. CSV uses UTF-8 and canonical LF.',
        }, 'focus_items': list(FOCUS), 'months': months, 'pooled_visitor_months': breakdown(rows),
        'formal_acceptance': 'pending independent roster', 'formal_scored_visitors': 0,
        'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }, detail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='recompute and compare both published aggregates')
    args = parser.parse_args()
    report, detail = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()) or detail != DETAIL.read_text(encoding='utf-8').encode('utf-8'):
            raise SystemExit('Focused tenth-seat decision results differ from the published aggregates')
    else:
        DETAIL.write_bytes(detail)
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, result in report['months'].items():
        print(month, result['all_three']['selections'], 'focused selections', result['all_three']['deciding_rule_counts'])


if __name__ == '__main__':
    main()
