"""Verify local August visitor recommendations against qualified events and the frozen paired study."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import sqlite3
from urllib.parse import urlencode

from scripts.benchmark_local_recommendation_api import fetch, server
from scripts.c1_demo_model import EDGES, POPULARITY, QUERIES, RELEASE, SUPPORT, read_counts
from scripts.evaluate_cart_recommendations import DB, ROOT, WINDOWS, digest_row, sha
from scripts.evaluate_recency_slot import history_catalog
from scripts.personalization_history import WARMUP_START
from scripts.personalization_ranker import PersonalizationRanker


REFERENCE = 'reports/mainline/recommendation_august_personalization_pair_20261124.json'
OUTPUT = ROOT / 'reports/mainline/local_visitor_history_api_verification_20261201.json'
START, END = WINDOWS['validation']
GAP = 30 * 60 * 1000
UNKNOWN = '999999999999999'


def opened(path):
    return closing(sqlite3.connect((ROOT / path).resolve().as_uri() + '?mode=ro&immutable=1', uri=True))


def clock(when):
    return datetime.fromtimestamp(when / 1000, timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def roster(reference, sources):
    count = 0
    raw, keys = sha256(), sha256()
    sample = []
    total = reference['all_queries']['queries']
    with (ROOT / QUERIES).open('rb') as stream:
        for count, line in enumerate(stream, 1):
            raw.update(line)
            key = json.loads(line)['key']
            if not START <= key[2] < END:
                raise ValueError('Roster contains a query outside August')
            digest_row(keys, key)
            if count % 5000 == 1 or count == total:
                sample.append((count, key[0], key[2]))
    if (count != total or raw.hexdigest() != sources[QUERIES]['sha256']
            or keys.hexdigest() != reference['ordered_query_keys_sha256']):
        raise ValueError('August roster source, query count or ordered membership differs')
    return sample


def events_for(db, visitor, when):
    if not START <= when < END:
        raise ValueError('Expected an August development query')
    return list(db.execute("""
        SELECT t, e, i FROM qualified
        WHERE v=? AND t BETWEEN ? AND ? AND e IN ('view','addtocart','transaction')
          AND ((role='warmup' AND t<?) OR (role='train' AND t>=? AND t<?)
               OR (role='validation' AND t>=?))
        ORDER BY t,e,i
    """, (visitor, WARMUP_START, when, WINDOWS['train'][0], WINDOWS['train'][0], START, START)))


def profile_for(model, events, when):
    profile = model.new_profile()
    for stamp, event, item in events:
        if stamp < when or (stamp == when and event == 'view'):
            profile.observe(item, event)
    before, weighted = profile.rank(when)
    views = profile.seen['view']
    paired = sum(bool(model.neighbors.get(item)) for item in views)
    response = {'as_of': clock(when), 'strategy': 'browse_history', 'distinct_viewed_items': len(views),
                'history_items_with_pairs': paired,
                'recommendations': [{'rank': rank, 'item_id': item,
                                     'source': 'cooccurrence' if item in profile.views.scores else 'popularity'}
                                    for rank, item in enumerate(before, 1)]}
    return response, before, weighted


def load_model(seeds):
    support = read_counts(ROOT / SUPPORT, 'support')
    popularity = read_counts(ROOT / POPULARITY, 'count')
    with opened(EDGES) as edges:
        catalog = history_catalog(edges)
        # Only the sampled event seeds contribute votes; retain every edge of each of those seeds.
        neighbors = {item: list(edges.execute("""
            SELECT b,n FROM edges WHERE a=? UNION ALL SELECT a,n FROM edges WHERE b=?
        """, (item, item))) for item in seeds if item in support}
    return PersonalizationRanker(support, popularity, neighbors, catalog)


def oracle():
    reference = json.loads((ROOT / REFERENCE).read_bytes())
    release = json.loads((ROOT / RELEASE).read_bytes())
    sources = {r['path']: r for r in [*release['sources'], *release['external_dependencies']]}
    for name in (DB, EDGES, SUPPORT, POPULARITY):
        if sha(ROOT / name) != sources[name]['sha256']:
            raise ValueError('Underlying verified history or model source changed')
    sample = roster(reference, sources)
    points = [(v, t) for _, v, t in sample]
    with opened(DB) as db:
        ties = list(db.execute("""
            SELECT v,t FROM qualified WHERE role='validation' AND e='view' AND t>? AND t<?
            GROUP BY v,t HAVING COUNT(DISTINCT i)>1 ORDER BY v,t LIMIT 8
        """, (START, END)))
        probes = [*points, *ties, *((v, t - 1) for v, t in ties), (UNKNOWN, START), (UNKNOWN, END - 1)]
        events = {(v, t): events_for(db, v, t) for v, t in probes}
    if events[UNKNOWN, START] or events[UNKNOWN, END - 1]:
        raise ValueError('The proposed no-history ID has observed events')
    model = load_model({item for rows in events.values() for _, _, item in rows})
    results = {key: profile_for(model, rows, key[1]) for key, rows in events.items()}
    digest = sha256()
    for position, visitor, when in sample:
        _, before, weighted = results[visitor, when]
        digest_row(digest, [position, before, weighted])
    fixed = reference['sampled_paired_top_tens']
    if len(sample) != fixed['queries'] or digest.hexdigest() != fixed['sha256']:
        raise ValueError('Independent qualified-event histories do not reproduce the frozen paired top tens')

    checks = [(f'roster_{position}', visitor, when, 10) for position, visitor, when in sample]
    for v, t in points:
        times = sorted({stamp for stamp, event, _ in events[v, t] if event == 'view'})
        breaks = [b for a, b in zip(times, times[1:]) if b - a > GAP]
        if breaks:
            session = [row for row in events[v, t] if row[0] >= breaks[-1]]
            if profile_for(model, session, t)[1] != results[v, t][1]:
                checks.append(('prior_session_changes_ranking', v, t, 10))
                break
    for v, t in points:
        response = results[v, t][0]
        if response['distinct_viewed_items'] and not response['history_items_with_pairs']:
            checks.append(('seen_items_without_pairs', v, t, 10))
            break
    for v, t in ties:
        cur, prev = results[v, t][0], results[v, t - 1][0]
        if cur['distinct_viewed_items'] - prev['distinct_viewed_items'] >= 2 and cur['recommendations'] != prev['recommendations']:
            checks.extend([('before_simultaneous_views', v, t - 1, 10), ('at_simultaneous_views', v, t, 10)])
            break
    required = {'prior_session_changes_ranking', 'seen_items_without_pairs', 'before_simultaneous_views', 'at_simultaneous_views'}
    missing = required - {row[0] for row in checks}
    if missing:
        raise ValueError(f'No verified examples for {sorted(missing)}')
    checks.extend([('month_start_no_history', UNKNOWN, START, 10), ('last_millisecond_no_history', UNKNOWN, END - 1, 10),
                   ('top_three', *points[0], 3)])
    return checks, results, fixed


def verify():
    checks, results, fixed = oracle()
    counts, evidence = Counter(), sha256()
    extras = {}
    with server('training') as (port, _):
        for name, visitor, when, k in checks:
            expected = dict(results[visitor, when][0])
            expected['recommendations'] = expected['recommendations'][:k]
            _, status, body = fetch(port, '/api/recommendations/user/' + visitor + '?' + urlencode({'as_of': clock(when), 'top_k': k}))
            if status != 200 or body != expected:
                raise ValueError(f'HTTP response differs from the independent qualified-event ranking in {name}')
            for row in body['recommendations']:
                counts[row['source']] += 1
            digest_row(evidence, [name, expected])
            if not name.startswith('roster_'):
                extras[name] = {'seats_checked': k, 'distinct_viewed_items': body['distinct_viewed_items'],
                                'history_items_with_pairs': body['history_items_with_pairs']}
        for name, t in [('before_august', START - 1), ('end_exclusive', END)]:
            _, status, body = fetch(port, '/api/recommendations/user/' + UNKNOWN + '?' + urlencode({'as_of': clock(t)}))
            if status != 422 or 'detail' not in body:
                raise ValueError('An out-of-scope query was not rejected')
            extras[name] = {'expected_http_status': status}
    return {'study': 'Local training-mode visitor history API verification on exposed August 2015 development data',
            'reference': REFERENCE, 'qualified_event_scope': 'May 3 warmup, pre-August train and August through each query; '
            'views at the query included, cart/purchase at the query excluded from the reference weighted arm.',
            'paired_rank_reference': fixed, 'served_strategy': 'browse_history', 'expected_successful_http_responses': len(checks),
            'rejected_out_of_month_requests': 2, 'correct_product_rank_and_source_seats': sum(counts.values()),
            'source_seats': dict(sorted(counts.items())), 'cases': extras, 'ordered_verified_response_sha256': evidence.hexdigest(),
            'formal_scored_queries': 0, 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Reconstruct and compare with the published aggregate verification.')
    parser.add_argument('--oracle-only', action='store_true', help='Only rebuild and verify the archived paired rank digest.')
    args = parser.parse_args()
    if args.oracle_only:
        checks, _, fixed = oracle()
        print(f"Matched {fixed['queries']} paired rankings; {len(checks)} successful HTTP probes prepared.")
        return
    result = verify()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise ValueError('Published aggregate visitor history API verification differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
    print(f"Matched {result['expected_successful_http_responses']} HTTP responses and {result['correct_product_rank_and_source_seats']} seats.")


if __name__ == '__main__':
    main()
