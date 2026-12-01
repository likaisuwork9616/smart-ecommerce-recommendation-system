"""Plot July/August first-cart prediction from the publicly reproducible monthly aggregates."""
import argparse
from io import BytesIO
import json

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt

from scripts.export_first_cart_cross_panel import load
from scripts.export_first_cart_purchase_summary import REPORT as ORIGINAL, export as original_panel
from scripts.plot_development_item_funnel import INK, MUTED, ROOT, chinese_font


OUTPUT = ROOT / 'docs/images/cart-cross-next-order-july-august.png'
MONTHS = (('2015-07', '七月', '#176c65'), ('2015-08', '八月', '#62539a'))
ARMS = (('popular_purchase','熱門購買'), ('purchase_fill','現行購買'), ('cart_fill','共同加購'), ('cross','跨類購買'))


def draw(data, old):
    fig = plt.figure(figsize=(11.6, 8.2), facecolor='white')
    fig.text(.055, .928, '剛加購一件商品，能猜中下一筆交易還會買什麼？', size=22, weight='bold')
    fig.text(.055, .872, '每人取當月首次加購，預測其後 30 分鐘內第一筆完整交易買的其他商品。', color=MUTED, size=13)
    fig.text(.055, .818, '各榜前十命中人數', size=12, weight='bold')
    x = (.057, .29, .45, .615, .775, .945)
    for ix, label in enumerate(('開發月', '可評訪客', *(label for _, label in ARMS))):
        fig.text(x[ix], .783, label, ha='left' if ix == 0 else 'right', color=MUTED, size=12)
    records = []
    for n, (month, label, color) in enumerate(MONTHS):
        new = data[month]
        scores = old[month]['arms']
        vals = [label, f"{new['scored']} 人", *(str(new['hits'] if k == 'cross' else scores[k]['hits']) for k, _ in ARMS)]
        for ix, val in enumerate(vals):
            fig.text(x[ix], .72 - n * .065, val, ha='left' if ix == 0 else 'right', size=16,
                     weight='bold' if ix in (0, 5) else 'normal', color=color if ix in (0, 5) else INK)
        for comparison, basis in (('purchase_fill', '現行購買'), ('cart_fill', '共同加購')):
            pair = new['vs_reference'][comparison]
            net = pair['gained'] - pair['lost']
            records.append((label + '・對' + basis, net / new['scored'] * 100, pair, color))
    fig.text(.055, .559, '跨類榜相較兩張參照榜', size=16, weight='bold')
    fig.text(.055, .514, '圓點為逐人差值，橫線是按訪客成對重抽 2,000 次的 95% 區間。', size=11, color=MUTED)
    for left, title, key in ((.18, '前十命中率差（個百分點）', 'hit_rate_ci_pp'), (.65, 'MRR@10 差', 'mrr_ci')):
        ax = fig.add_axes([left, .24, .29, .195])
        ax.set_title(title, loc='left', fontsize=12, weight='bold', pad=14)
        scale = max(p[key][1] for _, _, p, _ in records)
        ax.set_xlim(-scale * .04, scale * 1.08)
        ys = [3.5, 2.5, 1.2, .2]
        ax.set_ylim(-.35, 4)
        ax.set_yticks(ys, [r[0] for r in records] if key == 'hit_rate_ci_pp' else [''] * 4)
        ax.tick_params(length=0, colors=MUTED, labelsize=9.5, pad=5)
        ax.grid(axis='x', color='#dce4e2', linewidth=.7)
        ax.axvline(0, color=MUTED, linewidth=.9)
        for spine in ax.spines.values():
            spine.set_visible(False)
        for y, (_, delta, pair, color) in zip(ys, records, strict=True):
            point = delta if key == 'hit_rate_ci_pp' else pair['mrr_delta']
            lo, hi = pair[key]
            ax.errorbar(point, y, xerr=[[point-lo], [hi-point]], color=color, fmt='o', lw=2.2, capsize=4)
            ax.annotate(format(point, '+.2f' if key == 'hit_rate_ci_pp' else '+.4f'), (point, y),
                        xytext=(0, 6), textcoords='offset points', ha='center', color=color, size=9)
    july, august = [data[m]['vs_reference']['purchase_fill'] for m, _, _ in MONTHS]
    fig.text(.055, .147, f"相較現行購買榜，七月新增 {july['gained']}、失去 {july['lost']} 人，"
             f"八月新增 {august['gained']}、失去 {august['lost']} 人。", size=14, weight='bold', color=INK)
    fig.text(.055, .094, f"逐一從答案移除一件實際購買商品後，兩個月最少仍淨增 {july['worst_net_without_one']}、"
             f"{august['worst_net_without_one']} 人。各月都沿用原分母與榜單。", size=11, color=MUTED)
    fig.text(.055, .039, '2015 年歷史開發回測。未記錄推薦曝光與分派，實際新增訂單待驗。Roman Zykov／Retailrocket，CC BY-NC-SA 4.0。', size=9.2, color=MUTED)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    previous = original_panel(json.loads(ORIGINAL.read_bytes()))['months']
    with plt.rc_context({'font.family': chinese_font(), 'text.color': INK, 'axes.unicode_minus': False}):
        fig = draw(load()['months'], previous)
        buffer = BytesIO()
        fig.savefig(buffer, format='png', dpi=155, metadata={'Title': '加購後下一筆交易的跨類購買推薦'})
        plt.close(fig)
    if args.check:
        if OUTPUT.read_bytes() != buffer.getvalue():
            raise SystemExit('Published cart-time cross-purchase figure differs')
    else:
        OUTPUT.write_bytes(buffer.getvalue())


if __name__ == '__main__':
    main()
