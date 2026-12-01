"""Pair the original served purchase list directly with the fully composed recent-view candidate."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts import audit_first_cart_recent_view as audit
from scripts import evaluate_first_cart_recent_position as positioning
from scripts import evaluate_first_cart_recent_view as recent
from scripts.evaluate_cart_purchase_category_increment import OUTPUT as LAYERS
from scripts.evaluate_cart_recommendations import DB,ROOT,digest_row
from scripts.evaluate_single_product_category_fill import PairedQueries
from scripts.score_recommendation_acceptance import Arm


OUTPUT=ROOT/'reports/mainline/first_cart_served_to_personal_20261201.json'


def build():
    def months(path):
        return json.loads(path.read_bytes())['months']
    base,checked,planned,layers=map(months,(recent.OUTPUT,audit.OUTPUT,positioning.OUTPUT,LAYERS))
    results={}
    with closing(sqlite3.connect((ROOT/DB).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        for month in audit.cart.CART_MONTHS:
            before,after,pair=Arm(),Arm(),PairedQueries()
            top=Counter()
            digest=sha256()
            def collect(row,current,tenth,reason,targets):
                ordered,position=positioning.reposition(tenth,reason=='replaced')
                a,b=before.add(current,targets),after.add(ordered,targets)
                digest_row(digest,[row.visitor,row.first,reason,position,ordered,targets,b])
                if targets is not None:
                    pair.add(row.visitor,a,b,[i for i,_ in current]!=[i for i,_ in ordered])
                    top[a==1,b==1]+=1
            if audit.month_audit(db,month,base[month],compare_served=collect)!=checked[month]:
                raise ValueError('The originally verified customer timelines changed')
            n=base[month]['opportunities']
            original,personal=before.summary(n)[0],after.summary(n)[0]
            result=pair.report()
            if (original!=layers[month]['arms']['current'] or digest.hexdigest()!=planned[month]['ranked_hash']
                    or original['with_ten']!=personal['with_ten'] or personal['hit_queries']!=planned[month]['hit_at_10_both_arms']
                    or personal['mrr_at_10']!=planned[month]['promoted_mrr'] or personal['rank_one_hits']!=planned[month]['first_rank']['promoted']
                    or result['net_hits']!=sum((layers[month]['same_vs_current']['net_hits'],layers[month]['cross_vs_same']['net_hits'],
                                               base[month]['paired']['net_hits']))):
                raise ValueError('The historical endpoints or telescoping hit differences changed')
            results[month]={'opportunities':n,'scored':result['scored_queries'],'covered_both':original['with_ten'],
                            'served_hits':original['hit_queries'],'personal_hits':personal['hit_queries'],
                            'served_rank_one_hits':original['rank_one_hits'],'personal_rank_one_hits':personal['rank_one_hits'],
                            'top_one_gained':top[False,True],'top_one_lost':top[True,False],
                            'paired':result,'personal_ranked_hash':digest.hexdigest()}
    return {'role':'Direct paired endpoints in already examined development months. No independent acceptance.',
            'baseline':'served cobuy then global purchase popularity','candidate':'cross-category fallback, eligible recent view, placed after direct cobuys',
            'months':results,'formal_scored_visitors':0,'reserved_test_ranked_queries':0}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--check',action='store_true')
    args=cli.parse_args()
    result=build()
    if args.check:
        if result!=json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Served-to-personal paired comparison differs')
    else:
        OUTPUT.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf8',newline='\n')
    for month,r in result['months'].items():
        p=r['paired']
        print(month,r['served_hits'],r['personal_hits'],p['candidate_only_gained'],p['baseline_only_lost'],p['net_hits'],
              p['mrr_at_10_delta'],p['visitor_bootstrap']['hit_rate_delta_95_percentage_points'])


if __name__=='__main__':
    main()
