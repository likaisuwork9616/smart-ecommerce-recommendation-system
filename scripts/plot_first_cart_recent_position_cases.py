"""Draw both real next-order rank promotions using only their published anonymous records."""
import argparse
from io import BytesIO
import json

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle

from scripts import export_first_cart_recent_position_cases as replays
from scripts.plot_development_item_funnel import INK, MUTED, ROOT, chinese_font


OUT=ROOT/'docs/images/first-cart-recent-position-cases.png'
SHORT={'cross_category':'跨類購買','category':'同類熱門','recent_view':'近期瀏覽','cobuy':'共同購買','popular':'全站熱門'}


def draw(data):
    replays.page(data)
    fig=plt.figure(figsize=(12.2,8.9),facecolor='white')
    fig.text(.05,.934,'剛看過的商品排第一，什麼時候有用？',size=24,weight='bold')
    fig.text(.05,.879,'同一批十件商品，只移動訪客剛看過的那一件。底色與「命中」標出下一筆交易買的其他商品。',size=12.3,color=MUTED)
    for left,(name,_,_,title) in zip((.049,.518),replays.EXAMPLES,strict=True):
        r=data['cases'][name]
        if len(r['other_purchased'])!=1 or not r['also_bought_cart_item']:
            raise ValueError('This two-case comparison expects one extra item alongside the original')
        target=r['other_purchased'][0]
        color='#126962' if name=='gain' else '#674b85'
        bg='#dcefe8' if name=='gain' else '#ece4f2'
        ax=fig.add_axes([left,.127,.433,.706])
        ax.set(xlim=(0,1),ylim=(0,1))
        ax.axis('off')
        def label(x,y,s,size=11,**kwargs):
            ax.text(x,y,s,fontsize=size,va='center',**kwargs)
        label(0,.97,title,17,weight='bold',color=color)
        label(0,.90,f"先看 {r['recent_item']}，約 {replays.clock_text(r['view_to_cart_ms'])}後加購 {r['cart_item']}。",11.9)
        label(0,.851,f"再過約 {replays.clock_text(r['cart_to_order_ms'])}，買了 {r['cart_item']} 和 {target}。",11.9)
        label(0,.766,'名次',10.5,color=MUTED)
        label(.12,.766,'留在第十席',12,weight='bold')
        label(.565,.766,'移到直接配對後',12,weight='bold')
        for index,(a,b) in enumerate(zip(r['before']['slots'],r['after']['slots'],strict=True)):
            y=.700-index*.058
            label(.017,y,str(index+1),11,color=MUTED)
            for x,(item,source) in ((.108,a),(.553,b)):
                hit=item==target
                if hit:
                    ax.add_patch(Rectangle((x-.006,y-.025),.432,.051,color=bg,lw=0))
                label(x+.009,y,item,11.8,weight='bold',color=color if hit else INK)
                label(x+.124,y,SHORT[source],10.4,color=color if hit else MUTED)
                if hit:
                    label(x+.32,y,'命中',10.4,weight='bold',color=color)
            ax.plot([0,1],[y-.03,y-.03],color='#e5eae8',lw=.6)
        label(0,.058,f"首次命中由第 {r['before']['first_hit']} 名移到第 {r['after']['first_hit']} 名。",15,weight='bold',color=color)
    months=json.loads((replays.REPORTS/'first_cart_recent_position_20261201.json').read_bytes())['months']
    aug,jul=(months[m]['first_rank'] for m in ('2015-08','2015-07'))
    fig.text(.05,.093,f"兩例均無直接共同購買席。八月新增 {aug['gained']} 筆首位命中、失去 {aug['lost']} 筆。"
             f"七月新增 {jul['gained']} 筆、失去 {jul['lost']} 筆。",size=11,color=MUTED)
    fig.text(.05,.044,'每例使用獨立匿名代號。時間為歷史事件間隔。Roman Zykov／Retailrocket，CC BY-NC-SA 4.0。',size=9.7,color=MUTED)
    return fig


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--check',action='store_true')
    args=cli.parse_args()
    data=json.loads(replays.OUTPUT.read_bytes())
    with plt.rc_context({'font.family':chinese_font(),'text.color':INK}):
        figure=draw(data)
        buffer=BytesIO()
        figure.savefig(buffer,format='png',dpi=150,metadata={'Title':'購物車第十席前移的新增與失去首位'})
        plt.close(figure)
    if args.check:
        if OUT.read_bytes()!=buffer.getvalue():
            raise SystemExit('Published personal position comparison differs')
    else:
        OUT.write_bytes(buffer.getvalue())


if __name__=='__main__':
    main()
