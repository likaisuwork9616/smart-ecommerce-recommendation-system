"""Render the public Olist timing comparison from checked-in aggregate counts."""
import argparse
from io import BytesIO
import json

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D

from scripts.plot_development_item_funnel import INK, MUTED, ROOT, chinese_font


REPORTS = ROOT / 'reports/mainline'
OUTPUT = ROOT / 'docs/images/olist-promised-day-low-review-reach.png'
TEAL, ORIGINAL = '#116b66', '#5d5190'


def draw(report, creation):
    fig = plt.figure(figsize=(11, 7.6), facecolor='white')
    total = report['all_three_months']
    groups = total['paired_groups']
    extra = groups['promised_day_only']['low']
    total_low = total['all_original_orders']['low']
    reason = total['added_low_by_original_delivery_state']
    if (total['net_additional_low'] != extra or groups['delivery_only']['low'] != 0 or sum(reason.values()) != extra
            or creation['all_three_months']['original_added_low'] != extra):
        raise ValueError('This figure requires the reported all-gains paired comparison')
    fig.text(.065, .925, '晚到訂單，等到送達才看會錯過多少低星？', size=24, weight='bold', color=INK)
    fig.text(.065, .862, f"同一批 {total['all_original_orders']['orders']:,} 張核准訂單中，{total_low:,} 張後來留下低星。"
             "下圖計算在首答前可觀察到的低星數。", size=12, color=MUTED)
    ax = fig.add_axes([.17,.53,.73,.22])
    for index, (month,row) in enumerate(report['months'].items()):
        y = 2-index
        old, new = row['late_at_delivery']['low'], row['promised_day']['low']
        ax.plot([old,new],[y,y], color='#bdc9c8', linewidth=3.5, zorder=1)
        for n, color in ((old,ORIGINAL),(new,TEAL)):
            ax.scatter(n, y, s=85, color=color, zorder=3)
            ax.annotate(f'{n:,}', (n,y), xytext=(0,9), textcoords='offset points', ha='center', fontsize=12, color=color, weight='bold')
    ax.set(yticks=[2,1,0],yticklabels=list(report['months']),ylim=(-.37,2.55),xlim=(0,800),xticks=[0,200,400,600,800])
    ax.tick_params(axis='both', colors=MUTED, length=0, labelsize=11, pad=7)
    ax.grid(axis='x', color='#e4e9e7')
    for spine in ax.spines.values():
        spine.set_visible(False)
    fig.legend([Line2D([],[],marker='o',color=ORIGINAL,linestyle='none',markersize=8),
                Line2D([],[],marker='o',color=TEAL,linestyle='none',markersize=8)],
               ['實際晚到送達時，仍未答評', '承諾日翌日零時，仍無送達或回答紀錄'],
               loc='upper left', bbox_to_anchor=(.059,.837), ncol=2, frameon=False, handletextpad=.25, fontsize=11)
    fig.text(.065,.427, f"三個月共新增 {extra:,} 張低星，失去 0 張", size=17, weight='bold', color=INK)
    # Separate the reasons at their actual relative widths, label in a table below for mobile legibility.
    ax2=fig.add_axes([.065,.362,.84,.030])
    parts=[('送達時已回答', reason['answer_at_or_before_delivery'], TEAL),
           ('一直缺送達時間', reason['no_delivery_timestamp'], '#b16940'),
           ('送達時已到 60 天期限', reason['delivery_at_or_after_h60'], ORIGINAL)]
    start=0
    for _, value, color in parts:
        ax2.barh(0, value, left=start, height=1, color=color, edgecolor='white')
        start += value
    ax2.set(xlim=(0,extra),ylim=(-.5,.5))
    ax2.axis('off')
    for x,(label,value,color) in zip((.065,.385,.67),parts,strict=True):
        fig.text(x,.304, f'{label}  {value:,} 張', color=color, weight='bold', size=12)
    time = total['time_in_hours']['time_to_answer_for_added_low']['hours_median']
    net = total['net_low_after_removing_all_missing_delivery_timestamps']
    fig.text(.065,.210, f'剔除始終缺送達紀錄的訂單後，仍多涵蓋 {net:,} 張低星。', size=15, weight='bold', color=INK)
    fig.text(.065,.155, f'新增低星從查看點到第一筆回答的中位時間為 {time:.2f} 小時。', size=12, color=MUTED)
    fig.text(.065,.084, 'Olist 歷史開發月。低星為核准後 60 天內的有效首答 1–2 星。', size=10, color=MUTED)
    fig.text(.065,.042, '快照缺承諾日的改版與首次入庫時間。實際聯絡、問卷寄達和介入效果仍待驗。', size=10, color=MUTED)
    return fig


def main():
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('--check', action='store_true')
    check=args.parse_args().check
    report, creation=(json.loads((REPORTS/name).read_bytes()) for name in
                      ('olist_promised_day_review_reach_20261201.json','olist_review_creation_timing_20261201.json'))
    with plt.rc_context({'font.family':chinese_font(), 'text.color':INK, 'axes.unicode_minus':False}):
        figure=draw(report,creation)
        buffer=BytesIO()
        figure.savefig(buffer, format='png', dpi=150, metadata={'Title':'從承諾日與送達時點看低星訂單'})
        plt.close(figure)
    if check:
        if buffer.getvalue()!=OUTPUT.read_bytes():
            raise SystemExit('Published Olist timing figure differs')
    else:
        OUTPUT.write_bytes(buffer.getvalue())


if __name__=='__main__':
    main()
