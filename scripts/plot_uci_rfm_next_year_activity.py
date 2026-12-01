"""Render a phone-readable frequency/next-year activity chart from the verified UCI aggregate."""
import argparse
from io import BytesIO
import json
from math import isclose

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from scripts.audit_uci_rfm_next_year_activity import OUTPUT as REPORT, ROOT
from scripts.plot_development_item_funnel import chinese_font


OUTPUT = ROOT / "docs/images/uci-rfm-frequency-next-year-activity.png"
INK = "#18323a"
MUTED = "#465c63"
ACTIVE = "#166c62"
ZERO = "#c9d6de"
QUARANTINE = "#b56628"


def frequency_ranges(cuts):
    lower = 1
    ranges = []
    for upper in cuts:
        ranges.append(f"{upper} 次" if lower == upper else f"{lower}–{upper} 次")
        lower = upper + 1
    return [*ranges, f"{lower} 次以上"]


def render(report):
    frequency = report["axes"]["F"]
    rows = frequency["levels"]
    totals = report["t1_complete_active_by_t2_outcome"]
    if [r["score"] for r in rows] != list(range(1, 6)) or len(frequency["fixed_raw_cutpoints"]) != 4:
        raise ValueError("Expected the five frozen first-year invoice frequency bins")
    fields = ("complete_active", "clean_zero_activity", "quality_quarantine")
    for row in rows:
        if (not row["customers"] or sum(row[k] for k in fields) != row["customers"]
                or not isclose(row["complete_active"] / row["customers"], row["complete_active_rate"])):
            raise ValueError("Frequency-bin proportions do not reconcile")
    if (any(sum(row[k] for row in rows) != totals[k] for k in ("customers", *fields))
            or totals["quality_quarantine_with_partial_activity"] != totals["quality_quarantine"]):
        raise ValueError("Frequency groups or the description of partial activity differ from the source")

    with plt.rc_context({"font.family": chinese_font(), "font.size": 13, "text.color": INK}):
        fig = plt.figure(figsize=(5.05, 8.4), facecolor="white")
        left, right = .06, .94

        def words(x, y, value, size, **kwargs):
            return fig.text(x, y, value, fontsize=size, va="center", **kwargs)

        def rectangle(x, y, width, height, color):
            fig.add_artist(Rectangle((x, y), width, height, transform=fig.transFigure,
                                     facecolor=color, edgecolor="none"))

        words(left, .951, "第一年買得越頻繁，", 23, weight="bold")
        words(left, .902, "次年仍完整活躍的比例越高", 23, weight="bold")
        words(left, .849, f"追蹤第一年完整活躍的 {totals['customers']:,} 位顧客", 14, color=MUTED)
        for x, color, label in ((left, ACTIVE, "完整活躍"), (.335, ZERO, "乾淨零活動"), (.67, QUARANTINE, "品質隔離")):
            rectangle(x, .792, .033, .015, color)
            words(x + .045, .800, label, 13)
        words(left, .747, "首年合格發票數／該組人數", 11.6, color=MUTED)
        words(right, .747, "次年完整活躍", 11.6, ha="right", color=MUTED)

        for i, (label, row) in enumerate(zip(frequency_ranges(frequency["fixed_raw_cutpoints"]), rows, strict=True)):
            y = .705 - .103 * i
            n = row["customers"]
            words(left, y, f"F{row['score']}　{label}（{n:,} 人）", 14, weight="bold")
            words(right, y, f"{row['complete_active']:,} 人 · {100 * row['complete_active_rate']:.2f}%",
                  14, weight="bold", color=ACTIVE, ha="right")
            x = left
            for column, color in zip(fields, (ACTIVE, ZERO, QUARANTINE), strict=True):
                width = (right - left) * row[column] / n
                if width:
                    rectangle(x, y - .039, width, .022, color)
                x += width
            words(left, y - .058, f"乾淨零活動 {row['clean_zero_activity']:,} 人　·　品質隔離 {row['quality_quarantine']} 人",
                  12.4, color=MUTED)

        fig.add_artist(Line2D([left, right], [.206, .206], transform=fig.transFigure, color=ZERO, linewidth=1))
        words(left, .173, f"次年有 {totals['complete_active']:,} 人完整活躍，{totals['clean_zero_activity']:,} 人乾淨零活動。", 13.5)
        words(left, .137, f"另有 {totals['quality_quarantine']} 人列入品質隔離，均仍有部分購買紀錄。", 13.5)
        words(left, .092, "乾淨零活動指窗內未見合格購買。", 11.8, color=MUTED)
        words(left, .062, "資料沒有永久流失或行銷曝光標籤。", 11.8, color=MUTED)
        words(left, .026, "UCI Online Retail II（CC BY 4.0）· 2009/12 至 2011/11", 9.5, color=MUTED)
        buffer = BytesIO()
        fig.savefig(buffer, format="png", dpi=205, metadata={"Title": "UCI 第一年的購買頻率與次年活動狀態"})
        plt.close(fig)
        return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify the PNG bytes in the same font/rendering environment")
    args = parser.parse_args()
    data = render(json.loads(REPORT.read_bytes()))
    if args.check:
        if OUTPUT.read_bytes() != data:
            raise SystemExit("Frequency chart differs from the saved PNG")
    else:
        OUTPUT.write_bytes(data)
    print(OUTPUT.name, len(data), "bytes")


if __name__ == "__main__":
    main()
