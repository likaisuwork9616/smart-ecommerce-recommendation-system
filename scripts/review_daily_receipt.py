"""Read a pinned daily handoff receipt and print a monthly review in Traditional Chinese."""

import argparse
from pathlib import Path
import re
import sys

from scripts.check_daily_approval_handoff import HandoffError, PendingData
from scripts.verify_daily_delivery_calendar import check_receipt


MONTH_STATUS = {
    "missing_outcome_evidence": "缺少結果證據",
    "different_label_rules": "晚到判定規則不同",
    "different_runs": "通知採用不同組分數",
    "models_changed": "月內模型換版",
}
GAPS = (
    ("daily_slots", "每日名額"),
    ("readiness", "資料齊備"),
    ("selection", "未入選"),
    ("selected_timing", "入選時已來不及"),
    ("observed_dispatch_misses", "已確認錯過"),
    ("incomplete_observation", "觀察未結束"),
    ("sent_missing_handoff", "回條缺交運時間"),
)


def count(value):
    if type(value) is not int or value < 0:
        raise HandoffError("Invalid count in receipt summary")
    return value


def wait_limits(months):
    """Print only thresholds preserved and reconciled against the daily wait records."""
    rows = []
    for month, row in sorted(months.items()):
        target = row.get("dispatch_delay_target_on_known")
        if (row["status"] != "summarized" or "target_shortfall_breakdown" not in row
                or not target or target["status"] != "evaluated"):
            continue
        for key, label in (("daily_slot_ceiling", "名額上限"), ("selected_before_handoff", "原名單")):
            limits = target[key]
            values = [limits[name] for name in (
                "last_tested_meeting_with_confirmed_clocks",
                "first_tested_depending_on_clocks",
                "first_tested_below_even_if_favorable",
            )]
            cells = ["—" if value is None else str(count(value)) for value in values]
            rows.append("| " + " | ".join([month, label, *cells]) + " |")
    if not rows:
        return []
    return [
        "### 哪些等待時間還有機會涵蓋三成晚到單？", "",
        "只看已試算的分鐘數。0 代表不等，「—」代表沒有符合該條件的試算點。"
        "名額上限假設事先知道誰會晚到，原名單則固定已入選的訂單。", "",
        "| 月份 | 範圍 | 時間紀錄足夠且可達標的最晚一點 | 首次取決於缺件 | 首次最樂觀仍不足 |",
        "|---|---|---:|---:|---:|",
        *rows, "",
    ]


def wait_table(months):
    """Keep the archived minute grid and the actual receipt counts separate."""
    rows = []
    for month, row in sorted(months.items()):
        if row["status"] != "summarized" or "target_shortfall_breakdown" not in row:
            continue
        for point in row.get("dispatch_delay_scenarios", []):
            def interval(key):
                low = count(point[key])
                if "optimistic_" + key not in point:
                    return f"{low}／—"
                return f"{low}／{count(point['optimistic_' + key])}"

            minutes = count(point["minutes_after_ready"])
            slots = interval("daily_slot_ceiling")
            selected = interval("selected_before_handoff")
            lost = count(point["selected_lost_since_ready"])
            rows.append(f"| {month} | {minutes} | {slots} | {selected} | {lost} |")
    if not rows:
        return ["收據沒有可列出的逐月等待試算。"]
    return [
        *wait_limits(months),
        "### 等待多久還來得及？", "",
        "從名冊和分數都可用時起算。每格依序列出時間已確認與最樂觀的張數，缺少的估計用「—」表示。",
        "最後一欄只計原名單中時間齊全、因等待而錯過交運的已知晚到單。試算不改變成功回條。", "",
        "| 月份 | 等待分鐘 | 每日名額上限 | 原名單仍趕得上 | 等待損失 |",
        "|---|---:|---:|---:|---:|",
        *rows,
    ]


def review(summary, *, show_waits=False):
    """Render only verified aggregate counts and fixed labels, never raw order data."""
    if summary["report_scope"] != "receipt_summary" or summary["status"] != "saved_receipt_checked":
        raise HandoffError("Expected an offline receipt summary")
    lines = [
        "## 每日 10% 延遲提醒覆核",
        "",
        f"已核對收據內的 {count(summary['verified_days'])} 天、{count(summary['inventory_manifests'])} 份清單。"
        "未重查原始資料，模型適用性仍待確認。",
        "",
    ]
    limits = summary.get("aggregation_limits")
    if limits:
        reason = "部分日期使用不同模型。" if limits.get("changed_runs") else ""
        lines.extend([f"**跨日合併受限。** {reason}請查看原摘要的 `aggregation_limits`，只比較範圍一致的月份。", ""])
    notifications = summary["notification_summary"]
    if notifications is None:
        lines.append("舊收據未記錄通知月報。" if "archived_notification_totals" in summary
                     else "通知範圍無法合併，請查每日交接紀錄。")
        return "\n".join(lines)

    rows, notes = [], []
    for month, row in sorted(notifications["months"].items()):
        if not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", month):
            raise HandoffError("Invalid receipt month")
        if row["status"] != "summarized":
            reason = MONTH_STATUS.get(row["status"], "統計範圍不一致")
            notes.append(f"- {month} 因{reason}，不合併。")
            continue
        if "receipt_shortfall_bounds" not in row or "target_shortfall_breakdown" not in row:
            notes.append(f"- {month} 缺少完整的缺口紀錄，請查原收據。")
            continue

        days = f"{count(row['checked_days'])}/{count(row['calendar_days'])}"
        numbers = [count(row[key]) for key in (
            "daily_slots_total", "known_late", "unknown_outcomes", "selected_known_late", "receipts_before_handoff",
        )]
        cells = [month, days, *map(str, numbers)]
        bounds = row["receipt_shortfall_bounds"]
        if bounds["status"] == "no_known_late":
            cells.extend(["—", "—", "—"])
            notes.append(f"- {month} 沒有已知晚到單，暫不判斷三成目標。")
        else:
            required = count(row["hits_needed_for_30_percent_on_known"])
            deficit = count(row["receipt_shortfall"])
            low, high = count(bounds["minimum"]), count(bounds["maximum"])
            cells.extend([str(required), str(deficit), str(low) if low == high else f"{low} 至 {high}"])
            parts = [(label, count(row["target_shortfall_breakdown"][key])) for key, label in GAPS]
            if sum(n for _, n in parts) != deficit:
                raise HandoffError("The monthly gap does not reconcile")
            if deficit:
                reason = "、".join(f"{label} {n} 張" for label, n in parts if n)
                notes.append(f"- {month} 已知缺口共 {deficit} 張，其中{reason}。")
        rows.append("| " + " | ".join(cells) + " |")

    if rows:
        lines.extend([
            "| 月份 | 核對天數／曆日 | 名額 | 已知晚到 | 結果未知 | 入選晚到 | 交運前成功 | 三成所需 | 已知缺口 | 缺口範圍 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            *rows, "",
            "入選和交運前成功只計已知晚到單。缺口範圍固定現有成功回條，考慮未知結果及缺交運時間的影響。", "",
        ])
    lines.extend(notes)
    if show_waits:
        lines.extend(["", *wait_table(notifications["months"])])
    return "\n".join(lines).rstrip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-receipt", type=Path, required=True, metavar="FILE")
    parser.add_argument("--expect-receipt-sha256", required=True)
    parser.add_argument("--expect-evidence-sha256")
    parser.add_argument("--show-waits", action="store_true",
                        help="Include monthly wait scenarios already checked in the receipt")
    args = parser.parse_args()
    try:
        checked = check_receipt(args.check_receipt, args.expect_receipt_sha256,
                                args.expect_evidence_sha256, summary=True)
        content = review(checked, show_waits=args.show_waits)
    except PendingData:
        print("收據或必要資料不完整，請先補件。", file=sys.stderr)
        return 2
    except (OSError, KeyError, TypeError, ValueError):
        print("無法核對收據。請用原驗收指令檢查指紋與逐日紀錄。", file=sys.stderr)
        return 1
    print(content)
    return 0


if __name__ == "__main__":
    sys.exit(main())
