"""Reconcile the native read-only MySQL delivery/review query with the frozen CSV analysis."""
import argparse
from hashlib import sha256
import json

import pymysql

from scripts import audit_delivery_review_reach as reach
from scripts import audit_delivery_review_roster as roster
from scripts import freeze_review_dataset as frozen


SQL = frozen.ROOT / 'sql/04_delivery_review_opportunity.sql'
OUTPUT = frozen.ROOT / 'reports/mainline/olist_delivery_review_sql_20261201.json'


def reference(audit, coverage):
    states, timing = coverage['low_by_exclusive_delivery_state'], coverage['future_low_answer_timing']['answer_time_bands']
    late = coverage['calendar_promise_bands']['after_promised_day']
    return {'approval_orders': audit['original_approval_orders'], 'approval_low': coverage['approval_known_low'],
            'delivery_opportunities': audit['exclusive_order_states']['eligible_at_delivery'],
            'eligible_low': audit['eligible_known_low_1_2'], 'eligible_high': audit['eligible_known_high_4_5'],
            'eligible_neutral': audit['eligible_known_neutral_3'], 'eligible_unknown': audit['eligible_unknown'],
            'low_already_answered': states['answer_at_or_before_delivery'], 'low_no_delivery': states['no_delivery_timestamp'],
            'low_before_approval': states['delivery_before_approval'], 'low_after_window': states['delivery_at_or_after_h60'],
            'late_known': late['low_and_high_orders'], 'late_low': late['low_orders'],
            'low_in_one_hour': timing['up_to_1_hour'], 'low_in_rest_of_day': timing['over_1_to_24_hours'],
            'low_in_days_two_three': timing['over_24_to_72_hours'], 'low_after_three_days': timing['over_72_hours']}


def study():
    from scripts.db_config import DB_CONFIG

    published = frozen.read_json(roster.OUTPUT)
    frozen.verify_sources(published['verified_sources'], frozen.ROOT)
    coverage = frozen.read_json(reach.OUTPUT)['months']
    expected = {m: reference(a, coverage[m]) for m,a in published['months'].items()}
    query = SQL.read_text(encoding='utf8')
    with pymysql.connect(**{**DB_CONFIG, 'connect_timeout': 8, 'read_timeout': 120}) as db:
        try:
            with db.cursor(pymysql.cursors.DictCursor) as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
                cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
                cursor.execute('SELECT VERSION() AS version')
                version = cursor.fetchone()['version']
                cursor.execute(query)
                rows = cursor.fetchall()
        finally:
            db.rollback()
    actual = {row['approval_month']: {k: int(v) for k,v in row.items() if k != 'approval_month'} for row in rows}
    if len(rows) != len(expected) or actual != expected:
        raise ValueError('Monthly MySQL low-star counts, reach or elapsed-time bins differ from the raw CSV calculation')
    return {'sql': SQL.relative_to(frozen.ROOT).as_posix(), 'sql_sha256_utf8_lf': sha256(query.encode()).hexdigest(),
            'mysql_version': version, 'transaction': 'Read-only repeatable read consistent snapshot, rolled back.',
            'month_rows': actual, 'matching_months': len(actual), 'matching_monthly_counts': sum(map(len,actual.values())),
            'scope': 'Original Olist tables; three previously inspected approval months only. No models or individual results.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study()
    if args.check:
        original = frozen.read_json(OUTPUT)
        if {**report,'mysql_version':original['mysql_version']} != original:
            raise SystemExit('Published delivery review SQL reconciliation differs')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2) + '\n', encoding='utf8', newline='\n')
    print(report['mysql_version'], report['matching_months'], report['matching_monthly_counts'])


if __name__ == '__main__':
    main()
