"""Freeze two review observation times and count their opportunities before scoring subsequent stars."""
import argparse
import json

import pandas as pd

from scripts import audit_delivery_review_roster as delivery
from scripts import freeze_review_dataset as frozen


OUTPUT = frozen.ROOT / 'reports/mainline/olist_promised_day_review_opportunity_20261201.json'
STATES = ('no_promise', 'before_approval', 'at_or_after_h60', 'invalid_delivery_clock',
          'unpositionable_answer_clock', 'delivered_by_checkpoint', 'answered_by_checkpoint', 'no_delivery_by_checkpoint')


def checkpoints(frame):
    when = frame.promised.dt.normalize() + pd.Timedelta(days=1)
    tests = (when.isna(), when.lt(frame.prediction_time), when.ge(frame.window_deadline),
             frame.delivered.lt(frame.prediction_time), frame.unpositionable,
             frame.delivered.le(when), frame.first_recorded_answer.le(when))
    state = pd.Series(STATES[-1], index=frame.index, dtype='string')
    for name, mask in zip(STATES[:-1], tests, strict=True):
        state.loc[state.eq(STATES[-1]) & mask] = name
    early = state.eq(STATES[-1])
    at_delivery = frame.reason.eq('eligible_at_delivery') & frame.late_days.gt(0).fillna(False)
    return pd.DataFrame({'checkpoint': when, 'state': state, 'early': early, 'at_delivery': at_delivery}, index=frame.index)


def counts(frame):
    flags = checkpoints(frame)
    early, later = flags.early, flags.at_delivery
    both = early & later
    groups = {'both': int(both.sum()), 'promised_day_only': int((early & ~later).sum()),
              'delivery_only': int((later & ~early).sum()), 'neither': int((~early & ~later).sum())}
    if sum(groups.values()) != len(frame) or not frame.loc[both,'delivered'].gt(flags.loc[both,'checkpoint']).all():
        raise ValueError('Two observation flags must partition the roster and respect event-time ordering')
    return {'original_approval_orders': len(frame), 'checkpoint_states': {s: int(flags.state.eq(s).sum()) for s in STATES},
            'opportunities': {'promised_day': int(early.sum()), 'late_at_delivery': int(later.sum())},
            'both_flags_on_same_orders': groups, 'promised_day_with_no_delivery_timestamp': int((early & frame.delivered.isna()).sum())}


def study():
    rosters, _ = delivery.load_rosters()
    previous = frozen.read_json(delivery.OUTPUT)['months']
    if any(delivery.describe(frame) != previous[m] for m,frame in rosters.items()):
        raise ValueError('Original approval and delivery-time rosters differ')
    return {'role': 'Retrospective snapshot event-time opportunity before evaluating review scores; no contact or dispatch.',
            'months': {m: counts(frame) for m,frame in rosters.items()}, 'all_three_months': counts(pd.concat(rosters.values())),
            'comparison': {'original': 'At recorded delivery, strictly after the promised calendar date, unanswered and inside H60.',
                           'candidate': 'First local midnight after the snapshot promised date. Must be at or after approval '
                                        'and before approval+60 days, with no delivery or answer recorded on or before that instant. '
                                        'Exclude unpositionable answer clocks and delivery-before-approval anomalies. '
                                        'Missing delivery timestamps mean no recorded delivery; report separately.',
                           'future_truth': 'Same original first usable answer, 1-2 vs 4-5; report all opportunities separately from known binary outcomes. '
                                           'Count the added and lost low-star orders on the same complete approval-month roster.',
                           'time_and_sensitivity': 'Compare time earlier among known low stars with both flags and time remaining for added low stars. '
                                                   'Report how many extra low and high stars have no delivery timestamp, and the net with them removed.',
                           'interpretation': 'The final promised date and event timestamps lack historical revision and ingestion evidence. '
                                             'Neither flag is a notification budget, a causal service effect, or approval-time prediction.'},
            'fitted_models': 0, 'outcome_comparisons_scored': 0, 'holdout_orders_scored': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Promised-day opportunity counts differ')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2) + '\n', encoding='utf8', newline='\n')
    print(json.dumps(result['all_three_months']))


if __name__ == '__main__':
    main()
