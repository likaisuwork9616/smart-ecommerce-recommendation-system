"""Draw monthly paired hit-rate changes and the number of gains and losses."""
import json

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt

from scripts.audit_retailrocket_cart_support import ROOT
from scripts.evaluate_june_single_product_category_fill import OUTPUT as JUNE
from scripts.evaluate_single_product_category_fill import OUTPUT as JULY_AUGUST
from scripts.plot_development_item_funnel import chinese_font


OUTPUT = ROOT / "docs/images/product-category-fill-june-august.png"
GROUPS = [
    ("cold_category_vs_cold_global", "cold", "冷商品", "同類優先 vs 全站熱門", "#176c65"),
    ("warm_category_vs_cold_category", "warm", "暖商品", "同類補位 vs 原共同瀏覽榜", "#7350a0"),
]


def render(months):
    with plt.rc_context({"font.family": chinese_font(), "font.size": 12, "axes.unicode_minus": False}):
        fig = plt.figure(figsize=(11, 7), facecolor="white")
        ink, muted = "#182D3B", "#425865"
        fig.text(.055, .925, "商品頁填入同類熱門，三個月都多猜中下一件", fontsize=23, weight="bold", color=ink)
        fig.text(.055, .865, "2015 年開發回測  ·  點是前十名命中率差，橫線是按訪客重抽的 95% 區間", color=muted)
        ax = fig.add_axes([.315, .255, .425, .50])
        ax.set_xlim(0, 4.8)
        ax.set_ylim(-.55, 6.05)
        ax.set_xticks(range(5))
        ax.set_xlabel("命中率差（個百分點）", labelpad=8, color=muted)
        ax.set_yticks([])
        ax.grid(axis="x", color="#dce3e4")
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(axis="x", colors=muted, length=0)
        ax.axvline(0, color="#52656d", linewidth=1)
        fig.text(.795, .785, "新增／失去（筆）", ha="center", color=muted, weight="bold")
        def figure_y(y):
            return .255 + (y + .55) * .50 / 6.6
        for idx, (key, scope, title, policy, color) in enumerate(GROUPS):
            start = 5.3 - 3.35 * idx
            center = figure_y(start - .85)
            fig.text(.055, center + .015, title, fontsize=16, weight="bold", color=color)
            fig.text(.055, center - .027, policy, fontsize=10.5, color=muted)
            for month_index, (name, month) in enumerate(months):
                y = start - .85 * month_index
                score = month["comparisons"][key][scope]
                delta = score["hit_rate_change_percentage_points"]
                lo, hi = score["visitor_bootstrap"]["hit_rate_delta_95_percentage_points"]
                ax.errorbar(delta, y, xerr=[[delta-lo], [hi-delta]], fmt="o", capsize=5,
                            color=color, linewidth=2, markersize=7)
                ax.text(hi + .10, y, f"+{delta:.2f}", va="center", fontsize=11, color=color)
                fig.text(.29, figure_y(y), name, va="center", ha="right", color=ink)
                fig.text(.795, figure_y(y), f"{score['candidate_only_gained']:,} ／ {score['baseline_only_lost']:,}",
                         va="center", ha="center", color=ink)
        fig.text(.055, .12, "冷商品缺少訓練期瀏覽。暖商品保留直接共同瀏覽的名次，只改原本需要熱門補位的席次。",
                 fontsize=11, color=muted)
        fig.text(.055, .06, "歷史瀏覽命中，正式採用待獨立名冊。資料取自 Roman Zykov／Retailrocket，CC BY-NC-SA 4.0。",
                 fontsize=10, color=muted)
        fig.savefig(OUTPUT, dpi=150)
        plt.close(fig)


if __name__ == "__main__":
    later = json.loads(JULY_AUGUST.read_bytes())["months"]
    render([("六月", json.loads(JUNE.read_bytes())["june"]), ("七月", later["2015-07"]),
            ("八月", later["2015-08"])])
