"""Score one product-page recommendation at every labelled single-item view timestamp."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
import hashlib
from itertools import chain, groupby, pairwise
import json
from operator import itemgetter
import sqlite3
from typing import Callable

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.c1_demo_model import C1DemoModel, POPULARITY, QUERIES, RELEASE, SUPPORT, read_counts
from scripts.evaluate_august_returning_home_product_journey import rate
from scripts.evaluate_august_returning_home_slot import hit_rate_interval, rank_summary
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import CONTRACT, DB, ROOT, TOP_K, digest_row
from scripts.evaluate_july_returning_home_product_journey import JULY_HOME, july_product_top_ten
from scripts.evaluate_product_view_next_cart import MONTHS, TRAIN_START
from scripts.fit_july_returning_home import fit_model


OUTPUT = ROOT / 'reports/mainline/recommendation_single_product_next_view_20261201.json'
REASONS = ('right_censored', 'no_later_monthly_view', 'next_monthly_view_beyond_horizon', 'labelled')


@dataclass(frozen=True)
class FrozenProductPage:
    catalog: set
    popularity: tuple
    rank: Callable
    direct_count: Callable | None = None


def transitions(rows):
    """Group qualified views in visitor/time order; always keep the immediate next distinct moment."""
    for visitor, visits in groupby(rows, key=itemgetter(0)):
        baskets = ((t, tuple(sorted({row[2] for row in moment}, key=int)))
                   for t, moment in groupby(visits, key=itemgetter(1)))
        for (t, viewed), (next_t, targets) in pairwise(chain(baskets, ((None, ()),))):
            yield visitor, t, viewed, next_t, targets


def archived_queries(source):
    path = ROOT / QUERIES
    if path.stat().st_size != source['bytes']:
        raise ValueError('Archived August query file size differs from the C1 release')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for line in stream:
            digest.update(line)
            yield json.loads(line)
    if digest.hexdigest() != source['sha256']:
        raise ValueError('Archived August query fingerprint differs from the C1 release')


def score(rows, month_end, training, *, archived=None, on_query=None):
    full = Counter()
    by_shape = {'single': Counter(), 'multiple': Counter()}
    visitors = set()
    labelled_visitors = set()
    archive_counts = Counter()
    singles = Counter()
    paired = Counter()
    clusters = defaultdict(lambda: [0, 0])
    label_digest = hashlib.sha256()
    single_digest = hashlib.sha256()
    rank_digest = hashlib.sha256()

    @lru_cache(maxsize=None)
    def product(seed):
        return tuple(training.rank(seed))

    popular_ten = training.popularity[:TOP_K]
    if len(set(popular_ten)) != TOP_K:
        raise ValueError('Expected ten distinct training-popularity products')
    for visitor, timestamp, current, next_t, targets in transitions(rows):
        shape = 'single' if len(current) == 1 else 'multiple'
        group = by_shape[shape]
        group['all_view_timestamps'] += 1
        visitors.add(visitor)
        if timestamp + GAP_MS > month_end:
            group['right_censored'] += 1
            continue
        if next_t is None:
            group['no_later_monthly_view'] += 1
            continue
        if next_t - timestamp > GAP_MS:
            group['next_monthly_view_beyond_horizon'] += 1
            continue
        group['labelled'] += 1
        labelled_visitors.add(visitor)
        full['multiple_target_items'] += len(targets) > 1
        digest_row(label_digest, [visitor, timestamp, shape, targets])
        if archived is not None:
            old = next(archived, None)
            if (old is None or (old['key'][0], old['key'][2]) != (visitor, timestamp)
                    or old['slices']['current_basket'] != shape or tuple(old['targets']) != targets
                    or not set(current).issubset(old['history'])):
                raise ValueError('Reconstructed current context, query or next target differs from the August archive')
            if shape == 'single':
                archive_counts['single_current_with_multiple_session_history_items'] += len(old['history']) > 1
        if shape == 'multiple':
            continue
        seed = current[0]
        known = seed in training.catalog
        candidate = product(seed) if known else ()
        baseline = popular_ten if known else ()
        if known and (len(candidate) != TOP_K or len(set(candidate)) != TOP_K):
            raise ValueError('Both arms must serve ten distinct items on training-view seeds')
        if archived is not None and known and len(old['history']) == 1:
            if (list(candidate) != old['predictions']['C1']['ids'] or list(baseline) != old['predictions']['P0']['ids']):
                raise ValueError('Single-history warm rankings differ from the frozen August C1/P0 lists')
            archive_counts['warm_single_history_matched_archived_two_rankings'] += 1
        digest_row(single_digest, [visitor, timestamp, seed, next_t, targets])
        digest_row(rank_digest, [visitor, timestamp, seed, targets, baseline, candidate])
        if on_query:
            on_query(visitor, timestamp, seed, targets, baseline, candidate)
        old_rank, new_rank = first_hit(baseline, targets), first_hit(candidate, targets)
        paired[old_rank, new_rank] += 1
        cluster = clusters[visitor]
        cluster[0] += 1
        cluster[1] += int(new_rank is not None) - int(old_rank is not None)
        singles['with_top_ten'] += known
        singles['multiple_target_items'] += len(targets) > 1
        singles['target_includes_seed'] += seed in targets
        singles['repeat_only_next_view'] += targets == (seed,)
        singles['all_targets_outside_training_view_catalog'] += training.catalog.isdisjoint(targets)

    if archived is not None and next(archived, None) is not None:
        raise ValueError('Archived August roster contains additional rows')
    groups = {}
    for shape, counts in by_shape.items():
        if counts['all_view_timestamps'] != sum(counts[reason] for reason in REASONS):
            raise ValueError(f'Incomplete {shape} current-view partition')
        groups[shape] = {key: counts[key] for key in ('all_view_timestamps', *REASONS)}
    n = groups['single']['labelled']
    comparison = rank_summary(paired)
    if comparison['scored_visitors'] != n or sum(count for count, _ in clusters.values()) != n:
        raise ValueError('Single-page query denominator differs between paired ranks and visitor clusters')
    # rank_summary is also used for one-row-per-visitor homepages. This population has repeated queries.
    comparison['scored_queries'] = comparison.pop('scored_visitors')
    single = {key: singles[key] for key in ('with_top_ten', 'multiple_target_items', 'target_includes_seed',
                                            'repeat_only_next_view', 'all_targets_outside_training_view_catalog')}
    return {
        'monthly_visitors_with_view': len(visitors), 'current_baskets': groups,
        'all_labelled': {'queries': n + groups['multiple']['labelled'], 'distinct_visitors': len(labelled_visitors),
                         'multiple_target_items': full['multiple_target_items'], 'roster_sha256': label_digest.hexdigest()},
        'single_product_pages': {'queries': n, 'distinct_visitors': len(clusters), **single,
                                 'outside_training_view_catalog': n - singles['with_top_ten'],
                                 'coverage': rate(singles['with_top_ten'], n), 'roster_sha256': single_digest.hexdigest(),
                                 'rankings_sha256': rank_digest.hexdigest(),
                                 'paired': {**comparison, 'visitor_bootstrap': hit_rate_interval(clusters)}},
        **({'august_archive_checks': dict(archive_counts)} if archived is not None else {}),
    }


def evaluate_month(db, month, *, observer_factory=None):
    """An optional observer_factory(month, db, training) returns an on_query callback for labelled single pages."""
    role, start, end = MONTHS[month]
    if month == '2015-07':
        popularity, model, training_summary = fit_model(db, (TRAIN_START, start))
        if training_summary != json.loads(JULY_HOME.read_bytes())['training'] or list(model.fallback[:TOP_K]) != popularity:
            raise ValueError('July model differs from the frozen pre-July C1 fit')
        training = FrozenProductPage(set(model.model.support), model.fallback, lambda seed: july_product_top_ten(model, seed),
                                     lambda seed: min(TOP_K, len(model.neighbors.get(seed, ()))))
        reference = JULY_HOME.relative_to(ROOT).as_posix()
        archived = None
    else:
        model = C1DemoModel.load(ROOT)
        counts = read_counts(ROOT / POPULARITY, 'count')
        popularity = tuple(sorted(counts, key=lambda item: (-counts[item], int(item))))
        catalog = set(read_counts(ROOT / SUPPORT, 'support'))

        @lru_cache(maxsize=None)
        def august_page(seed):
            if seed not in catalog:
                return (), 0
            page = model.recommend(seed)
            return tuple(slot['item_id'] for slot in page['recommendations']), min(TOP_K, page['positive_candidates'])

        training = FrozenProductPage(catalog, popularity, lambda seed: august_page(seed)[0], lambda seed: august_page(seed)[1])
        reference = RELEASE
        release = json.loads((ROOT / RELEASE).read_bytes())
        query_source = next(entry for entry in release['sources'] if entry['path'] == QUERIES)
        archived = archived_queries(query_source)
    rows = db.execute("""
        SELECT v,t,i FROM qualified WHERE role=? AND e='view' AND t>=? AND t<? ORDER BY v,t
    """, (role, start, end))
    observer = observer_factory(month, db, training) if observer_factory else None
    result = score(rows, end, training, archived=archived, on_query=observer)
    if month == '2015-08':
        facts = release['research_facts']
        if (facts['queries'], facts['visitors']) != (result['all_labelled']['queries'], result['all_labelled']['distinct_visitors']):
            raise ValueError('The all-context August query/visitor counts differ from the published release')
        result['august_archive_checks']['archived_queries_sha256'] = query_source['sha256']
    return {'utc_windows_ms_start_inclusive_end_exclusive': {'training': [TRAIN_START, start], 'development': [start, end]},
            'ledger_role': role, 'training_reference': reference, 'training_view_items': len(training.catalog), **result}


def study(*, observer_factory=None):
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        months = {month: evaluate_month(db, month, observer_factory=observer_factory) for month in MONTHS}
    return {
        'role': 'July and August 2015 retrospective development backtest of the single-item product page',
        'contract': CONTRACT,
        'rules': {
            'population': 'Each distinct qualified view timestamp per visitor in the month. Collapse repeated views of the same item at one millisecond; retain simultaneous distinct items as one basket. All current views are counted before eligibility.',
            'eligibility': 'Apply the frozen v1 maturity rule query+30min <= month end. Then require the immediately next strictly later same-month view within 30 minutes inclusive. Right-censored, absent and late next observations are reported separately.',
            'ranking': 'Score only single-product current baskets against all distinct items at the next timestamp including repeats and unseen targets. The product-page candidate uses C1 with just the current item, then training-view popularity. Both arms serve empty rankings for a seed not in the pre-month training view catalog. The baseline uses only training-view popularity; the current seed can appear in either list.',
            'historical_comparison': 'Historical August C1 instead used every distinct product in the same session up to the current view and a causal catalog. All archived (visitor,time,current basket size class,target set) are checked in order including multi-item current baskets. The two original rankings are also checked for warm seed queries with one unique history item.',
            'interval': 'Metrics are query-weighted. The paired percentile bootstrap samples whole visitors, carrying each visitor’s scored query count and net gained hits. Each month is computed separately.',
            'digests': 'In visitor/time order hash compact JSON lines: all labels [visitor,time,current size class,targets]; single-page cohort [visitor,time,seed,next time,targets]; ranked single pages [visitor,time,seed,targets,popular,C1]. Targets are ordered by numeric item ID.',
        },
        'months': months, 'formal_acceptance': 'pending independent roster', 'formal_scored_queries': 0,
        'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('The single product-page development replay differs from the published report')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, data in report['months'].items():
        single = data['single_product_pages']
        print(month, data['all_labelled']['queries'], single['queries'], single['paired']['net_hits'])


if __name__ == '__main__':
    main()
