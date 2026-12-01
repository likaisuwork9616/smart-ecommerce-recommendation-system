"""Plot first-cart recency accuracy and the independently verified ceiling from public aggregates."""
import argparse
from io import BytesIO
import json

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt

from scripts.plot_development_item_funnel import INK, MUTED, ROOT, chinese_font


OUT = ROOT / 'docs/images/first-cart-recent-view-june-august.png'
REPORTS = ROOT / 'reports/mainline'
MONTHS = (('2015-06','六月'),('2015-07','七月'),('2015-08','八月'))
TEAL, PALE = '#116b66','#b5d5cc'


def render(scores,audit):
    fig = plt.figure(figsize=(11.4,8.1),facecolor='white')
    fig.text(.06,.925,'購物車的第十席，留給剛看過的商品有用嗎？',size=23,weight='bold')
    fig.text(.06,.865,'觀察首次單件加購後 30 分鐘內的下一筆完整交易，猜其他買入商品。每月每人算一次。',size=12.1,color=MUTED)
    xs=(.06,.245,.425,.552,.665,.78,.932)
    for i,title in enumerate(('開發月','可評訪客','原跨類榜命中','留席後命中','新增／失去','淨增人數','MRR@10 差')):
        fig.text(xs[i],.789,title,ha='left' if i==0 else 'right',size=11.6,color=MUTED)
    for n,(month,label) in enumerate(MONTHS):
        s=scores[month]
        p=s['paired']
        vals=(label,f"{s['scored']} 人",s['baseline']['hit_queries'],s['recent']['hit_queries'],
              f"{p['candidate_only_gained']}／{p['baseline_only_lost']}",f"{p['net_hits']:+d}",f"{p['mrr_at_10_delta']:+.5f}")
        for i,v in enumerate(vals):
            fig.text(xs[i],.733-n*.057,str(v),ha='left' if i==0 else 'right',size=14.8,
                     color=TEAL if i in (3,5) else INK,weight='bold' if i in (0,3,5) else 'normal')
    fig.text(.06,.525,'前十命中率差',size=16.5,weight='bold')
    fig.text(.535,.525,'有多少人其實曾經看過答案？',size=16.5,weight='bold')
    fig.text(.06,.482,'圓點為差值，橫線為成對 95% 區間（百分點）。',size=10.4,color=MUTED)
    fig.text(.535,.482,'深色為已救回人數，淺色為選對較早瀏覽最多還能救回的人數。',size=10.2,color=MUTED)
    left=fig.add_axes([.117,.245,.334,.193])
    right=fig.add_axes([.585,.245,.326,.193])
    for chart in (left,right):
        chart.set_yticks([2,1,0],labels=[label for _,label in MONTHS])
        chart.set_ylim(-.46,2.53)
        chart.grid(axis='x',color='#e2e9e7',lw=.7)
        chart.set_axisbelow(True)
        chart.tick_params(colors=MUTED,length=0,labelsize=10.2,pad=5)
        for spine in chart.spines.values():
            spine.set_visible(False)
    left.set(xlim=(0,21),xticks=[0,5,10,15,20])
    right.set(xlim=(0,55),xticks=[0,10,20,30,40,50])
    for n,(month,_) in enumerate(MONTHS):
        p=scores[month]['paired']
        delta=p['hit_rate_change_percentage_points']
        lo,hi=p['visitor_bootstrap']['hit_rate_delta_95_percentage_points']
        y=2-n
        left.errorbar(delta,y,xerr=[[delta-lo],[hi-delta]],fmt='o',capsize=4,color=TEAL,lw=2.5)
        left.annotate(f'{delta:+.2f}',(delta,y),xytext=(0,7),textcoords='offset points',ha='center',color=TEAL,size=10.2,weight='bold')
        hit=p['candidate_only_gained']
        limit=audit[month]['misses_with_mutable_tenth_and_any_recent_target']
        if hit!=audit[month]['misses_by_reason']['rescued_at_ten'] or limit<hit:
            raise ValueError('Paired gains and raw reach differ')
        right.barh(y,hit,height=.47,color=TEAL)
        right.barh(y,limit-hit,left=hit,height=.47,color=PALE)
        right.text(hit/2,y,str(hit),color='white',ha='center',va='center',size=10.8,weight='bold')
        right.text(hit+(limit-hit)/2,y,str(limit-hit),color=INK,ha='center',va='center',size=10.8,weight='bold')
    all_n=sum(row['opportunities'] for row in scores.values())
    replaced=sum(row['reasons_all']['replaced'] for row in scores.values())
    fig.text(.06,.149,f'三個月 {all_n:,} 次可追蹤加購，實際換席 {replaced:,} 次（{replaced/all_n:.1%}）。',size=15,color=TEAL,weight='bold')
    fig.text(.06,.093,'只有末席為同類或全站熱門才可換。右圖用實際交易回推可救回的上限；實際成交增量仍待曝光與分派驗證。',size=10.6,color=MUTED)
    fig.text(.06,.042,'2015 年六月至八月歷史開發回測。按訪客成對重抽 2,000 次。Roman Zykov／Retailrocket，CC BY-NC-SA 4.0。',size=9.3,color=MUTED)
    return fig


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--check',action='store_true')
    args=cli.parse_args()
    scores,audit=(json.loads((REPORTS/f).read_bytes())['months'] for f in
                  ('first_cart_recent_view_20261201.json','first_cart_recent_view_reach_20261201.json'))
    with plt.rc_context({'font.family':chinese_font(),'text.color':INK,'axes.unicode_minus':False}):
        fig=render(scores,audit)
        buffer=BytesIO()
        fig.savefig(buffer,format='png',dpi=150,metadata={'Title':'購物車第十席的最近瀏覽商品'})
        plt.close(fig)
    if args.check:
        if OUT.read_bytes()!=buffer.getvalue():
            raise SystemExit('Published recency figure differs')
    else:
        OUT.write_bytes(buffer.getvalue())


if __name__=='__main__':
    main()
