"""Attribute all July and August changed fill seats and paired outcomes to their deciding rule."""
import argparse
from dataclasses import asdict
import json

from scripts.evaluate_cart_recommendations import ROOT
from scripts.evaluate_returning_product_page_fill_selection_distribution import (
    MONTHS, OUTPUT as SELECTION_REPORT, ItemCounts,
)
from scripts.evaluate_returning_product_page_fill_top_three_decisions import RULES, replay_month
from scripts.evaluate_returning_product_page_indirect_fill_slot import (
    AUGUST_REPORT, COVERAGE_REPORT, JULY_REPORT, OUTPUT as FILL_REPORT, UNRESTRICTED_REPORT,
    august_study, july_study,
)


OUTPUT = ROOT / 'reports/mainline/recommendation_returning_product_page_fill_decision_outcomes_20261201.json'


def count_by_rule(decisions, routes):
    counts = {rule: ItemCounts() for rule in RULES}
    for route, outcomes in routes.items():
        rule = decisions[route].rule
        counts[rule] = counts[rule] + outcomes
    return counts


def summarize(by_rule, reference):
    total = sum(by_rule.values(), ItemCounts())
    if any(reference[key] != value for key, value in asdict(total).items()):
        raise ValueError('Counts by decision rule disagree with the archived selection outcomes')

    def metrics(count):
        return {
            **asdict(count), 'net': count.gains - count.losses,
            'share_of_selections': count.selected / total.selected if total.selected else None,
            'share_of_gains': count.gains / total.gains if total.gains else None,
            'inserted_hit_rate': count.inserted_hits / count.selected if count.selected else None,
            'gain_rate': count.gains / count.selected if count.selected else None,
            'loss_rate': count.losses / count.selected if count.selected else None,
        }

    return {'total': metrics(total), 'by_deciding_rule': {rule: metrics(by_rule[rule]) for rule in RULES}}


def study():
    coverage = json.loads(COVERAGE_REPORT.read_bytes())['months']
    unrestricted = json.loads(UNRESTRICTED_REPORT.read_bytes())['months']
    fill = json.loads(FILL_REPORT.read_bytes())['months']
    selection = json.loads(SELECTION_REPORT.read_bytes())
    months = {}
    pooled = {rule: ItemCounts() for rule in RULES}
    for month, replay, journey in ((MONTHS[0], july_study, JULY_REPORT), (MONTHS[1], august_study, AUGUST_REPORT)):
        decisions, routes, _, _ = replay_month(month, replay, journey, coverage[month], unrestricted[month], fill[month])
        by_rule = count_by_rule(decisions, routes)
        expected = selection['months'][month]
        result = summarize(by_rule, expected)
        for key in ('eligible_visitors', 'eligible_two_view_roster_sha256', 'three_rank_tens_and_first_hits_sha256',
                    'utc_windows_start_inclusive_end_exclusive'):
            if fill[month][key] != expected[key]:
                raise ValueError(f'{month} roster or original rankings differ between reference reports')
            result[key] = expected[key]
        months[month] = result
        pooled = {rule: pooled[rule] + by_rule[rule] for rule in RULES}

    return {
        'role': 'July and August 2015 development attribution for all changed popularity-filled tenth seats',
        'fill_reference': FILL_REPORT.relative_to(ROOT).as_posix(),
        'selection_reference': SELECTION_REPORT.relative_to(ROOT).as_posix(),
        'rules': {
            'population': 'Each eligible visitor contributes at most one changed popularity-filled tenth seat per month. Pooling adds visitor-months. Direct tenths, empty lists and unchanged fills are outside the subgroup denominator.',
            'decision': 'Only eligible candidate, then unique maximum distinct common neighbor count among multiple candidates, then unique highest training view count among tied leaders, then smallest numeric item ID as the final tiebreaker. Assign exactly one deciding rule to each actual replacement.',
            'outcome': 'inserted_hits counts the inserted product appearing in the next-view target set. gains count an original top-ten miss becoming a hit; losses count an original top-ten hit becoming a miss. net is gains minus losses.',
            'rates': 'inserted_hit_rate, gain_rate and loss_rate divide by selected in the same group. share_of_selections and share_of_gains divide by the total selections and total gains in the same month or pooled period. A zero denominator produces null.',
        },
        'months': months, 'pooled_visitor_months': summarize(pooled, selection['pooled_visitor_months']),
        'formal_acceptance': 'pending independent roster', 'formal_scored_visitors': 0,
        'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='recompute both months and compare to the published report')
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Recomputed decision-rule outcomes differ from the published report')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, data in report['months'].items():
        print(month, {rule: (row['selected'], row['gains'], row['losses']) for rule, row in data['by_deciding_rule'].items()})


if __name__ == '__main__':
    main()
