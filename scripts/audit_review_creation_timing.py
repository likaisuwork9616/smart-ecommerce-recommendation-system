"""Check whether unanswered low-star orders already had a recorded review creation date."""
import argparse
import json

import pandas as pd

from scripts import audit_delivery_review_roster as delivery
from scripts import audit_promised_day_review_opportunity as promise
from scripts import evaluate_promised_day_review_reach as previous
from scripts import freeze_review_dataset as frozen


OUTPUT = frozen.ROOT / 'reports/mainline/olist_review_creation_timing_20261201.json'
REACH_SHA = 'c9453b14918846d24396525640e7c972fe0707f88e0a45e7d100880af385ce05'
GROUPS = ('before_date', 'same_date', 'after_date', 'no_review_record', 'unpositionable_creation')


def compare_dates(first, observation, has_record, unknown):
    day = observation.dt.normalize()
    creation = first.dt.normalize()
    state = pd.Series('no_review_record', index=day.index, dtype='string')
    state.loc[creation.lt(day)] = 'before_date'
    state.loc[creation.eq(day)] = 'same_date'
    state.loc[creation.gt(day)] = 'after_date'
    state.loc[has_record & (unknown | creation.isna())] = 'unpositionable_creation'
    return state


def analyze(frame, expected_pairs):
    c = promise.checkpoints(frame)
    low = frame.stars.isin([1,2])
    earlier, later = c.early, c.at_delivery
    if (int((earlier & ~later & low).sum()) != expected_pairs['paired_groups']['promised_day_only']['low']
            or int((earlier & later & low).sum()) != expected_pairs['paired_groups']['both']['low']):
        raise ValueError('Unanswered low-star groups differ from the previous full-order comparison')
    early_status = compare_dates(frame.first_creation, c.checkpoint, frame.has_review, frame.unknown_creation)
    late_status = compare_dates(frame.first_creation, frame.delivered, frame.has_review, frame.unknown_creation)
    gained = earlier & ~later & low
    clock_groups = {name: int((gained & early_status.eq(name)).sum()) for name in GROUPS}
    if sum(clock_groups.values()) != int(gained.sum()) or (gained & ~frame.has_review).any():
        raise ValueError('Added low-star orders must each have a documented review record')
    result = {}
    for name, allowed in (('exclude_all_same_date', ('after_date', 'no_review_record')),
                          ('include_same_date_as_unresolved', ('after_date', 'no_review_record', 'same_date'))):
        a, b = earlier & early_status.isin(allowed), later & late_status.isin(allowed)
        result[name] = {'promised_day': previous.outcomes(frame.stars.loc[a]), 'late_at_delivery': previous.outcomes(frame.stars.loc[b]),
                        'added_low': int((a & ~b & low).sum()), 'lost_low': int((~a & b & low).sum()),
                        'net_low': int((a & low).sum() - (b & low).sum())}
    return {'original_added_low': int(gained.sum()), 'earliest_creation_vs_checkpoint_for_added_low': clock_groups,
            'before_recorded_review_creation_sensitivity': result}


def study():
    if frozen.descriptor(previous.OUTPUT, frozen.ROOT)['sha256'] != REACH_SHA:
        raise ValueError('Published paired promise/delivery reach differs')
    paired = frozen.read_json(previous.OUTPUT)
    frames, sources = delivery.load_rosters()
    all_ids = pd.concat(frames.values()).index
    raw = pd.read_csv(frozen.ROOT / frozen.REVIEWS, usecols=['order_id','review_creation_date'], dtype='string')
    raw = raw.loc[raw.order_id.isin(all_ids)].copy()
    raw['created'] = frozen.parse_clock(raw.review_creation_date)
    first = raw.groupby('order_id').created.min()
    missing = set(raw.loc[raw.created.isna(),'order_id'])
    for frame in frames.values():
        frame['first_creation'] = first.reindex(frame.index)
        frame['has_review'] = frame.index.isin(first.index)
        frame['unknown_creation'] = frame.index.isin(missing)
    months = {m: analyze(frame, paired['months'][m]) for m,frame in frames.items()}
    combined = analyze(pd.concat(frames.values()), paired['all_three_months'])
    frozen.verify_sources([s for s in sources if s['path'] == frozen.REVIEWS], frozen.ROOT)
    return {'role': 'Post-hoc timing sensitivity on the same three Olist development approval months.',
            'parent_reach_sha256': REACH_SHA, 'development_review_rows': len(raw),
            'parseable_creation_rows': int(raw.created.notna().sum()),
            'creation_rows_at_midnight': int(raw.created.eq(raw.created.dt.normalize()).sum()),
            'months': months, 'all_three_months': combined,
            'interpretation': 'Earliest creation across all recorded reviews per order, without selecting by eventual star. '
                              'Before/after refer to calendar dates. Include or exclude same-day records to show the ambiguity. '
                              'Orders without review records are retained among opportunities; missing creation timestamps are uncertain. '
                              'The creation field does not establish questionnaire dispatch, receipt, customer awareness or contact.',
            'new_fits': 0, 'holdout_orders_scored': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Creation-date sensitivity differs from the published result')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')
    print(result['development_review_rows'], result['creation_rows_at_midnight'], json.dumps(result['all_three_months']))


if __name__ == '__main__':
    main()
