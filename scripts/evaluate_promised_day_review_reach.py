"""Pair the next-midnight and late-delivery signals on the original full approval-month orders."""
import argparse
import json

import pandas as pd

from scripts import audit_delivery_review_reach as delivery
from scripts import audit_delivery_review_roster as delivery_roster
from scripts import audit_promised_day_review_opportunity as promise
from scripts import freeze_review_dataset as frozen


OUTPUT = frozen.ROOT / 'reports/mainline/olist_promised_day_review_reach_20261201.json'
PROTOCOL_SHA = 'bbc2d28646af77c5ef0ef16ea58be4301df0295a18083b83bb8ba167cc9b9f79'


def outcomes(stars):
    low, high = int(stars.isin([1,2]).sum()), int(stars.isin([4,5]).sum())
    neutral, unknown = int(stars.eq(3).sum()), int(stars.isna().sum())
    if low + high + neutral + unknown != len(stars):
        raise ValueError('Unexpected rating in the first-answer roster')
    return {'orders': len(stars), 'low': low, 'high': high, 'neutral': neutral, 'unknown': unknown,
            'low_fraction_among_known_binary': low / (low+high) if low+high else None}


def study_orders(e, frozen_roster):
    if promise.counts(e) != frozen_roster or not e.index.is_unique:
        raise ValueError('Prospective flag identities or opportunity counts differ from the frozen plan')
    c = promise.checkpoints(e)
    early, later = c.early, c.at_delivery
    masks = {'both': early & later, 'promised_day_only': early & ~later, 'delivery_only': ~early & later, 'neither': ~early & ~later}
    groups = {k: outcomes(e.stars.loc[mask]) for k,mask in masks.items()}
    if {k: v['orders'] for k,v in groups.items()} != frozen_roster['both_flags_on_same_orders']:
        raise ValueError('Outcome accounting changed the pre-outcome paired groups')
    low = e.stars.isin([1,2])
    both_low, gained_low = masks['both'] & low, masks['promised_day_only'] & low
    for mask, clock in ((early,c.checkpoint),(later,e.delivered)):
        observed = mask & e.stars.notna()
        if not e.loc[observed,'first_visible_answer_at'].gt(clock.loc[observed]).all():
            raise ValueError('A previously answered order entered the evaluated signal')
    initial, earlier = outcomes(e.stars.loc[later]), outcomes(e.stars.loc[early])
    if earlier['low'] - initial['low'] != groups['promised_day_only']['low'] - groups['delivery_only']['low']:
        raise ValueError('Paired low-star counts do not match the individual signals')
    still_missing = e.delivered.isna()
    added_missing = outcomes(e.stars.loc[masks['promised_day_only'] & still_missing])
    no_missing_net = int((early & low & ~still_missing).sum() - (later & low & ~still_missing).sum())
    times = {'earlier_observation_for_shared_low': (e.delivered-c.checkpoint).loc[both_low],
             'time_to_answer_for_added_low': (e.first_visible_answer_at-c.checkpoint).loc[gained_low]}
    timing = {}
    for name, elapsed in times.items():
        summary = delivery.response_window(elapsed.dt.total_seconds()/3600) if len(elapsed) else None
        if summary is not None:
            summary['elapsed_time_bands'] = summary.pop('answer_time_bands')
        timing[name] = summary
    by_reason = {k: int((gained_low & e.reason.eq(k)).sum()) for k in delivery_roster.REASONS}
    if sum(by_reason.values()) != groups['promised_day_only']['low']:
        raise ValueError('Additional low stars must each have an original delivery status')
    return {'all_original_orders': outcomes(e.stars), 'late_at_delivery': initial, 'promised_day': earlier,
            'paired_groups': groups, 'net_additional_low': earlier['low'] - initial['low'],
            'added_orders_without_any_delivery_timestamp': added_missing,
            'net_low_after_removing_all_missing_delivery_timestamps': no_missing_net,
            'added_low_by_original_delivery_state': by_reason, 'time_in_hours': timing}


def study():
    if frozen.descriptor(promise.OUTPUT, frozen.ROOT)['sha256'] != PROTOCOL_SHA:
        raise ValueError('Frozen promised-day comparison differs')
    source = frozen.read_json(promise.OUTPUT)
    late_report = frozen.read_json(delivery.OUTPUT)
    frames, _ = delivery_roster.load_rosters()
    months = {m: study_orders(f, source['months'][m]) for m,f in frames.items()}
    combined = study_orders(pd.concat(frames.values()), source['all_three_months'])
    for row, old in [(months[m], late_report['months'][m]) for m in months] + [(combined, late_report['all_three_months'])]:
        late = old['calendar_promise_bands']['after_promised_day']
        if (row['late_at_delivery']['low'] != late['low_orders'] or row['late_at_delivery']['orders'] != late['delivery_opportunities']
                or row['late_at_delivery']['low'] + row['late_at_delivery']['high'] != late['low_and_high_orders']
                or row['all_original_orders']['low'] != old['approval_known_low']):
            raise ValueError('Recovered reference signal differs from the earlier delivery study')
    return {'role': 'Already-inspected Olist approval months. Count future first known review outcomes after each retrospective signal.',
            'frozen_opportunity_protocol_sha256': PROTOCOL_SHA, 'months': months, 'all_three_months': combined,
            'limitations': 'Missing delivery does not prove an order was still in transit. Promise revisions, ingestion clocks, '
                           'service contacts and causal effects are unavailable. No delay alerts were issued.',
            'new_fits': 0, 'holdout_orders_scored': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Promised-day low-star coverage differs')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')
    for month, r in [*report['months'].items(), ('total', report['all_three_months'])]:
        print(month, r['late_at_delivery']['low'], r['promised_day']['low'], r['net_additional_low'],
              r['net_low_after_removing_all_missing_delivery_timestamps'])


if __name__ == '__main__':
    main()
