"""Traditional Chinese view of checked aggregate recommendation handoff results."""

SCENARIOS = {"browse": "瀏覽", "cart": "加購", "purchase": "購買"}
ROLES = {"synthetic": "合成", "retained": "獨立驗收"}
STATUS = {
    "rosters_checked": "名冊預檢通過", "scores_completed": "計分完成",
    "saved_preflight_checked": "已核對保存的預檢收據", "pending_data": "待補件", "mismatch": "核對不符",
    "roster_checked": "已核對", "not_preflighted": "預檢未通過", "not_requested": "未要求",
    "scored": "已計分",
}
GATES = {"full_ten": "前十名完整度", "hit_at_1": "首位命中率", "hit_at_10_delta": "前十名命中率差",
         "mrr_at_10_delta": "平均倒數排名差", "hit_at_10_ci": "命中率差的區間下限"}


def review_plan(summary):
    """Only render fixed labels and aggregate fields. Never copy input paths or error details."""
    lines = ["## 推薦名冊交接", "", f"本次結果為{STATUS[summary['status']]}。"]
    if "scenarios" not in summary:
        return "\n".join([*lines, "無法核對整批資料。請在本機查看原始查核結果及核准指紋。"])
    archived = summary["report_scope"] == "receipt_only"
    if archived:
        lines.append("僅核對保存的收據，未重查目前的規則、計畫或原始名冊。")
    lines.extend([
        f"已核對 {summary['checked_scenarios']} 個場景，已計分 {summary['scored_scenarios']} 個場景。"
        "9 月保留測試維持封存。", "",
        "| 場景 | 名冊 | 預檢 | 查詢 | 可評分 | 未評分 | 可評分訪客 | 計分 | 採用門檻 |",
        "|---|---|---|---:|---:|---:|---:|---|---|",
    ])
    comparisons = []
    for name, label in SCENARIOS.items():
        if name not in summary["scenarios"]:
            continue
        row = summary["scenarios"][name]
        checked = "saved_preflight_checked" if archived else row["preflight_status"]
        scored = "not_requested" if archived else row["scoring_status"]
        decision = "—"
        if row.get("role") == "synthetic":
            decision = "演練不判定"
        elif row.get("scorable_queries") == 0:
            decision = "無可評分查詢"
        elif scored == "scored":
            decision = {True: "通過", False: "未通過", None: "未判定"}[row["adoption_gates_met"]]
        cells = [label, ROLES.get(row.get("role"), "—"), "僅收據" if archived else STATUS[checked]]
        cells.extend(f"{row[k]:,}" if k in row else "—" for k in (
            "coverage_queries", "scorable_queries", "unscorable_queries", "scorable_visitors"))
        cells.extend([STATUS[scored], decision])
        lines.append("| " + " | ".join(cells) + " |")
        if scored == "scored" and row["scorable_queries"]:
            failed = "、".join(GATES.get(key, "其他") for key in row["failed_gates"]) if row["failed_gates"] is not None else "未判定"
            comparisons.append(f"| {label} | {ROLES[row['role']]} | {row['gained_hits']:,} | {row['lost_hits']:,} | "
                               f"{row['net_hits']:+,} | {failed or '無'} |")
    lines.extend(["", "未評分查詢只計入覆蓋。破折號代表沒有可列出的結果。計分完成不代表已核准採用。"])
    if comparisons:
        lines.extend(["", "### 前十名命中變化", "",
                      "| 場景 | 名冊 | 僅候選命中 | 僅基準命中 | 淨增減 | 未達指標 |",
                      "|---|---|---:|---:|---:|---|", *comparisons, "",
                      "只列有可評分查詢且完成計分的場景。合成名冊只供流程演練。"])
    if "preflight_comparison" in summary:
        lines.extend(["", *version_notes(summary["preflight_comparison"])])
    saved = summary.get("preflight_save")
    if saved:
        lines.extend(["", f"已保存預檢收據，SHA-256 為 `{saved['sha256']}`。" if saved["status"] == "saved"
                      else "本次未保存新的預檢收據。"])
    if summary["status"] in ("mismatch", "pending_data"):
        lines.extend(["", "部分場景未完成。請在本機查看原始查核結果，逐項確認缺件或不符原因。"])
    return "\n".join(lines)


def version_notes(comparison):
    states = {True: "相同", False: "不同", None: "無舊版紀錄"}
    lines = ["### 與保存的預檢比較", "",
             f"計畫指紋{states[comparison['plan_sha256_matches']]}，規則指紋{states[comparison['policy_sha256_matches']]}。"]
    for key, action in (("added_scenarios", "新增場景"), ("removed_scenarios", "移除場景"),
                        ("changed_manifests", "清單有變動"), ("uncompared_scenarios", "無法比對")):
        names = [label for name, label in SCENARIOS.items() if name in comparison[key]]
        if names:
            lines.append(f"- {action}有{'、'.join(names)}。")
    if "roster_count_changes" not in comparison:
        lines.append("未指定舊收據的核准指紋，未比較筆數。")
        return lines
    reason = {"previous_policy_unknown": "舊規則未知", "policy_changed": "規則不同",
              "daily_counts_not_recorded": "舊收據缺少日報", "different_scope": "名冊用途或時窗不同"}
    for name, row in comparison["roster_count_changes"].items():
        label = SCENARIOS[name]
        if row["status"] != "compared":
            lines.append(f"- {label}因{reason[row['status']]}，未比較筆數。")
            continue
        net = row["net_change"]
        lines.append(f"- {label}查詢數 {net['coverage_queries']:+,}，可評分查詢數 {net['scorable_queries']:+,}，"
                     f"可評分訪客數 {net['scorable_visitors']:+,}。有 {len(row['changed_utc_days'])} 個 UTC 日的查詢筆數變動。")
    return lines
