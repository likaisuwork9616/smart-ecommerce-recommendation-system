"""Retrospectively replicate the fixed all-page cold/warm category rules using May training only."""
import argparse
from collections import Counter
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import sqlite3

from scripts.audit_retailrocket_cart_support import DB, GAP_MS, ROOT
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of, training_catalog
from scripts.evaluate_july_returning_home_product_journey import july_product_top_ten
from scripts.evaluate_june_returning_product_page_fill_slot import OUTPUT as JUNE_RETURNERS
from scripts.evaluate_single_product_category_fill import MonthAudit, OUTPUT as CATEGORY_REFERENCE
from scripts.evaluate_single_product_next_view import FrozenProductPage, REASONS, score
from scripts.fit_july_returning_home import fit_model
from scripts.score_recommendation_acceptance import window_ms


OUTPUT = ROOT / 'reports/mainline/recommendation_june_single_product_category_fill_20261201.json'


def raw_evidence(db, windows):
    """Independently rebuild monthly view baskets and next moments from valid raw rows in SQL."""
    start, end = windows['validation']
    sql = """
        WITH seen_before AS (
            SELECT DISTINCT v FROM raw WHERE bad='' AND (
                (role='warmup' AND t>=? AND t<?) OR (role='train' AND t>=? AND t<?)
            )
        ), moments AS (
            SELECT v,t,GROUP_CONCAT(DISTINCT i) AS items, COUNT(DISTINCT i) AS n
            FROM raw WHERE role='train' AND t>=? AND t<? AND e='view' AND bad='' GROUP BY v,t
        ), ordered AS (
            SELECT *, LEAD(t) OVER visitor_clock AS next_t, LEAD(items) OVER visitor_clock AS next_items,
                   ROW_NUMBER() OVER visitor_clock AS position
            FROM moments WINDOW visitor_clock AS (PARTITION BY v ORDER BY t)
        )
        SELECT v,t,items,n,next_t,next_items,
            CASE WHEN t+?>? THEN 'right_censored'
                 WHEN next_t IS NULL THEN 'no_later_monthly_view'
                 WHEN next_t-t>? THEN 'next_monthly_view_beyond_horizon' ELSE 'labelled' END,
            CASE WHEN position=1 AND v IN (SELECT v FROM seen_before) THEN 1 ELSE 0 END
        FROM ordered ORDER BY v,t
    """
    partitions = {'single': Counter(), 'multiple': Counter()}
    all_labels, single_labels = hashlib.sha256(), hashlib.sha256()
    returners = []
    returner_count = 0
    for visitor, t, items, n, next_t, next_items, status, first_returning in db.execute(
            sql, (*windows['warmup'], *windows['train'], start, end, GAP_MS, end, GAP_MS)):
        shape = 'single' if n == 1 else 'multiple'
        partitions[shape]['all_view_timestamps'] += 1
        partitions[shape][status] += 1
        returner_count += first_returning
        historical = first_returning and n == 1 and next_t is not None and next_t - t <= GAP_MS
        if status != 'labelled' and not historical:
            continue
        targets = sorted(next_items.split(','), key=int)
        if status == 'labelled':
            digest_row(all_labels, [visitor, t, shape, targets])
            if n == 1:
                digest_row(single_labels, [visitor, t, items, next_t, targets])
        if historical:
            returners.append((visitor, t, items, next_t, targets))
    return {
        'partitions': {shape: {key: counts[key] for key in ('all_view_timestamps', *REASONS)}
                       for shape, counts in partitions.items()},
        'all_labelled_roster_sha256': all_labels.hexdigest(), 'single_labelled_roster_sha256': single_labels.hexdigest(),
        'returning_visitors_with_a_june_view': returner_count,
    }, returners


def returning_subset(records, month_end, training, archive):
    """The older first-view study accepted observed next views even inside the new right-censoring boundary."""
    digest = hashlib.sha256()
    positions = Counter()
    overlap = Counter()
    covered = 0
    for visitor, t, seed, next_t, targets in records:
        digest_row(digest, [visitor, t, seed, next_t, targets])
        ranking = training.rank(seed) if seed in training.catalog else ()
        rank = first_hit(ranking, targets)
        positions[rank] += 1
        covered += bool(ranking)
        if t + GAP_MS <= month_end:
            overlap['queries'] += 1
            overlap['with_ten'] += bool(ranking)
            overlap['c1_hits'] += rank is not None
    n = len(records)
    histogram = [positions[rank] for rank in range(1, TOP_K + 1)]
    if (n != archive['eligible_visitors'] or digest.hexdigest() != archive['eligible_two_view_roster_sha256']
            or covered != archive['with_top_ten_on_both_arms']
            or histogram != archive['baseline']['first_hit_counts_rank_1_to_10']):
        raise ValueError('June returning first-view roster or original C1 ranks differ from the previous study')
    return {
        'previous_eligible_visitors': n, 'previous_with_ten': covered, 'previous_c1_hits': sum(histogram),
        'previous_next_view_roster_sha256': digest.hexdigest(),
        'also_in_mature_all_page_roster': {key: overlap[key] for key in ('queries', 'with_ten', 'c1_hits')},
        'right_censored_by_all_page_rule': n - overlap['queries'],
    }


def study(*, observer_factory=None):
    archive = json.loads(JUNE_RETURNERS.read_bytes())
    windows = {key: window_ms(value) for key, value in archive['utc_windows_start_inclusive_end_exclusive'].items()}
    start, end = windows['validation']
    if windows['train'] != (1430697600000, 1433116800000) or (start, end) != (1433116800000, 1435708800000):
        raise ValueError('Expected the frozen May fit and June-only development window')
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        popular_page, model, fit = fit_model(db, windows['train'])
        if fit != archive['training'] or list(model.fallback[:TOP_K]) != popular_page:
            raise ValueError('May C1 or view popularity differs from the published June returning-view study')
        categories, popular, category_items, catalog_fit = training_catalog(db, windows['train'])
        if categories.keys() != model.model.support.keys() or tuple(popular) != model.fallback[:len(popular)]:
            raise ValueError('Category and product-page training catalogs or popular products disagree')
        page = FrozenProductPage(set(categories), model.fallback, lru_cache(maxsize=None)(lambda seed: july_product_top_ten(model, seed)),
                                 lambda seed: min(TOP_K, len(model.neighbors.get(seed, ()))))
        audit = MonthAudit(popular, category_items, lambda seed, t: category_as_of(db, seed, t)[0], page.direct_count)
        extra = observer_factory('2015-06', db, page) if observer_factory else None

        def observe(*query):
            audit.observe(*query)
            if extra is not None:
                extra(*query)

        rows = db.execute("""
            SELECT v,t,i FROM qualified WHERE role='train' AND e='view' AND t>=? AND t<? ORDER BY v,t
        """, (start, end))
        page_reference = score(rows, end, page, on_query=observe)
        evidence, legacy = raw_evidence(db, windows)
        if (evidence['partitions'] != page_reference['current_baskets']
                or evidence['all_labelled_roster_sha256'] != page_reference['all_labelled']['roster_sha256']
                or evidence['single_labelled_roster_sha256'] != page_reference['single_product_pages']['roster_sha256']
                or evidence['returning_visitors_with_a_june_view'] != archive['returning_visitors']):
            raise ValueError('Independent June raw and qualified cohorts differ')
        subset = returning_subset(legacy, end, page, archive)
        result = audit.report(page_reference)
    return {
        'role': 'June 2015 retrospective replication of preselected single-product category-fill policies',
        'fixed_policy_reference': CATEGORY_REFERENCE.relative_to(ROOT).as_posix(),
        'previous_june_training_and_returning_reference': JUNE_RETURNERS.relative_to(ROOT).as_posix(),
        'windows_utc_start_inclusive_end_exclusive': archive['utc_windows_start_inclusive_end_exclusive'],
        'june': {'training': {'c1_and_popularity': fit, 'category_popularity': catalog_fit},
                 'baseline': page_reference, 'raw_sql_checks': evidence, 'previous_returning_subset': subset, **result},
        'limits': 'June is retrospective, shares its training history with later development months, and contributes observations to the July and August fits. There is no recommendation exposure or prospective test.',
        'product_default': 'existing C1 browse list', 'formal_acceptance': 'pending independent roster',
        'formal_scored_queries': 0, 'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Recomputed June category-fill report differs from the published aggregate')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print('June', {key: value['all']['net_hits'] for key, value in result['june']['comparisons'].items()})


if __name__ == '__main__':
    main()
