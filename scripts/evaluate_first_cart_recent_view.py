"""Try a visitor's most recently viewed other product in the tenth fallback seat at first cart time."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import math
import sqlite3

from scripts import evaluate_first_cart_next_purchase as cart
from scripts.audit_first_cart_cross_gains import raw_rows
from scripts.audit_purchase_catalog_coverage_monthly import training_registry
from scripts.evaluate_cart_purchase_category_increment import JUNE, JULY_AUGUST
from scripts.evaluate_cart_recommendations import DB, ROOT, digest_row
from scripts.evaluate_single_product_category_fill import PairedQueries
from scripts.score_recommendation_acceptance import Arm


OUTPUT = ROOT / 'reports/mainline/first_cart_recent_view_20261201.json'
SPEC = '7be658240b098eaa8f43aeba15d4bcd3ddda1bed'
WINDOW = 30 * 60 * 1000
REASONS = ('outside_catalog','protected_tenth','no_qualifying_view','simultaneous_last_views','already_ranked','replaced')


def prior_views(db, visitor, at):
    return db.execute("""SELECT t,i FROM qualified WHERE v=? AND t>=? AND t<? AND e='view'
                         AND role IN ('train','validation') ORDER BY t DESC""", (visitor,at-WINDOW,at))


def replace_tenth(slots, seed, registry, views):
    """Views arrive in descending time. Exclude the seed and noncatalog items before resolving ties."""
    if not slots:
        return slots, 'outside_catalog', None
    if len(slots) != 10:
        raise ValueError('The frozen baseline expected an empty or full list')
    if slots[-1][1] not in ('category','popular'):
        return slots, 'protected_tenth', None
    latest, items = None, set()
    for clock, item in views:
        if latest is not None and clock < latest:
            break
        if item != seed and item in registry:
            latest = clock
            items.add(item)
    if not items:
        return slots, 'no_qualifying_view', None
    if len(items) > 1:
        return slots, 'simultaneous_last_views', latest
    item = items.pop()
    if any(existing == item for existing,_ in slots):
        return slots, 'already_ranked', latest
    return [*slots[:-1], (item,'recent_view')], 'replaced', latest


def study_month(db, month, original, accepted):
    _, cutoff, _ = cart.CART_MONTHS[month]
    registry, catalog = training_registry(db, cutoff)
    if catalog['ids_and_membership_sha256'] != accepted['training']['training_catalog_sha256']:
        raise ValueError('Personalized fallback training registry differs from the frozen serving universe')
    receipts = {'original':original['training'], 'candidate':accepted['training']}
    before, after, paired = Arm(), Arm(), PairedQueries()
    all_reasons, scored_reasons = Counter(), Counter()
    gains, losses, replaced_sources = Counter(), Counter(), Counter()
    seen = set()
    old_hash, new_hash = sha256(), sha256()
    for record in raw_rows(db,month,receipts):
        row = record.row
        if row.visitor in seen:
            raise ValueError('Each development visitor must occur only once per month')
        seen.add(row.visitor)
        seed = row.added[0]
        old = record.candidate
        if bool(old) != (seed in registry):
            raise ValueError('Baseline coverage differs from the pre-month catalog')
        # Only query visitor history for a mutable tenth seat. The transaction is used after predictions are set.
        history = prior_views(db,row.visitor,row.first) if old and old[-1][1] in ('category','popular') else ()
        new, reason, clock = replace_tenth(old,seed,registry,history)
        if clock is not None and not row.first-WINDOW <= clock < row.first:
            raise ValueError('Recent browse falls outside the allowed window')
        changed = reason == 'replaced'
        if len(new) != len(old) or new[:9] != old[:9] or len({i for i,_ in new}) != len(new):
            raise ValueError('A recent view can only replace the last fallback without duplicates')
        targets = tuple(i for i in row.purchased if i != seed) if row.outcome in cart.SCORED else None
        old_rank, new_rank = before.add(old,targets), after.add(new,targets)
        digest_row(old_hash,[row.visitor,row.first,seed,record.served,*record.version,old,targets,old_rank])
        digest_row(new_hash,[row.visitor,row.first,seed,reason,clock,new,targets,new_rank])
        all_reasons[reason] += 1
        if targets is None:
            continue
        scored_reasons[reason] += 1
        paired.add(row.visitor,old_rank,new_rank,changed)
        if changed:
            replaced_sources[old[-1][1]] += 1
        if (old_rank is None) != (new_rank is None):
            if not changed or (old_rank or new_rank) != 10:
                raise ValueError('Every gained or lost hit must occur at rank ten')
            if new_rank is None:
                losses[old[-1][0]] += 1
            else:
                gains[new[-1][0]] += 1
        elif old_rank != new_rank:
            raise ValueError('Both-hit visitors must keep their original first hit rank')
    n, scored = len(seen), sum(scored_reasons.values())
    baseline, candidate = before.summary(n)[0], after.summary(n)[0]
    pair = paired.report()
    if (old_hash.hexdigest() != accepted['cart_time_rankings_sources_targets_sha256'] or baseline != accepted['candidate']
            or n != accepted['eligible_first_carts'] or scored != accepted['scored_visitors']
            or baseline['with_ten'] != candidate['with_ten'] or pair['changed_rankings'] != scored_reasons['replaced']
            or (sum(gains.values()),sum(losses.values())) != (pair['candidate_only_gained'],pair['baseline_only_lost'])
            or not math.isclose(pair['mrr_at_10_delta'],pair['net_hits']/(10*scored),abs_tol=1e-14)):
        raise ValueError('Paired totals, rank identities or baseline roster differ')
    return {'opportunities':n,'scored':scored,'baseline':baseline,'recent':candidate,'paired':pair,
            'reasons_all':{k:all_reasons[k] for k in REASONS}, 'reasons_scored':{k:scored_reasons[k] for k in REASONS},
            'replaced_tenth_source_scored':dict(sorted(replaced_sources.items())),
            'gained_distinct_products':len(gains),'most_gains_one_product':max(gains.values(),default=0),
            'lost_distinct_products':len(losses), 'original_sha256':old_hash.hexdigest(),'recent_sha256':new_hash.hexdigest()}


def study():
    june = json.loads(JUNE.read_bytes())
    originals = {'2015-06':june['original'], **json.loads(cart.OUTPUT.read_bytes())['months']}
    previous = {'2015-06':june['cross_purchase'], **json.loads(JULY_AUGUST.read_bytes())['months']}
    uri = (ROOT / DB).resolve().as_uri()+'?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri,uri=True)) as db:
        months = {m:study_month(db,m,originals[m],previous[m]) for m in cart.CART_MONTHS}
    return {'specification_commit':SPEC,'lookback_ms':WINDOW,'role':'June, July and August historical development',
            'months':months,'formal_scored_visitors':0,'reserved_test_ranked_queries':0}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--check',action='store_true')
    args = cli.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('First-cart recent-view results differ')
    else:
        OUTPUT.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf8',newline='\n')
    for month, row in result['months'].items():
        pair = row['paired']
        print(month,row['opportunities'],row['reasons_all']['replaced'],row['scored'],pair['changed_rankings'],
              row['baseline']['hit_queries'],row['recent']['hit_queries'],pair['candidate_only_gained'],
              pair['baseline_only_lost'],pair['net_hits'],pair['mrr_at_10_delta'],flush=True)


if __name__ == '__main__':
    main()
