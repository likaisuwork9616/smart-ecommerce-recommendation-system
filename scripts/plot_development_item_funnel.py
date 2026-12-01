"""Render the two development months from the published same-item funnel counts."""
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MultipleLocator


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/mainline/retailrocket_development_item_funnel_20261201.json"
OUTPUT = ROOT / "docs/images/retailrocket-item-funnel-july-august.png"
MONTHS = (("july", "七月", "#176C65"), ("august", "八月", "#565BA7"))
INK = "#182D3B"
MUTED = "#425865"


def chinese_font():
    available = {font.name for font in font_manager.fontManager.ttflist}
    for family in ("Microsoft JhengHei", "Noto Sans CJK TC", "Source Han Sans TW", "PingFang TC", "Noto Sans TC"):
        if family in available:
            return family
    raise RuntimeError("Install a Traditional Chinese font such as Noto Sans CJK TC to render the figure.")


def render(report):
    with plt.rc_context({"font.family": chinese_font(), "font.size": 12, "text.color": INK,
                         "axes.unicode_minus": False, "savefig.facecolor": "white"}):
        figure = plt.figure(figsize=(10.4, 6.3), facecolor="white")
        figure.text(0.055, 0.92, "瀏覽同一件商品後，24 小時內的加購與購買",
                    fontsize=23, fontweight="bold")
        figure.text(0.055, 0.85, "2015 年開發資料 · 同一位訪客與同一件商品，每月從首次瀏覽起計一次。",
                    fontsize=13, color=MUTED)
        chart = figure.add_axes([0.245, 0.31, 0.65, 0.345])
        chart.set_ylim(-0.72, 1.72)
        chart.set_yticks([])
        chart.tick_params(axis="x", colors=MUTED, length=0, labelsize=11, pad=6)
        chart.xaxis.set_major_locator(MultipleLocator(0.5))
        chart.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}%"))
        chart.set_axisbelow(True)
        chart.grid(axis="x", color="#DCE5E6", linewidth=0.8)
        for spine in chart.spines.values():
            spine.set_visible(False)
        chart.text(-0.265, 1.0, "瀏覽後加購", ha="left", va="center", transform=chart.get_yaxis_transform(),
                   fontsize=14, fontweight="bold")
        chart.text(-0.265, 0.0, "加購後購買", ha="left", va="center", transform=chart.get_yaxis_transform(),
                   fontsize=14, fontweight="bold")
        chart.set_xlabel("占該月完整觀察的瀏覽組數", fontsize=11, color=MUTED, labelpad=9)

        cart_to_purchase = []
        maximum_share = 0.0
        for index, (month, label, color) in enumerate(MONTHS):
            data = report["months"][month]
            counts = data["horizons"]["24_hours"]["visitor_item_pairs"]
            viewed = counts["view"]
            cart, purchase = counts["cart_after_view"], counts["purchase_after_cart"]
            if viewed != data["eligible_visitor_item_pairs"] or not 0 <= purchase <= cart <= viewed:
                raise ValueError(f"Unexpected published funnel counts for {month}")
            legend_x = 0.06 + 0.455 * index
            figure.add_artist(Line2D([legend_x, legend_x], [0.75, 0.75], marker="s", markersize=11,
                                     color=color, transform=figure.transFigure))
            figure.text(legend_x + 0.019, 0.75, f"{label}分母　{viewed:,} 組瀏覽",
                        color=color, fontsize=14, fontweight="bold", va="center")
            for y, count in ((1, cart), (0, purchase)):
                share = 100 * count / viewed if viewed else 0
                maximum_share = max(maximum_share, share)
                y += 0.17 if index == 0 else -0.17
                chart.barh(y, share, height=0.25, color=color)
                value = f"{share:.2f}%　{count:,} 組" if viewed else "無可觀察組合"
                chart.text(share + 0.04, y, value, color=color, fontsize=12, fontweight="bold",
                           ha="left", va="center", clip_on=False, bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.8})
            cart_to_purchase.append(f"{label} {100 * purchase / cart:.2f}%" if cart else f"{label}無加購")

        chart.set_xlim(0, max(0.5, math.ceil(maximum_share * 2) / 2))
        figure.text(0.055, 0.135, "若只看已加購的組合，" + "、".join(cart_to_purchase) + " 在期限內接著購買。",
                    fontsize=13, fontweight="bold")
        figure.text(0.055, 0.078, "只納入月底前可觀察完整 24 小時的首次瀏覽。每一步都須嚴格晚於上一步。",
                    fontsize=11, color=MUTED)
        figure.text(0.055, 0.032, "資料取自 Roman Zykov／Retailrocket 歷史事件，圖表授權 CC BY-NC-SA 4.0。",
                    fontsize=10, color=MUTED)
        figure.savefig(OUTPUT, dpi=160, metadata={"Title": "七、八月同商品 24 小時行為漏斗"})
        plt.close(figure)


if __name__ == "__main__":
    render(json.loads(REPORT.read_bytes()))
