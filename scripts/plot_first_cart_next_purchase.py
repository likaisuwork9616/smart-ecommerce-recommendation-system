"""Draw the July/August cart-to-purchase result directly from the verified development report."""
import json
from math import ceil

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from scripts.plot_development_item_funnel import INK, MUTED, ROOT, chinese_font


REPORT = ROOT / "reports/mainline/recommendation_first_cart_next_purchase_20261201.json"
OUTPUT = ROOT / "docs/images/cart-to-purchase-july-august.png"
MONTHS = (("2015-07", "七月", "#176C65"), ("2015-08", "八月", "#565BA7"))
ARMS = (("popular_purchase", "熱門購買"), ("purchase_fill", "共同購買優先"), ("cart_fill", "共同加購優先"))


def draw(report):
    months = report["months"]
    fig = plt.figure(figsize=(11.4, 7.8), facecolor="white")
    fig.text(.055, .926, "首次加購後，下一筆交易還買了什麼？", size=25, weight="bold")
    fig.text(.055, .864, "從每位訪客當月第一次加購起算，只收當下加一件商品的人，追蹤 30 分鐘內的首筆交易。",
             size=13.5, color=MUTED)

    fig.text(.055, .785, "從首次加購到可評分交易", size=17, weight="bold")
    xs = (.07, .297, .507, .706, .90)
    headers = ("2015 年", "可追滿 30 分鐘", "沒有下一筆交易", "只買原商品", "有其他商品可評分")
    fig.add_artist(Rectangle((.762, .575), .186, .171, transform=fig.transFigure,
                             facecolor="#E8F3EF", edgecolor="none", zorder=-1))
    for i, (x, heading) in enumerate(zip(xs, headers)):
        fig.text(x, .715, heading, ha="left" if i == 0 else "right", size=12.1,
                 color="#176C65" if i == 4 else MUTED, weight="bold" if i == 4 else "normal")
    for y, (key, name, color) in zip((.656, .596), MONTHS):
        data = months[key]
        part = data["roster"]["outcomes"]
        scored = data["with_other_purchased_items"]
        if scored != part["seed_and_other"] + part["other_only"] or data["eligible_first_carts"] != (
                part["no_next_transaction"] + part["tied_first_transactions"] + part["transaction_extends_past_horizon"]
                + part["only_seed"] + scored):
            raise ValueError("Funnel stages do not reconcile")
        labels = (name, f'{data["eligible_first_carts"]:,} 人', f'{part["no_next_transaction"]:,} 人',
                  f'{part["only_seed"]:,} 人', f'{scored:,} 人')
        for i, (x, label) in enumerate(zip(xs, labels)):
            fig.text(x, y, label, ha="left" if i == 0 else "right", size=14.5,
                     weight="bold" if i in (0, 4) else "normal", color=color if i == 0 else INK)
    for y in (.696, .636, .578):
        fig.add_artist(Line2D((.055, .948), (y, y), transform=fig.transFigure, color="#CFDCD8", lw=.8))
    late = months["2015-07"]["roster"]["outcomes"]["transaction_extends_past_horizon"]
    fig.text(.055, .539, f"七月另有 {late:,} 人的交易跨過 30 分鐘，只買原商品及跨窗交易均未列入榜單評分。",
             size=11.5, color=MUTED)

    fig.text(.055, .463, "前十名猜中其他商品的人數", size=17, weight="bold")
    fig.text(.055, .412, "兩張共同榜各用自己的熱門商品補滿十席。兩個月的長條使用相同人數刻度。", size=12, color=MUTED)
    highest = max(months[k]["arms"][arm]["hits_at_10"] for k, _, _ in MONTHS for arm, _ in ARMS)
    limit = 5 * ceil((highest + 1) / 5)
    for i, (key, name, color) in enumerate(MONTHS):
        data = months[key]
        ax = fig.add_axes([.242 + .365 * i, .209, .293, .145])
        ax.set_title(f'{name}・{data["with_other_purchased_items"]:,} 人可評分', loc="left",
                     fontsize=13, fontweight="bold", color=color, pad=8)
        ax.set_xlim(0, limit)
        ax.set_ylim(-.5, 2.5)
        ax.set_yticks([2, 1, 0], [title for _, title in ARMS] if i == 0 else ["", "", ""])
        ax.tick_params(axis="y", colors=INK, labelsize=12, length=0, pad=14)
        ax.set_xticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
        for y, (arm, _) in zip((2, 1, 0), ARMS):
            n = data["arms"][arm]["hits_at_10"]
            ax.barh(y, limit, height=.47, color="#EEF2F2", edgecolor="none")
            if n:
                ax.barh(y, n, height=.47, color=color, edgecolor="none")
            ax.text(n + limit * .025, y, f"{n:,}", fontsize=12, va="center", weight="bold", color=INK)

    pair = months["2015-08"]["paired"]["purchase_fill_vs_cart_fill"]
    gains, losses = pair["baseline_only_lost"], pair["candidate_only_gained"]
    low, high = pair["visitor_bootstrap"]["hit_rate_delta_95_percentage_points"]
    if gains - losses != (months["2015-08"]["arms"]["cart_fill"]["hits_at_10"]
                          - months["2015-08"]["arms"]["purchase_fill"]["hits_at_10"]):
        raise ValueError("August exclusive hits differ from the two paired lists")
    fig.add_artist(Rectangle((.055, .081), .893, .102, transform=fig.transFigure, facecolor="#F1F2F9",
                             edgecolor="none", zorder=-1))
    fig.text(.073, .139, f"八月共同加購榜相較共同購買榜，新增 {gains} 人、失去 {losses} 人，淨增 {gains-losses} 人。",
             size=14, weight="bold")
    fig.text(.073, .096, f"兩個月各有數百人可評分。八月命中率差的成對 95% 區間為 {-high:+.2f} 至 {-low:+.2f} 個百分點。",
             size=11.5, color=MUTED)
    fig.text(.055, .026, "2015 年開發回測。缺少推薦曝光，無法估計帶動購買的效果。資料取自 Roman Zykov／Retailrocket，CC BY-NC-SA 4.0。",
             size=10, color=MUTED)
    return fig


def render():
    with plt.rc_context({"font.family": chinese_font(), "text.color": INK, "axes.unicode_minus": False}):
        fig = draw(json.loads(REPORT.read_bytes()))
        fig.savefig(OUTPUT, dpi=155, metadata={"Title": "首次加購後的下一筆交易：七、八月推薦回測"})
        plt.close(fig)


if __name__ == "__main__":
    render()
