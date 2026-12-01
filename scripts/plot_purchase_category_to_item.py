"""Plot the predeclared cross-category purchase comparison and the remaining three-list misses."""
import argparse
from io import BytesIO
import json

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle

from scripts.plot_development_item_funnel import INK, MUTED, ROOT, chinese_font


REPORT = ROOT / 'reports/mainline/recommendation_purchase_category_to_item_20261201.json'
OUTPUT = ROOT / 'docs/images/purchase-cross-category-june-august.png'
MONTHS = {'2015-06': '六月', '2015-07': '七月', '2015-08': '八月'}
GREEN = '#176C65'


def draw(report):
    fig = plt.figure(figsize=(9.0, 8.25), facecolor='white')
    fig.text(.065, .935, '從商品類別出發，猜中同筆交易的搭配', size=21, weight='bold')
    fig.text(.065, .883, '保留直接共同購買席，再用其他訪客買這類商品時也買過的跨類商品補位。', size=11.5, color=MUTED)
    fig.text(.065, .802, '與原同類熱門榜逐筆比較', size=17, weight='bold')
    columns = [.07, .35, .61, .76, .915]
    for x, title in zip(columns, ['開發月', '可評查詢', '原榜 → 新榜命中', '新增／失去', '淨增']):
        fig.text(x, .748, title, ha='left' if x == columns[0] else 'right', size=11, color=MUTED)
    series = []
    for i, (key, month) in enumerate(MONTHS.items()):
        result = report['months'][key]
        pair = result['paired']
        cohort = result['previous_three_list_misses']
        base, new = (result['arms'][arm]['hit_queries'] for arm in ('category_baseline', 'cross_category_candidate'))
        added, lost = pair['candidate_only_gained'], pair['baseline_only_lost']
        if new - base != added - lost or cohort['queries'] != cohort['rescued'] + cohort['still_missed']:
            raise ValueError('Aggregate wins, losses or recovered queries do not reconcile')
        y = .683 - i * .059
        values = [month, f"{result['scorable_queries']:,}", f'{base} → {new}', f'{added}／{lost}', f'{added-lost:+d}']
        for col, (x, value) in enumerate(zip(columns, values)):
            fig.text(x, y, value, ha='left' if col == 0 else 'right', size=14,
                     weight='bold' if col in (0, 4) else 'normal', color=GREEN if col == 4 else INK)
        fig.add_artist(plt.Line2D([.065, .93], [y-.013, y-.013], transform=fig.transFigure, lw=.75, color='#CFDBD8'))
        series.append((month, pair, cohort))

    fig.text(.065, .474, '前十名命中率差及成對 95% 區間', size=16, weight='bold')
    fig.text(.065, .429, '以訪客為單位重抽 2,000 次。差值大於零，表示跨類榜命中較多。', size=11.5, color=MUTED)
    axis = fig.add_axes([.17, .237, .46, .155])
    axis.set(xlim=(-.65, 8.15), ylim=(-.5, 2.5))
    axis.axvline(0, color='#748486', lw=1)
    axis.set_xticks([0, 2, 4, 6, 8])
    axis.set_yticks([2, 1, 0], [month for month, _, _ in series])
    axis.tick_params(length=0, pad=7, labelsize=10.8, colors=MUTED)
    for spine in axis.spines.values():
        spine.set_visible(False)
    for y, (_, pair, _) in zip([2, 1, 0], series):
        point = pair['hit_rate_change_percentage_points']
        low, high = pair['visitor_bootstrap']['hit_rate_delta_95_percentage_points']
        axis.errorbar(point, y, xerr=[[point-low], [high-point]], color=GREEN, fmt='o', lw=2, capsize=4)
        axis.text(1.075, y, f'{point:+.2f}  [{low:+.2f}, {high:+.2f}]', transform=axis.get_yaxis_transform(),
                  va='center', clip_on=False, size=11.3)
    fig.text(.315, .181, '個百分點', size=10.5, color=MUTED)
    fig.add_artist(Rectangle((.06, .057), .877, .101, transform=fig.transFigure, facecolor='#EAF3F0', edgecolor='none'))
    rescue = '、'.join(f"{m} {c['rescued']}/{c['queries']:,}" for m, _, c in series)
    fig.text(.08, .115, '原先三張榜都漏掉的查詢，又救回幾次？', size=13, weight='bold')
    fig.text(.08, .075, rescue + ' 次。', size=12.3, color=GREEN)
    fig.text(.065, .019, '開發回測，正式採用待獨立名冊。資料來自 Roman Zykov／Retailrocket，CC BY-NC-SA 4.0。', size=9.3, color=MUTED)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    with plt.rc_context({'font.family': chinese_font(), 'text.color': INK, 'axes.unicode_minus': False}):
        figure = draw(json.loads(REPORT.read_bytes()))
        data = BytesIO()
        figure.savefig(data, format='png', dpi=160, metadata={'Title': '跨類購買補位三個月開發比較'})
        plt.close(figure)
    image = data.getvalue()
    if args.check:
        if OUTPUT.read_bytes() != image:
            raise ValueError('The published figure differs from this rendering')
    else:
        OUTPUT.write_bytes(image)


if __name__ == '__main__':
    main()
