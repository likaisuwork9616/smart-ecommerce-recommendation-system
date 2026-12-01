"""Reconcile the three published first-cart recency studies using only standard-library arithmetic."""
import json
from math import isclose
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT/'reports/mainline'
MONTHS = ('2015-06','2015-07','2015-08')


def require(ok,message):
    if not ok:
        raise ValueError(message)


def check_month(row,audit,promotion):
    n=row['scored']
    before,after=row['baseline'],row['recent']
    pair=row['paired']
    hit,miss=pair['candidate_only_gained'],pair['baseline_only_lost']
    net=hit-miss
    require(n==audit['scored']==promotion['scored']==pair['scored_queries']==pair['distinct_visitors']
            and n==sum(row['reasons_scored'].values()) and row['opportunities']==audit['opportunities']==promotion['opportunities']
            and row['opportunities']==sum(row['reasons_all'].values()),'Monthly roster or reason partition differs')
    require(before['with_ten']==after['with_ten'] and pair['both_missed']+pair['both_hit']+hit+miss==n
            and pair['net_hits']==net and before['hit_queries']==pair['both_hit']+miss and after['hit_queries']==pair['both_hit']+hit
            and pair['changed_rankings']==row['reasons_scored']['replaced'],'Tenth-seat coverage, hits or paired counts differ')
    for arm,label in ((before,'baseline'),(after,'candidate')):
        ranks=arm['first_hit_counts_rank_1_to_10']
        require(len(ranks)==10 and min(ranks)>=0 and sum(ranks)==arm['hit_queries']==pair[label]['hits_at_10']
                and ranks==pair[label]['first_hit_counts_rank_1_to_10']
                and isclose(sum(count/r for r,count in enumerate(ranks,1))/n,arm['mrr_at_10'],abs_tol=1e-12),
                'First-hit distribution or MRR differs')
    require(before['first_hit_counts_rank_1_to_10'][:9]==after['first_hit_counts_rank_1_to_10'][:9]
            and isclose(net/n/10,pair['mrr_at_10_delta'],abs_tol=1e-12)
            and isclose(100*net/n,pair['hit_rate_change_percentage_points'],abs_tol=1e-12),'Tenth-seat rank or effect differs')
    ci=pair['visitor_bootstrap']
    for a,b in (('hit_rate_delta','hit_rate_delta_95_percentile'),('mrr_delta','mrr_at_10_delta_95_percentile')):
        require(all(isclose(x,y,abs_tol=1e-12) for x,y in zip(audit['independent_paired_intervals'][a],ci[b],strict=True)),
                'Independent timing audit gives a different paired interval')
    reasons=audit['misses_by_reason']
    require(row['original_sha256']==audit['original_sha256'] and row['recent_sha256']==audit['recent_sha256']==promotion['baseline_hash']
            and sum(reasons.values())==audit['baseline_misses']==n-before['hit_queries'] and reasons['rescued_at_ten']==hit
            and hit+reasons['tie_includes_target']+reasons['only_older_target']==audit['misses_with_mutable_tenth_and_any_recent_target'],
            'Published roster fingerprints or prior-view target counts differ')
    first=promotion['first_rank']
    directions=promotion['first_hit_directions']
    require(promotion['hit_at_10_both_arms']==after['hit_queries']==n-directions['both_miss']
            and sum(directions.values())==n and first['baseline']==after['rank_one_hits']
            and first['promoted']-first['baseline']==first['net']==first['gained']-first['lost']
            and sum(first['lost_by_previously_first_source'].values())==first['lost']
            and sum(promotion['destination_among_personalized_scored'].values())==row['reasons_scored']['replaced']
            and sum(promotion['destination_among_personalized_all'].values())==row['reasons_all']['replaced']
            and isclose(promotion['baseline_mrr'],after['mrr_at_10'],abs_tol=1e-12)
            and isclose(promotion['promoted_mrr']-promotion['baseline_mrr'],promotion['mrr_delta'],abs_tol=1e-12),
            'Promoted first ranks, movement totals or MRR disagree')
    return {'opportunities':row['opportunities'],'scored':n,'tenth_seat_net_hits':net,'promoted_net_first_hits':first['net']}


def verify():
    def read(file):
        data=json.loads((REPORTS/file).read_bytes())
        require(set(data['months'])==set(MONTHS) and data['formal_scored_visitors']==data['reserved_test_ranked_queries']==0,
                'Unexpected development scope')
        return data['months']
    scores,audit,promoted=(read(name) for name in ('first_cart_recent_view_20261201.json',
                           'first_cart_recent_view_reach_20261201.json','first_cart_recent_position_20261201.json'))
    direct=read('first_cart_served_to_personal_20261201.json')
    layers=read('first_cart_purchase_category_increment_20261201.json')
    result={}
    for m in MONTHS:
        result[m]=check_month(scores[m],audit[m],promoted[m])
        row=direct[m]
        p=row['paired']
        served=layers[m]['arms']['current']['hit_queries']
        personal=scores[m]['recent']['hit_queries']
        require(row['served_hits']==served and row['personal_hits']==personal
                and row['scored']==p['scored_queries']==result[m]['scored']
                and p['both_hit']+p['baseline_only_lost']==served and p['both_hit']+p['candidate_only_gained']==personal
                and p['net_hits']==personal-served and row['personal_ranked_hash']==promoted[m]['ranked_hash'],
                'Direct served-to-personal paired comparison differs from the verified endpoints')
        result[m]['served_to_personal_net_hits']=p['net_hits']
    return result


if __name__=='__main__':
    print(json.dumps(verify(),indent=2))
