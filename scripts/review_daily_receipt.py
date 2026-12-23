"""Read a pinned daily handoff receipt and print a monthly review in Traditional Chinese."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from scripts.check_daily_approval_handoff import HandoffError, PendingData, publish_checked_bytes
from scripts.check_daily_frozen_scores import RUNS
from scripts.check_daily_handoff import business_date
from scripts.check_daily_notifications import DELIVERY_COUNTS, HANDOFF_STAGES, WAIT_STAGES
from scripts.daily_carrier_visibility import GROUPS as VISIBILITY_GROUPS, TOTALS as VISIBILITY_TOTALS
from scripts.daily_selection_overlap import overlap_report
from scripts.verify_daily_delivery_calendar import check_live_summary, check_receipt, verify_delivery_calendar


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


def month_label(value):
    if not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", value):
        raise HandoffError("Invalid receipt month")
    return value


def run_names(names):
    """Group only predefined version/seed keys. Never emit arbitrary receipt strings."""
    versions = {}
    for version, seed in RUNS:
        if f"{version}/{seed}" in names:
            versions.setdefault(version, []).append(str(seed))
    if not versions or sum(map(len, versions.values())) != len(names):
        raise HandoffError("Invalid selection run names")
    return "、".join(f"{version}（{'、'.join(seeds)}）" for version, seeds in versions.items())


def selection_table(selection):
    if selection["status"] == "not_recorded":
        return ["舊收據未記錄各組名單的交運前機會。"]
    if selection["status"] != "summarized":
        return ["名單範圍無法合併，請查每日交接紀錄。"]
    lines = [
        "### 哪些名單有機會涵蓋三成晚到單？", "",
        "每組都沿用每天 10% 的名額，只計已知晚到單。下限只計確認來得及的張數，上限再納入缺時間的張數。"
        "機會不等於通知成功。各項張數相同時合併列出，入選訂單仍可能不同。", "",
        "核對組別包含 " + run_names([f"{v}/{s}" for v, s in RUNS]) + "。", "",
    ]
    for month, row in sorted(selection["months"].items()):
        known = count(row["known_late"])
        required = f"{count(row['hits_needed_for_30_percent_on_known'])} 張" if known else "—"
        lines.extend([
            f"#### {month_label(month)}　核對 {count(row['checked_days'])}/{count(row['calendar_days'])} 天", "",
            f"已知晚到 {known} 張，結果未知 {count(row['unknown_outcomes'])} 張，三成所需 {required}。", "",
        ])
        if row["models_changed"]:
            lines.extend([f"{run_names(row['models_changed'])}月內換版，不合併計算。", ""])
        if not known:
            lines.extend(["沒有已知晚到單，暫不判斷三成目標。", ""])
            continue
        groups = row["before_handoff_target_on_known"]
        if not groups:
            continue
        lines.extend([
            "| 版本（種子） | 交運前機會 | 已交運 | 缺交運時間 | 缺齊備時間 | 三成缺口 |",
            "|---|---:|---:|---:|---:|---:|",
        ])
        for group in groups:
            low = count(group["before_handoff"])
            late = count(group["already_handed_off"])
            handoff = count(group["missing_handoff"])
            ready = count(group["missing_ready_after_freeze"])
            least = count(group["minimum_shortfall"])
            most = count(group["maximum_shortfall"])
            chances = span(low, low + handoff + ready)
            name = run_names(group["runs"])
            if len(groups) == 1:
                scope = "其餘" if row["models_changed"] else "全部"
                name = f"{scope} {len(group['runs'])} 組"
            lines.append(f"| {name} | {chances} | {late} | {handoff} | {ready} | {span(least, most)} |")
        lines.append("")
    return lines


def span(low, high):
    return str(low) if low == high else f"{low} 至 {high}"


def overlap_table(overlap):
    """Show the first sufficient opportunity set under two independent clock scenarios."""
    if overlap["months"] is None:
        return ["各日核准範圍、時段或晚到規則無法合併，請用 --selection-overlap 查每日結果。"]
    lines = [
        "### 換名單能多涵蓋多少晚到單？", "",
        "以每天 10% 名額事後試算。由左往右放寬挑選範圍，數字都是來得及的已知晚到單張數。"
        "每天換組與合併候選都使用事後資訊，不能當成預測成績。", "",
        "| 月份 | 時間假設 | 三成所需 | 固定一組 | 每天換組 | 合併候選 | 全部合格單 | 達標所需範圍 |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    notes = []
    for month, row in sorted(overlap["months"].items()):
        month_label(month)
        days = count(row["checked_days"])
        same = count(row["days_with_identical_lists"])
        notes.append(f"- {month} 核對 {days}/{count(row['calendar_days'])} 天，其中 {same} 天所有組別選到相同訂單。")
        if row["models_changed"]:
            notes.append(f"- {month} 的{run_names(row['models_changed'])}月內換版，不列入固定組別比較。")
        if not count(row["known_late"]):
            notes.append(f"- {month} 沒有已知晚到單，暫不判斷三成目標。")
            continue
        required = count(row["hits_needed_for_30_percent_on_known"])
        for key, label in (("confirmed", "時間已確認"), ("if_missing_clocks_favorable", "缺時間均有利")):
            totals = row[key]["opportunities"]
            options = (
                ("固定一組", totals["fixed_run"]), ("每天換組", totals["daily_best"]),
                ("合併候選", totals["pooled_candidates"]), ("全部合格單", totals["any_eligible"]),
            )
            scope = next((name for name, n in options if n is not None and count(n) >= required), "仍不足")
            cells = ["—" if n is None else str(count(n)) for _, n in options]
            lines.append("| " + " | ".join([month, label, str(required), *cells, scope]) + " |")
    return [*lines, "", *notes, "", "「—」表示沒有整月可比較的固定組別。缺時間均有利時，仍不計已確認來不及的訂單。"]


def dispatch_table(months):
    """Keep every selected known late order in exactly one receipt and handoff category."""
    rows = []
    for month, row in sorted(months.items()):
        if row["status"] != "summarized" or "target_shortfall_breakdown" not in row:
            continue
        run = row["run"]
        name = run_names([f"{run['version']}/{count(run['seed'])}"])
        delivery = row["selected_late_delivery"]
        buckets = [count(delivery[key]) for key in DELIVERY_COUNTS]
        selected = count(row["selected_known_late"])
        outside = count(row["unselected_known_late"])
        if (selected != sum(buckets) or selected + outside != count(row["known_late"])
                or buckets[0] != count(row["receipts_before_handoff"])
                or buckets[2] != count(row["receipts_missing_handoff_clock"])
                or sum(buckets[:3]) > count(row["successful_receipts"])
                or sum(buckets[3:]) > count(row["daily_slots_total"]) - count(row["successful_receipts"])):
            raise HandoffError("The monthly dispatch counts do not reconcile")
        cells = [month_label(month), name, outside, selected, *buckets]
        rows.append("| " + " | ".join(map(str, cells)) + " |")
    if not rows:
        return ["沒有可核對的逐月通知明細。"]
    return [
        "### 入選的晚到單後來收到哪些成功回條？", "",
        "只看原通知名單與已知晚到單。未入選和入選合計為已知晚到總數。入選欄右側六類互不重複。", "",
        "| 月份 | 版本（種子） | 未入選 | 入選 | 交運前成功 | 交運時或之後成功 | 成功但缺交運時間 | "
        "至交運未見成功 | 觀察提早結束 | 未見成功且缺交運時間 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|", *rows, "",
        "「觀察提早結束」表示截至觀察結束還沒有成功回條，且交運時間更晚。"
        "若缺交運時間也無法判斷是否趕上。只有交運前成功列入確認命中。",
    ]


STAGE_CAPACITY = ("at_day_end", *WAIT_STAGES, "at_ready", "missing_ready_clock")


def stage_table(months, stages):
    """Separate orders handed over during a wait from actual reductions in daily capacity."""
    orders, slots = [], []
    for month, row in sorted(months.items()):
        if row["status"] != "summarized" or "target_shortfall_breakdown" not in row:
            continue
        month_label(month)
        if month not in stages:
            raise HandoffError("Missing verified monthly handoff stages")
        groups = stages[month]
        total = [count(groups["all_known_late_orders"][key]) for key in HANDOFF_STAGES]
        chosen = [count(groups["selected_known_late_orders"][key]) for key in HANDOFF_STAGES]
        outside = [count(a - b) for a, b in zip(total, chosen, strict=True)]
        for label, values, key in (("全部", total, "known_late"), ("入選", chosen, "selected_known_late"),
                                   ("未入選", outside, "unselected_known_late")):
            if sum(values) != count(row[key]):
                raise HandoffError("The monthly handoff stages do not reconcile")
            orders.append("| " + " | ".join(map(str, [month, label, sum(values), *values])) + " |")
        changes = groups["daily_slot_ceiling_changes"]
        values = [count(changes[key]) for key in STAGE_CAPACITY]
        if values[0] != sum(values[1:]) or values[0] > count(row["daily_slots_total"]):
            raise HandoffError("The monthly stage capacity does not reconcile")
        slots.append("| " + " | ".join(map(str, [month, *values])) + " |")
    if not orders:
        return ["沒有可核對的逐月交運階段。"]
    return [
        "### 已知晚到單在哪個階段交運？", "",
        "同月入選加未入選等於全部。每張只計一次，剛好在交界交運時，列入剛結束的階段。", "",
        "| 月份 | 名單 | 合計 | 日結前或當下 | 等關帳 | 等核准證據 | 等名單凍結 | 等分數 | 齊備後 | "
        "凍結後缺齊備時間 | 缺交運時間 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|", *orders, "",
        "### 各段等待讓理想命中上限少了幾席？", "",
        "只計有交運時間的已知晚到單。每天先套用當日名額，再逐月加總。"
        "若還有其他晚到單可補滿名額，該段的上限就不會減少。", "",
        "| 月份 | 日結上限 | 等關帳減少 | 等核准證據減少 | 等名單凍結減少 | 等分數減少 | 齊備時仍可用 | 齊備時間未明 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|", *slots, "",
        "日結上限等於四段減少的席數加上最後兩欄。齊備時間未明的席次無法確認能否趕上，實際通知仍以成功回條為準。",
    ]


def stage_day_table(months, stages, daily):
    """Show each checked date once. Do not silently drop zero-slot days or pool seats across dates."""
    rows = []
    for month, row in sorted(months.items()):
        if row["status"] != "summarized" or "target_shortfall_breakdown" not in row:
            continue
        days = sorted(day for day in daily if day.startswith(month + "-"))
        if len(days) != count(row["checked_days"]):
            raise HandoffError("Missing verified daily stage counts")
        totals = [0] * (1 + len(STAGE_CAPACITY))
        for day in days:
            try:
                business_date(day)
            except argparse.ArgumentTypeError:
                raise HandoffError("Invalid stage date") from None
            values = [count(daily[day][key]) for key in ("daily_slots", *STAGE_CAPACITY)]
            if values[1] > values[0] or values[1] != sum(values[2:]) or (values[-1] and values[-2]):
                raise HandoffError("The daily stage capacity does not reconcile")
            totals = [a + b for a, b in zip(totals, values, strict=True)]
            rows.append("| " + " | ".join(map(str, [day, *values])) + " |")
        changes = stages[month]["daily_slot_ceiling_changes"]
        if totals != [row["daily_slots_total"], *(changes[key] for key in STAGE_CAPACITY)]:
            raise HandoffError("Daily stage counts differ from monthly capacity")
    if not rows:
        return ["沒有可核對的逐日交運名額。"]
    return [
        "### 哪些業務日的等待減少了可用席次？", "",
        "只列月報可核對的業務日，包含零名額日。各欄加總須與該月一致。未列出的日期不能當成零損失。", "",
        "| 業務日 | 每日名額 | 日結上限 | 等關帳減少 | 等核准證據減少 | 等名單凍結減少 | 等分數減少 | "
        "齊備時仍可用 | 齊備時間未明 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|", *rows,
    ]


def dispatch_day_table(months, daily):
    """Reconcile all six outcomes for each day before showing a comparable month."""
    rows = []
    for month, row in sorted(months.items()):
        if row["status"] != "summarized" or "target_shortfall_breakdown" not in row:
            continue
        days = sorted(day for day in daily if day.startswith(month + "-"))
        if len(days) != count(row["checked_days"]):
            raise HandoffError("Missing verified daily dispatch counts")
        totals = [0] * (4 + len(DELIVERY_COUNTS))
        for day in days:
            try:
                business_date(day)
            except argparse.ArgumentTypeError:
                raise HandoffError("Invalid dispatch date") from None
            item = daily[day]
            slots, successful, late, selected = (count(item[key]) for key in (
                "daily_slots", "successful_receipts", "known_late", "selected_known_late"))
            buckets = [count(item["selected_late_delivery"][key]) for key in DELIVERY_COUNTS]
            if (selected > late or selected != sum(buckets) or sum(buckets[:3]) > successful
                    or sum(buckets[3:]) > slots - successful):
                raise HandoffError("The daily dispatch counts do not reconcile")
            values = [slots, successful, late - selected, selected, *buckets]
            totals = [a + b for a, b in zip(totals, values, strict=True)]
            rows.append("| " + " | ".join(map(str, [day, *values])) + " |")
        expected = [row["daily_slots_total"], row["successful_receipts"], row["unselected_known_late"],
                    row["selected_known_late"], *(row["selected_late_delivery"][key] for key in DELIVERY_COUNTS)]
        if totals != expected:
            raise HandoffError("Daily dispatch counts differ from the monthly report")
    if not rows:
        return ["沒有可核對的逐日通知明細。"]
    return [
        "### 每個業務日有哪些通知結果？", "",
        "名額與全部成功涵蓋所有結果。其餘只計已知晚到單，入選右側六欄逐日加總等於入選。"
        "只列可核對月份，包含零名額日。未列日期不代表沒有通知。", "",
        "| 業務日 | 名額 | 全部成功 | 未入選 | 入選 | 交運前成功 | 交運時或之後成功 | 成功但缺交運時間 | "
        "至交運未見成功 | 觀察提早結束 | 未見成功且缺交運時間 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|", *rows,
    ]


def visibility_table(summary):
    """Show the full calendar, including dates with no evidence and dates missing a score clock."""
    daily = summary.get("daily_carrier_visibility")
    if not isinstance(daily, dict) or len(daily) != count(summary["verified_days"]):
        raise HandoffError("Missing daily carrier visibility coverage")
    totals, points, coverage = [], [], {}
    for date, data in sorted(daily.items()):
        try:
            business_date(date)
        except (TypeError, argparse.ArgumentTypeError):
            raise HandoffError("Invalid visibility date") from None
        month = coverage.setdefault(date[:7], [0, 0, 0])
        month[0] += 1
        if data is None:
            totals.append(f"| {date} | 未附來源 | — | — | — | — | — |")
            continue
        month[1] += 1
        values = [count(data[k]) for k in VISIBILITY_TOTALS]
        eligible, absent, recorded, known, missing = values
        if eligible != absent + recorded or known + missing != recorded:
            raise HandoffError("Inconsistent visibility counts")
        totals.append("| " + " | ".join(map(str, [date, "已核對", *values])) + " |")
        for key, label in (("at_roster_freeze", "名單凍結"), ("at_score_readiness", "分數就緒")):
            point = data[key]
            if key == "at_score_readiness" and point == {"status": "missing_ready_clock"}:
                points.append(f"| {date} | 就緒時間未明 | — | — | — | — |")
                continue
            if point["status"] != "checked":
                raise HandoffError("Invalid carrier visibility checkpoint")
            groups = [count(point[k]) for k in VISIBILITY_GROUPS]
            if sum(groups) != recorded or groups[1] + groups[2] > known or groups[3] > missing:
                raise HandoffError("Carrier checkpoint counts do not reconcile")
            month[2] += int(key == "at_score_readiness")
            points.append("| " + " | ".join(map(str, [date, label, *groups])) + " |")
    lines = [
        "### 凍結名單和分數就緒前，各能查到幾筆交運？", "",
        "以下涵蓋整份核准名冊。缺交運紀錄不代表尚未交運，缺可查時間也不能當成即時可查。", "",
        "| 月份 | 收據天數 | 附可查來源 | 可核對兩個時點 |",
        "|---|---:|---:|---:|",
        *(f"| {month} | {days} | {tracked} | {both} |" for month, (days, tracked, both) in coverage.items()),
        "", "| 業務日 | 可查來源 | 名冊 | 缺交運紀錄 | 有交運紀錄 | 可查時間已知 | 可查時間不明 |",
        "|---|---|---:|---:|---:|---:|---:|", *totals,
    ]
    if not points:
        return [*lines, "", "這份收據沒有交運首次可查證據。"]
    return [
        *lines, "", "每列四欄合計為當日有交運紀錄的張數。恰在檢查時點才可查的列入「當時仍查不到」。"
        "兩列涵蓋同一批訂單，請勿相加。", "",
        "| 業務日 | 檢查時點 | 此時或之後交運 | 之前已可查 | 當時仍查不到 | 已交運但可查時間不明 |",
        "|---|---|---:|---:|---:|---:|", *points,
    ]


def review(summary, *, show_waits=False, show_selections=False, show_dispatch=False, show_stages=False,
           show_stage_days=False, show_dispatch_days=False, show_visibility=False, overlap=None):
    """Render only verified aggregate counts and fixed labels, never raw order data."""
    if summary["report_scope"] != "receipt_summary" or summary["status"] != "saved_receipt_checked":
        raise HandoffError("Expected an offline receipt summary")
    if overlap is not None and (
        overlap["status"] != "revisions_verified" or overlap["evidence_sha256"] != summary["evidence_sha256"]
        or overlap["verified_days"] != summary["verified_days"]
    ):
        raise HandoffError("Selection overlap does not match the approved receipt")
    scope = "已重查原始交接檔案" if overlap is not None else "未重查原始資料"
    lines = [
        "## 每日 10% 延遲提醒覆核",
        "",
        f"已核對收據內的 {count(summary['verified_days'])} 天、{count(summary['inventory_manifests'])} 份清單。"
        f"{scope}，模型適用性仍待確認。",
        "",
    ]
    limits = summary.get("aggregation_limits")
    if limits:
        reason = "部分日期使用不同模型。" if limits.get("changed_runs") else ""
        lines.extend([f"**跨日合併受限。** {reason}請查看原摘要的 `aggregation_limits`，只比較範圍一致的月份。", ""])
    if show_visibility:
        lines.extend([*visibility_table(summary), ""])
    if overlap is not None:
        lines.extend([*overlap_table(overlap), "", "### 原通知回條", ""])
    elif show_visibility:
        lines.extend(["### 原通知回條", ""])
    notifications = summary["notification_summary"]
    if notifications is None:
        lines.append("舊收據未記錄通知月報。" if "archived_notification_totals" in summary
                     else "通知範圍無法合併，請查每日交接紀錄。")
        if show_selections:
            lines.extend(["", *selection_table(summary["selection_summary"])])
        return "\n".join(lines).rstrip()

    rows, notes = [], []
    for month, row in sorted(notifications["months"].items()):
        month_label(month)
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
            cells.extend([str(required), str(deficit), span(low, high)])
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
    if show_stages or show_stage_days:
        stages = summary.get("monthly_handoff_stages", {})
        lines.extend(["", *stage_table(notifications["months"], stages)])
        if show_stage_days:
            lines.extend(["", *stage_day_table(notifications["months"], stages, summary.get("daily_stage_capacity", {}))])
    if show_dispatch or show_dispatch_days:
        lines.extend(["", *dispatch_table(notifications["months"])])
        if show_dispatch_days:
            lines.extend(["", *dispatch_day_table(notifications["months"], summary.get("daily_dispatch", {}))])
    if show_selections:
        lines.extend(["", *selection_table(summary["selection_summary"])])
    if show_waits:
        lines.extend(["", *wait_table(notifications["months"])])
    return "\n".join(lines).rstrip()


def review_bytes(content):
    return (content + "\n").encode("utf-8")


def save_review(path, content):
    data = review_bytes(content)

    def check_copy(staged):
        if staged.read_bytes() != data:
            raise HandoffError("Saved review differs from the verified text")

    publish_checked_bytes(path, data, check_copy, staged_name="review.md")
    return {"status": "saved", "bytes": len(data), "sha256": sha256(data).hexdigest()}


def check_review(path, content, expected_sha256=None):
    """Check both the regenerated text and, when supplied, the separately recorded file digest."""
    data = review_bytes(content)
    with path.open("rb") as stream:
        actual = stream.read(len(data) + 1)
    if actual != data:
        raise HandoffError("Saved review differs from the verified receipt")
    digest = sha256(actual).hexdigest()
    if expected_sha256 is not None and expected_sha256 != digest:
        raise HandoffError("Saved review differs from the approved file digest")
    return {"status": "review_verified", "bytes": len(actual), "sha256": digest,
            "file_pin_checked": expected_sha256 is not None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-receipt", type=Path, required=True, metavar="FILE")
    parser.add_argument("--expect-receipt-sha256", required=True)
    parser.add_argument("--expect-evidence-sha256")
    parser.add_argument("--show-waits", action="store_true",
                        help="Include monthly wait scenarios already checked in the receipt")
    parser.add_argument("--show-selections", action="store_true",
                        help="Compare readiness and target gaps for all checked frozen runs")
    parser.add_argument("--show-dispatch", action="store_true",
                        help="Show the six monthly receipt and handoff outcomes for the original notification run")
    parser.add_argument("--show-dispatch-days", action="store_true",
                        help="Include monthly dispatch and reconcile all six outcomes by business date")
    parser.add_argument("--show-stages", action="store_true",
                        help="Separate handoffs by stage and show reductions in the daily slot ceiling")
    parser.add_argument("--show-stage-days", action="store_true",
                        help="Include the monthly stage tables and reconcile their slot changes by business date")
    parser.add_argument("--show-visibility", action="store_true",
                        help="Show carrier coverage and what was queryable before freeze and score readiness")
    parser.add_argument("--compare-lists", type=Path, metavar="CALENDAR",
                        help="Recheck live files against this receipt and compare the monthly candidate pools")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--save-review", type=Path, metavar="FILE",
                      help="Save the verified Markdown as UTF-8 with LF and print its digest without overwriting")
    mode.add_argument("--check-review", type=Path, metavar="FILE",
                      help="Compare a saved review with the text regenerated from the pinned receipt")
    parser.add_argument("--expect-review-sha256", help="Also check the approved Markdown file digest")
    args = parser.parse_args()
    if args.expect_review_sha256 is not None and args.check_review is None:
        parser.error("--expect-review-sha256 requires --check-review")
    try:
        checked = check_receipt(args.check_receipt, args.expect_receipt_sha256,
                                args.expect_evidence_sha256, summary=True, include_stages=args.show_stages,
                                include_stage_days=args.show_stage_days, include_dispatch_days=args.show_dispatch_days,
                                include_visibility=args.show_visibility or args.compare_lists is not None)
        overlap = None
        if args.compare_lists is not None:
            report = verify_delivery_calendar(args.compare_lists, expected_evidence_sha256=checked["evidence_sha256"],
                                              include_overlap=True, delay_minutes=checked.get("delay_minutes", ()))
            check_live_summary(checked, report)
            overlap = overlap_report(report)
        content = review(checked, show_waits=args.show_waits, show_selections=args.show_selections,
                         show_dispatch=args.show_dispatch, show_stages=args.show_stages,
                         show_stage_days=args.show_stage_days, show_dispatch_days=args.show_dispatch_days,
                         show_visibility=args.show_visibility, overlap=overlap)
    except PendingData:
        print("收據或必要資料不完整，請先補件。", file=sys.stderr)
        return 2
    except (OSError, KeyError, TypeError, ValueError):
        print("無法核對收據。請用原驗收指令檢查指紋與逐日紀錄。", file=sys.stderr)
        return 1
    if args.check_review is not None:
        try:
            result = check_review(args.check_review, content, args.expect_review_sha256)
        except (HandoffError, OSError):
            print("無法核對覆核表。請確認檔案、原指令選項及報表指紋。", file=sys.stderr)
            return 1
        print(json.dumps({**result, "payloads_rechecked": overlap is not None}))
    elif args.save_review is not None:
        try:
            saved = save_review(args.save_review, content)
        except FileExistsError:
            print("覆核表已存在，請改用新的檔名。", file=sys.stderr)
            return 1
        except (HandoffError, OSError):
            print("無法保存覆核表，請檢查目錄權限與硬連結支援。", file=sys.stderr)
            return 1
        print(json.dumps(saved))
    else:
        print(content)
    return 0


if __name__ == "__main__":
    sys.exit(main())
