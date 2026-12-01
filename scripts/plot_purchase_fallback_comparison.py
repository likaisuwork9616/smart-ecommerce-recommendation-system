"""Render the three monthly purchase policy comparisons from the published paired reports."""
import json

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt

from scripts.plot_development_item_funnel import INK, MUTED, ROOT, chinese_font


REPORTS = ROOT / 'reports/mainline'
OUTPUT = ROOT / 'docs/images/purchase-fallback-june-august.png'
POLICIES = (
    ('purchase_popular', '原購買榜', '#657378'),
    ('coadd_fill', '共同加購補位', '#176C65'),
    ('category_fill', '同類熱門補位', '#6557A1'),
)


def months():
    early = json.loads((REPORTS / 'recommendation_june_purchase_fallbacks_20261201.json').read_bytes())
    later = json.loads((REPORTS / 'recommendation_purchase_fallbacks_comparison_20261201.json').read_bytes())
    return [('六月', early['june']), ('七月', later['months']['2015-07']), ('八月', later['months']['2015-08'])]


def render():
    with plt.rc_context({'font.family': chinese_font(), 'text.color': INK, 'axes.unicode_minus': False}):
        fig = plt.figure(figsize=(11.2, 7.2), facecolor='white')
        fig.text(.055, .93, '同筆交易的其他商品，用哪種榜補位？', size=24, weight='bold')
        fig.text(.055, .872, '三榜先保留共同購買席。原榜以熱門購買補滿，另兩榜先補共同加購或同類熱門商品。', size=13, color=MUTED)
        fig.text(.055, .798, '前十名命中次數與命中率', size=17, weight='bold')
        fig.text(.055, .749, '同筆有買到其他商品才可評分。同一個月三榜使用同一批查詢。', size=12, color=MUTED)
        contrasts = []
        for index, (month, result) in enumerate(months()):
            band = result['by_original_direct_purchase_list']['all']
            n = band['scorable_queries']
            pair = band['paired']['category_fill_to_coadd_fill']
            gained = pair['candidate_only_gained']
            lost = pair['baseline_only_lost']
            counts = [result['arms'][key]['hit_queries'] for key, _, _ in POLICIES]
            if counts[1] - counts[2] != gained - lost or n != pair['scored_queries']:
                raise ValueError('Paired and single-list counts disagree')
            contrasts.append((month, gained, lost, pair))
            ax = fig.add_axes([.185 + .277 * index, .480, .240, .191])
            ax.set_title(f'{month}・{n:,} 次查詢', color=INK, size=13.5, weight='bold', loc='left', pad=11)
            ax.set(xlim=(0, 15.5), ylim=(-.5, 2.5))
            ax.set_yticks([2, 1, 0], [label for _, label, _ in POLICIES] if index == 0 else ['', '', ''])
            ax.tick_params(axis='y', length=0, pad=9, labelsize=12, colors=INK)
            ax.set_xticks([])
            for spine in ax.spines.values():
                spine.set_visible(False)
            for y, (_, _, color), count in zip((2, 1, 0), POLICIES, counts):
                pct = 100 * count / n
                ax.barh(y, pct, height=.47, color=color)
                ax.text(pct + .32, y, f'{count}（{pct:.1f}%）', va='center', size=10.2, color=INK)

        fig.text(.055, .397, '如果把同類熱門換成共同加購', size=17, weight='bold')
        fig.text(.055, .345, '左側是共同加購少猜中，右側是多猜中。橫線是命中率差的成對 95% 區間。', size=12, color=MUTED)
        ax = fig.add_axes([.195, .112, .427, .185])
        ax.set(xlim=(-5.3, 4.4), ylim=(-.6, 2.6))
        ax.axvline(0, color='#708688', linewidth=1)
        ax.set_yticks([2, 1, 0], [month for month, *_ in contrasts])
        ax.set_xticks([-4, -2, 0, 2, 4], ['-4', '-2', '0', '+2', '+4'])
        ax.tick_params(length=0, pad=7, colors=MUTED, labelsize=11)
        for spine in ax.spines.values():
            spine.set_visible(False)
        for y, (_, gained, lost, pair) in zip((2, 1, 0), contrasts):
            delta = pair['hit_rate_change_percentage_points']
            low, high = pair['visitor_bootstrap']['hit_rate_delta_95_percentage_points']
            color = '#6557A1' if delta < 0 else '#176C65'
            ax.errorbar(delta, y, xerr=[[delta-low], [high-delta]], fmt='o', color=color, lw=2.4, capsize=4)
            ax.text(1.07, y, f'淨增 {gained-lost:+d} 次　{delta:+.2f}  [{low:+.2f}, {high:+.2f}]',
                    transform=ax.get_yaxis_transform(), va='center', size=12.3, color=INK, clip_on=False)
        fig.text(.205, .047, '命中率差（個百分點）', size=10.7, color=MUTED)
        fig.text(.055, .012, '2015 年六月至八月開發回測；正式採用仍等獨立名冊。來源：Retailrocket，Roman Zykov，CC BY-NC-SA 4.0。', size=9.5, color=MUTED)
        fig.savefig(OUTPUT, dpi=160, metadata={'Title': '同筆交易購買推薦，三種補位與成對命中率差'})
        plt.close(fig)


if __name__ == '__main__':
    render()
