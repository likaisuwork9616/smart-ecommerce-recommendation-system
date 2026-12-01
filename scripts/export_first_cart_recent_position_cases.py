"""Publish a first-rank gain and loss after moving the same recent-view product within the same ten."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT/'reports/mainline'
OUTPUT = REPORTS/'first_cart_recent_position_cases_20261201.json'
PAGE = ROOT/'docs/FIRST_CART_POSITION_REPLAYS.md'
SOURCES = {'recent_view':'近期瀏覽','cobuy':'直接共同購買','cross_category':'跨類購買','category':'同類熱門購買','popular':'全站熱門購買'}
EXAMPLES = (('gain','2015-08','T','八月新增首位'),('loss','2015-07','U','七月失去首位'))


def select(db,month,wanted,prefix,original,checked,ranking):
    from scripts import audit_first_cart_recent_view as audit
    from scripts import evaluate_first_cart_recent_position as model
    from scripts.evaluate_cart_recommendations import digest_row
    from scripts.verify_purchase_category_to_item import first
    from scripts.evaluate_first_cart_recent_view import WINDOW

    best,case = None,None
    pool=Counter()
    fingerprint=sha256()

    def observe(row,old,why,targets,old_rank):
        nonlocal best,case
        new,position=model.reposition(old,why=='replaced')
        new_rank=first(new,targets) if targets is not None else None
        digest_row(fingerprint,[row.visitor,row.first,why,position,new,targets,new_rank])
        if targets is None or (old_rank==1)==(new_rank==1):
            return
        kind='gain' if new_rank==1 else 'loss'
        pool[kind]+=1
        priority=(len(targets),row.first,int(row.visitor))
        if kind!=wanted or (best is not None and best<=priority):
            return
        picked=old[-1][0]
        seed=row.added[0]
        ids=dict.fromkeys((seed,*targets,picked,*(i for i,_ in old)))
        names={i:f'{prefix}{n:02d}' for n,i in enumerate(ids,1)}
        clock=db.execute("""SELECT MAX(t) FROM qualified WHERE v=? AND i=? AND e='view' AND t>=? AND t<?
                            AND role IN ('train','validation')""",(row.visitor,picked,row.first-WINDOW,row.first)).fetchone()[0]
        if clock is None or old[-1][1]!='recent_view' or new[0]!=(picked,'recent_view'):
            raise ValueError('Missing strict pre-cart view or unexpected first-rank movement')
        def arm(slots,rank):
            return {'first_hit':rank,'slots':[[names[i],source] for i,source in slots]}
        best=priority
        case={'month':month,'cart_item':names[seed],'recent_item':names[picked],
              'other_purchased':[names[i] for i in targets],'also_bought_cart_item':seed in row.purchased,
              'view_to_cart_ms':row.first-clock,'cart_to_order_ms':row.order_time-row.first,
              'before':arm(old,old_rank),'after':arm(new,new_rank)}
    if audit.month_audit(db,month,original,observe)!=checked or fingerprint.hexdigest()!=ranking['ranked_hash']:
        raise ValueError('Case selection failed to reconstruct the frozen month')
    if not case or (pool['gain'],pool['loss'])!=(ranking['first_rank']['gained'],ranking['first_rank']['lost']):
        raise ValueError('Case pool differs from the scored first ranks')
    case['monthly_group_size']=pool[wanted]
    return case


def build():
    from scripts import audit_first_cart_recent_view as audit
    from scripts import evaluate_first_cart_recent_position as model
    from scripts import evaluate_first_cart_recent_view as recent
    from scripts.evaluate_cart_recommendations import DB
    old,checked,ranking=(json.loads(path.read_bytes())['months'] for path in (recent.OUTPUT,audit.OUTPUT,model.OUTPUT))
    with closing(sqlite3.connect((ROOT/DB).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        cases={k:select(db,m,k,p,old[m],checked[m],ranking[m]) for k,m,p,_ in EXAMPLES}
    return {'schema_version':1,'cases':cases,'selection':'Fewest other purchased items, earliest cart, then visitor numeric tie within each stated month and gain/loss.',
            'reserved_test_ranked_queries':0}


def clock_text(milliseconds):
    seconds=milliseconds//1000
    return f'{seconds//60} 分 {seconds%60} 秒'


def page(data):
    result=['# 購物車最近瀏覽商品前移，哪一席猜中了下一單？','',
            '兩張榜使用同樣十件商品。左邊把最近瀏覽商品排第十，右邊將它移到直接共同購買席之後。兩例都沒有直接席，因此移到第一。粗體及「實際買入」標記下一筆交易中的其他商品。','']
    for kind,month,prefix,title in EXAMPLES:
        r=data['cases'][kind]
        targets=r['other_purchased']
        before,after=r['before'],r['after']
        for arm in (before,after):
            slots=arm['slots']
            first=next((i for i,(item,_) in enumerate(slots,1) if item in targets),None)
            if (len(slots)!=10 or len({i for i,_ in slots})!=10 or first!=arm['first_hit']
                    or not all(i.startswith(prefix) and i[len(prefix):].isdigit() and s in SOURCES for i,s in slots)):
                raise ValueError('Public rank, alias, source or first hit does not match the actual transaction')
        if (r['month']!=month or (after['first_hit']==1)!=(kind=='gain') or (before['first_hit']==1)!=(kind=='loss')
                or before['slots'][-1]!=[r['recent_item'],'recent_view'] or after['slots'] != [before['slots'][-1],*before['slots'][:-1]]
                or not (0<r['view_to_cart_ms']<=1_800_000 and 0<r['cart_to_order_ms']<=1_800_000)):
            raise ValueError('Public case fails the named promotion or chronological conditions')
        actual=[r['cart_item'],*targets] if r['also_bought_cart_item'] else targets
        result += [f'## {title}','',f"先看商品 {r['recent_item']}，約 {clock_text(r['view_to_cart_ms'])}後將 {r['cart_item']} 加入購物車。再過約 {clock_text(r['cart_to_order_ms'])}，下一筆交易買了 {'、'.join(actual)}。本例評分的其他商品為 {'、'.join(targets)}。",'',
                   f"首次命中從第 {before['first_hit']} 名到第 {after['first_hit']} 名。這個月同類結果有 {r['monthly_group_size']} 人。",'',
                   '| 名次 | 最近商品留第十席 | 最近商品前移 |','| ---: | --- | --- |']
        for i,(a,b) in enumerate(zip(before['slots'],after['slots'],strict=True),1):
            def cell(slot):
                item,source=slot
                return f"**{item} · {SOURCES[source]} · 實際買入**" if item in targets else f'{item} · {SOURCES[source]}'
            result.append(f'| {i} | {cell(a)} | {cell(b)} |')
        result.append('')
    result+=['八月有新增首位、沒有失去首位，因此用七月呈現失去案例。各組先選其他購入商品最少，再以加購時間和匿名訪客代號排序。商品代號僅在各自案例內對應。這些是已看過的開發交易。[三個月成效與代價](FIRST_CART_RECENT_VIEW.md#保留直接配對後的前移結果) · [匿名回放明細](../reports/mainline/first_cart_recent_position_cases_20261201.json)','']
    return '\n'.join(result)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    group=cli.add_mutually_exclusive_group()
    group.add_argument('--check',action='store_true')
    group.add_argument('--public-only',action='store_true')
    args=cli.parse_args()
    data=json.loads(OUTPUT.read_bytes()) if args.public_only else build()
    markdown=page(data)
    scores=json.loads((REPORTS/'first_cart_recent_position_20261201.json').read_bytes())['months']
    for name,month,_,_ in EXAMPLES:
        if data['cases'][name]['monthly_group_size']!=scores[month]['first_rank']['gained' if name=='gain' else 'lost']:
            raise SystemExit('The case pool differs from the published monthly score')
    if args.check or args.public_only:
        if json.loads(OUTPUT.read_bytes())!=data or PAGE.read_text(encoding='utf8')!=markdown:
            raise SystemExit('Published rank promotion cases or their tables differ')
    else:
        OUTPUT.write_text(json.dumps(data,indent=2)+'\n',encoding='utf8',newline='\n')
        PAGE.write_text(markdown,encoding='utf8',newline='\n')
    print({k:(v['before']['first_hit'],v['after']['first_hit'],v['monthly_group_size']) for k,v in data['cases'].items()})


if __name__=='__main__':
    main()
