"""Compare the same ten first-cart products, preserving direct cobuys ahead of the one recent-view seat."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import math
import sqlite3

from scripts import audit_first_cart_recent_view as audit
from scripts import evaluate_first_cart_recent_view as recent
from scripts.evaluate_cart_recommendations import DB, ROOT, digest_row
from scripts.evaluate_single_product_category_fill import PairedQueries
from scripts.score_recommendation_acceptance import Arm
from scripts.verify_purchase_category_to_item import interval


SPEC = 'edf2c70ce7c6d75c48f60f3fe186f07e58259438'
OUTPUT = ROOT / 'reports/mainline/first_cart_recent_position_20261201.json'


def reposition(slots, changed):
    if not changed:
        return slots,None
    if len(slots) != 10 or slots[-1][1] != 'recent_view':
        raise ValueError('Only a newly inserted personal tenth seat is eligible')
    direct = sum(source == 'cobuy' for _,source in slots)
    if any(source != 'cobuy' for _,source in slots[:direct]):
        raise ValueError('Direct cobuys must already be a contiguous protected prefix')
    return slots[:direct]+[slots[-1]]+slots[direct:-1],direct+1


def score_month(db,month,original,checked):
    candidate,paired = Arm(),PairedQueries()
    by_rank, by_rank_scored, directions, by_old_source = Counter(),Counter(),Counter(),Counter()
    clusters, moved = {}, Counter()
    transition, fingerprint = Counter(),sha256()

    def observe(row,old,reason,targets,old_rank):
        new,position = reposition(old,reason=='replaced')
        if len(new) != len(old) or set(new) != set(old) or [s for s in new if s[1]!='recent_view'] != [s for s in old if s[1]!='recent_view']:
            raise ValueError('A rank comparison must preserve products, sources and the order of every other item')
        if new[:(position or 1)-1] != old[:(position or 1)-1]:
            raise ValueError('A protected direct purchase rank changed')
        new_rank = candidate.add(new,targets)
        did_move = new != old
        moved['opportunities'] += did_move
        if position is not None:
            by_rank[position] += 1
        digest_row(fingerprint,[row.visitor,row.first,reason,position,new,targets,new_rank])
        if targets is None:
            return
        moved['scored'] += did_move
        if position is not None:
            by_rank_scored[position] += 1
        if (old_rank is None) != (new_rank is None):
            raise ValueError('Changing only order cannot gain or lose a top-ten hit')
        if old_rank is None:
            direction = 'both_miss'
        elif old_rank == new_rank:
            direction = 'same_first_hit'
        else:
            direction = 'earlier' if new_rank < old_rank else 'later'
            if not did_move or (direction=='later' and new_rank != old_rank+1):
                raise ValueError('Only moved rankings can affect first hits; other items shift at most one place')
        directions[direction] += 1
        paired.add(row.visitor,old_rank,new_rank,did_move)
        first_delta = int(new_rank==1)-int(old_rank==1)
        if first_delta < 0:
            by_old_source[old[0][1]] += 1
        transition[old_rank==1,new_rank==1] += 1
        units=(2520//new_rank if new_rank else 0)-(2520//old_rank if old_rank else 0)
        clusters[row.visitor]=(1,first_delta,units)

    if audit.month_audit(db,month,original,observe) != checked:
        raise ValueError('Reconstructed raw history or previously published tenth-seat outcomes differ')
    arm = candidate.summary(original['opportunities'])[0]
    pair = paired.report()
    intervals = interval(clusters)
    old = original['recent']
    before, after = old['rank_one_hits'], arm['rank_one_hits']
    gained, lost = transition[False,True],transition[True,False]
    if (arm['with_ten'] != old['with_ten'] or arm['hit_queries'] != old['hit_queries'] or after-before != gained-lost
            or pair['candidate_only_gained'] or pair['baseline_only_lost'] or pair['changed_rankings'] != moved['scored']
            or sum(by_rank.values()) != original['reasons_all']['replaced']
            or not all(math.isclose(a,b,abs_tol=1e-14) for a,b in
                       zip(intervals['mrr_delta'],pair['visitor_bootstrap']['mrr_at_10_delta_95_percentile'],strict=True))):
        raise ValueError('Coverage, first-rank pairing or paired MRR interval differs')
    return {'opportunities':original['opportunities'],'scored':original['scored'],'actually_moved':dict(moved),
            'destination_among_personalized_all':dict(sorted(by_rank.items())),
            'destination_among_personalized_scored':dict(sorted(by_rank_scored.items())),
            'hit_at_10_both_arms':arm['hit_queries'],'first_hit_directions':dict(sorted(directions.items())),
            'first_rank':{'baseline':before,'promoted':after,'gained':gained,'lost':lost,'net':gained-lost,
                          'hit_rate_delta_pp':100*(gained-lost)/original['scored'],
                          'paired_ci_pp':[100*x for x in intervals['hit_rate_delta']],
                          'lost_by_previously_first_source':dict(sorted(by_old_source.items()))},
            'baseline_mrr':old['mrr_at_10'],'promoted_mrr':arm['mrr_at_10'],'mrr_delta':pair['mrr_at_10_delta'],
            'mrr_delta_paired_ci':intervals['mrr_delta'], 'ranked_hash':fingerprint.hexdigest(),
            'baseline_hash':original['recent_sha256']}


def build():
    originals = json.loads(recent.OUTPUT.read_bytes())['months']
    checked = json.loads(audit.OUTPUT.read_bytes())['months']
    with closing(sqlite3.connect((ROOT/DB).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        months = {month:score_month(db,month,originals[month],checked[month]) for month in audit.cart.CART_MONTHS}
    return {'role':'Historical development; same ten products in each pair','specification_commit':SPEC,
            'months':months,'formal_scored_visitors':0,'reserved_test_ranked_queries':0}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--check',action='store_true')
    args=cli.parse_args()
    data=build()
    # JSON encodes integer destination ranks as string keys.
    encoded=json.dumps(data,indent=2,allow_nan=False)+'\n'
    if args.check:
        if encoded != OUTPUT.read_text(encoding='utf8'):
            raise SystemExit('First-cart personal rank comparison differs')
    else:
        OUTPUT.write_text(encoded,encoding='utf8',newline='\n')
    for m,r in data['months'].items():
        print(m,r['first_rank'],r['first_hit_directions'],r['mrr_delta'],r['mrr_delta_paired_ci'])


if __name__=='__main__':
    main()
