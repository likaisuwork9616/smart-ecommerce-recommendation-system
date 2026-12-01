"""Compare cart and purchase HR and reciprocal-rank changes using the four monthly reports."""
import json

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt

from scripts.evaluate_basket_category_fill import OUTPUTS as AUGUST
from scripts.evaluate_july_basket_category_fill import OUTPUTS as JULY
from scripts.plot_development_item_funnel import INK, MUTED, ROOT, chinese_font


OUTPUT = ROOT / "docs/images/basket-category-fill-july-august.png"


def render():
    with plt.rc_context({"font.family": chinese_font(), "font.size": 12, "axes.unicode_minus": False}):
        fig = plt.figure(figsize=(11, 6.1), facecolor="white")
        fig.text(.055, .92, "加購與購買補同類，兩種成效分開看", weight="bold", fontsize=23, color=INK)
        fig.text(.055, .844, "保留直接配對，只改補位來源。點為同類優先減全站熱門，橫線為按訪客重抽的 95% 區間。", color=MUTED)
        panels = [
            (fig.add_axes([.30, .27, .255, .46]), "命中率差（個百分點）", (-2, 7), [-2,0,2,4,6],
             "hit_rate_change_percentage_points", "hit_rate_delta_95_percentage_points"),
            (fig.add_axes([.67, .27, .265, .46]), "MRR@10 差", (-.036, .030), [-.03,-.02,-.01,0,.01,.02,.03],
             "mrr_at_10_delta", "mrr_at_10_delta_95_percentile"),
        ]
        for ax, title, limits, ticks, _, _ in panels:
            ax.set_title(title, color=INK, fontsize=14, weight="bold")
            ax.set_xlim(*limits)
            ax.set_ylim(-.5, 3.5)
            ax.set_xticks(ticks)
            ax.set_yticks([])
            ax.tick_params(axis="x", colors=MUTED, labelsize=9, length=0)
            ax.grid(axis="x", color="#e0e7e4")
            ax.axvline(0, color="#485a63", linewidth=1.2)
            for spine in ax.spines.values():
                spine.set_visible(False)
        for item, (scenario, name, color) in enumerate((("cart", "加購", "#176c65"), ("purchase", "購買", "#7350a0"))):
            for month_index, (month, files) in enumerate((("七月", JULY), ("八月", AUGUST))):
                report = json.loads(files[scenario].read_bytes())
                score = report["paired_by_original_direct_list"]["all"]
                y = 3 - item * 2 - month_index
                fy = .27 + .46 * (y + .5) / 4
                fig.text(.055, fy, f"{month}  {name}", va="center", weight="bold", color=color)
                hits = [report["arms"][key]["hit_queries"] for key in ("popular_fill", "category_fill")]
                fig.text(.183, fy, f"{hits[0]} → {hits[1]}", va="center", color=INK)
                for ax, _, _, _, metric, ci in panels:
                    point = score[metric]
                    lo, hi = score["visitor_bootstrap"][ci]
                    ax.errorbar(point, y, xerr=[[point-lo], [hi-point]], fmt="o", capsize=5,
                                color=color, linewidth=2.2, markersize=7)
        fig.text(.181, .755, "命中查詢", fontsize=11, color=MUTED)
        fig.text(.055, .142, "八月購買榜雖多猜中 24 筆，但 MRR 下降，兩個區間都跨過零。", fontsize=13, weight="bold", color=INK)
        fig.text(.055, .063, "2015 年開發回測。資料取自 Roman Zykov／Retailrocket，CC BY-NC-SA 4.0。", fontsize=10, color=MUTED)
        fig.savefig(OUTPUT, dpi=150)
        plt.close(fig)


if __name__ == "__main__":
    render()
