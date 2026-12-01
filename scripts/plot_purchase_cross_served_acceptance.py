"""Render the development gates for replacing the current purchase ranking on served product pages."""
import argparse
from io import BytesIO
import json

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt

from scripts.plot_development_item_funnel import INK, MUTED, ROOT, chinese_font
from scripts.purchase_cross_acceptance import load_policy
from scripts.verify_purchase_cross_acceptance_development import OUTPUT as REPORT


OUTPUT = ROOT / 'docs/images/purchase-cross-served-acceptance.png'
MONTHS = {'2015-06': '六月', '2015-07': '七月', '2015-08': '八月'}
GREEN, RULE = '#176c65', '#a65c27'


def draw(report, policy):
    fig = plt.figure(figsize=(10.8, 7.9), facecolor='white')
    fig.text(.055, .93, '現有購買商品頁，換跨類補位能多猜中幾次？', size=22, weight='bold')
    fig.text(.055, .875, '只計月初訓練目錄內的起點商品，目標為同一筆交易實際買下的其他商品。', size=12, color=MUTED)
    columns = (.06, .29, .51, .70, .92)
    for x, title in zip(columns, ('開發月', '可評查詢', '現行 → 跨類命中', '新增／失去／淨增', '首位命中')):
        fig.text(x, .792, title, ha='left' if x == columns[0] else 'right', size=11, color=MUTED)
    records = []
    for i, (key, month) in enumerate(MONTHS.items()):
        result = report['months'][key]
        group = result['inside_catalog']
        base, new, pair = group['baseline'], group['candidate'], group['paired']
        if (pair['net_hits'] != new['hit_queries'] - base['hit_queries']
                or pair['net_hits'] != pair['candidate_only_gained'] - pair['baseline_only_lost']):
            raise ValueError('Gains and losses do not match the served purchase arms')
        values = (month, f"{pair['scored_queries']:,}", f"{base['hit_queries']} → {new['hit_queries']}",
                  f"{pair['candidate_only_gained']}／{pair['baseline_only_lost']}／{pair['net_hits']:+}",
                  f"{base['rank_one_hits']} → {new['rank_one_hits']}")
        for x, val in zip(columns, values):
            fig.text(x, .735 - i * .060, val, ha='left' if x == columns[0] else 'right', size=13, color=INK)
        records.append((pair, result['inside_catalog_checks']['all_gates_pass']))

    panels = [
        (.065, '前十命中率差（個百分點）', 'hit_rate_change_percentage_points',
         'hit_rate_delta_95_percentage_points', float(policy['minimum_hit_rate_delta']) * 100, '+.2f'),
        (.55, '首次命中排名分數差（MRR@10）', 'mrr_at_10_delta',
         'mrr_at_10_delta_95_percentile', float(policy['minimum_mrr_delta']), '+.3f'),
    ]
    for left, title, key, ci_key, minimum, fmt in panels:
        fig.text(left, .515, title, size=15, weight='bold')
        ax = fig.add_axes([left + .043, .264, .335, .184])
        high = max(pair['visitor_bootstrap'][ci_key][1] for pair, _ in records)
        ax.set_xlim(-high * .04, high * 1.09)
        ax.set_ylim(-.6, 2.6)
        ax.set_yticks([2, 1, 0], MONTHS.values())
        ax.tick_params(length=0, colors=MUTED, pad=5, labelsize=9)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.grid(axis='x', color='#d9e1e2', linewidth=.65, zorder=0)
        ax.axvline(0, color=MUTED, linewidth=.9)
        ax.axvline(minimum, color=RULE, linestyle='--', linewidth=1.3)
        for y, (pair, _) in zip((2, 1, 0), records):
            low, upper = pair['visitor_bootstrap'][ci_key]
            point = pair[key]
            ax.errorbar(point, y, xerr=[[point - low], [upper - point]], fmt='o', color=GREEN, lw=2,
                        markersize=6, capsize=4, zorder=3)
            ax.annotate(format(point, fmt), (point, y), xytext=(0, 8), textcoords='offset points',
                        ha='center', fontsize=9, color=GREEN)
        fig.text(left, .198, '虛線為點估計門檻 ' + format(minimum, fmt), size=10.5, color=RULE)
    passed = sum(passed is True for _, passed in records)
    fig.text(.055, .121, f'{passed} 個開發月通過五項門檻，正式換榜仍待獨立名冊。', size=15, weight='bold', color=GREEN)
    fig.text(.055, .076, '橫線為按訪客成對重抽的 95% 區間。另檢查命中率差下限大於零、兩榜滿十席、首位命中持平或增加。', size=10, color=MUTED)
    fig.text(.055, .034, '資料來源 Roman Zykov／Retailrocket（CC BY-NC-SA 4.0）。歷史商品搭配命中無法估計實際新增成交。', size=9.5, color=MUTED)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    with plt.rc_context({'font.family': chinese_font(), 'text.color': INK, 'axes.unicode_minus': False}):
        fig = draw(json.loads(REPORT.read_bytes()), load_policy())
        buffer = BytesIO()
        fig.savefig(buffer, format='png', dpi=160, metadata={'Title': '現有購買商品頁的跨類換榜門檻'})
        plt.close(fig)
    if args.check:
        if OUTPUT.read_bytes() != buffer.getvalue():
            raise SystemExit('Published purchase acceptance figure differs')
    else:
        OUTPUT.write_bytes(buffer.getvalue())


if __name__ == '__main__':
    main()
