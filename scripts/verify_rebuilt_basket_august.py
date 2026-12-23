"""Reproduce the August cart and purchase evidence from the official Retailrocket archive."""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
from itertools import groupby
import json
import sqlite3
from zipfile import ZipFile

from api import rebuilt_index
from api.rebuilt_index import ARCHIVE, EVENT_HEADER, descriptor, read_json, training_source
from scripts.evaluate_cart_recommendations import (
    ROOT, TOP_K, WINDOWS, activity_rows, digest_row, session_baskets,
)
from scripts.retailrocket_builder import decode_event, stream_member
from scripts.score_recommendation_acceptance import FREEZE, require, window_ms
from scripts.score_recommendation_basket_roster import frozen_training, score_roster_rows


PUBLISHED = "reports/mainline/recommendation_default_paired_august_20261123.json"


def august_events(archive):
    start, end = WINDOWS["validation"]
    with ZipFile(archive) as package:
        for number, row in stream_member(package, "events.csv", EVENT_HEADER):
            timestamp, visitor, event, item, transaction = row
            clock = int(timestamp)
            if start <= clock < end:
                reason = decode_event(row)
                require(not reason, f"Invalid August event in source row {number}: {reason}")
                yield visitor, clock, event, item, transaction, "validation"


def load_august(db, archive):
    db.execute("""CREATE TABLE qualified(
                    v TEXT, t INTEGER, e TEXT, i TEXT, x TEXT, role TEXT CHECK(role='validation'),
                    PRIMARY KEY(v,t,e,i,x)) WITHOUT ROWID""")
    db.executemany("INSERT INTO qualified VALUES (?,?,?,?,?,?) ON CONFLICT(v,t,e,i,x) DO NOTHING",
                   august_events(archive))
    return db.execute("SELECT COUNT(*) FROM qualified").fetchone()[0]


def cart_queries(events):
    activity = dict.fromkeys(("view_events", "addtocart_events", "cart_timestamps", "multi_item_cart_timestamps"), 0)
    for visitor, visitor_events in groupby(events, key=lambda row: row[0]):
        for baskets in session_baskets(visitor_events, activity):
            for index, (when, items) in enumerate(baskets):
                later, targets = baskets[index + 1] if index + 1 < len(baskets) else (when, set())
                for seed in sorted(items, key=int):
                    yield {"key": [int(visitor), when, int(seed)], "query_ms": when, "through_ms": later,
                           "targets": sorted(map(int, targets - {seed})) or None}


def purchase_queries(events):
    for (visitor, transaction), rows in groupby(events, key=lambda row: row[:2]):
        group = list(rows)
        items = {int(row[2]) for row in group}
        start, end = min(row[3] for row in group), max(row[3] for row in group)
        for seed in sorted(items):
            yield {"key": [int(visitor), int(transaction), seed], "query_ms": start, "through_ms": end,
                   "targets": sorted(items - {seed}) or None}


def august_rosters(db):
    purchases = db.execute("SELECT v,x,i,t FROM qualified WHERE e='transaction' ORDER BY v,x,i,t")
    return {"cart": cart_queries(activity_rows(db, "validation", *WINDOWS["validation"])),
            "purchase": purchase_queries(purchases)}


def original_lists(state, scenario, item):
    if scenario == "cart":
        neighbors, popular = state["cart_neighbors"], state["cart_popular_prefix"]
    else:
        neighbors, popular = state["purchase_neighbors"], state["popular_purchases"][:TOP_K + 1]
    return neighbors.get(item, ()), [candidate for candidate in popular if candidate != item][:TOP_K]


def verify_fingerprints(records, scenario, training, expected):
    """Compare the complete original query/target/related/popular ledger signature."""
    state = training.model.serving_state()
    all_rows, scorable = sha256(), sha256()
    for row in records:
        visitor, anchor, seed = row["key"]
        item = str(seed)
        related, popular = original_lists(state, scenario, item)
        saved = [str(visitor), anchor if scenario == "cart" else str(anchor), item,
                 list(map(str, row["targets"] or [])), related, popular]
        digest_row(all_rows, saved)
        if row["targets"] is not None:
            digest_row(scorable, saved)
        yield row
    require(all_rows.hexdigest() == expected["all_queries_targets_and_rankings_sha256"],
            f"August {scenario} query/target/ranking signature differs")
    if "scorable_queries_targets_and_rankings_sha256" in expected:
        require(scorable.hexdigest() == expected["scorable_queries_targets_and_rankings_sha256"],
                f"August {scenario} scorable signature differs")


def check_archive(root):
    archive = root / ARCHIVE
    source = training_source(root)
    expected = {name: source[name] for name in ("bytes", "sha256")}
    require(descriptor(archive) == expected, "Retailrocket ZIP differs from the published source")
    return archive, expected


@contextmanager
def validated_august(root):
    archive, expected = check_archive(root)
    with closing(sqlite3.connect(":memory:")) as db:
        yield db, load_august(db, archive)
    require(descriptor(archive) == expected, "Retailrocket ZIP changed during verification")


def verify(root=ROOT):
    policy = read_json(root / FREEZE.relative_to(ROOT))
    reference = read_json(root / PUBLISHED)
    start, end = WINDOWS["validation"]
    require(tuple(reference["window_utc_ms"]) == (start, end) == window_ms(
        policy["development_window_utc_start_inclusive_end_exclusive"]), "Published August validation window differs")
    # Fail before the expensive training replay when only serving backups are present.
    (root / ARCHIVE).stat()
    training = frozen_training(root)
    with validated_august(root) as (db, count):
        comparisons = {}
        for scenario, rows in august_rosters(db).items():
            roster = policy["scenarios"][scenario]["development_roster"]
            checked = verify_fingerprints(rows, scenario, training, roster)
            result = score_roster_rows(checked, training, scenario, policy, (start, end),
                                       (roster["coverage_queries"], roster["scorable_queries"]))
            require(result == reference["scenarios"][scenario], f"August {scenario} comparison differs from the published report")
            comparisons[scenario] = result
    return {
        "role": reference["role"], "window_utc_ms": [start, end], "canonical_august_events": count,
        "scenarios": comparisons, "published_results_match": True, "published_query_signatures_match": True,
        "formal_scored_queries": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def scenario_results(report):
    return report["scenarios"] if "scenarios" in report else {report["scenario"]: report}


def nonnegative_counts(*values):
    return all(type(n) is int and n >= 0 for n in values)


def check_paired_result(result):
    """Reconcile the two hit counts independently of the output format."""
    total, scored = result["coverage_queries"], result["scorable_queries"]
    candidate, baseline = (result["arms"][name]["hit_queries"] for name in ("candidate", "baseline"))
    changes = result["paired_first_hit_changes"]
    gain, loss = changes["gain"], changes["loss"]
    error = "Inconsistent paired August hit counts"
    require(nonnegative_counts(total, scored, candidate, baseline, gain, loss)
            and 0 < scored <= total and 0 <= candidate - gain == baseline - loss
            and candidate + loss <= scored, error)
    if changes.keys() != {"gain", "loss"}:
        details = [changes.get(key) for key in ("earlier", "same", "later", "both_miss")]
        require(nonnegative_counts(*details) and sum(details[:3]) == candidate - gain
                and sum(details) + gain + loss == scored, error)
    for arm in (result["arms"]["candidate"], result["arms"]["baseline"]):
        if "first_hit_counts_rank_1_to_10" in arm:
            ranks = arm["first_hit_counts_rank_1_to_10"]
            require(isinstance(ranks, list) and len(ranks) == 10 and nonnegative_counts(*ranks)
                    and sum(ranks) == arm["hit_queries"] and nonnegative_counts(arm["rank_one_hits"])
                    and arm["rank_one_hits"] == ranks[0], "Inconsistent August first-hit ranks")
    gates = result.get("gates")
    require(type(result["all_gates_pass"]) is bool and (
        "gates" not in result or (isinstance(gates, dict) and gates and all(type(v) is bool for v in gates.values())
                                  and all(gates.values()) == result["all_gates_pass"])),
        "Inconsistent August gate results")


def summarize_verification(report):
    """Reduce output only after the full comparison with the published report."""
    require(tuple(report["window_utc_ms"]) == WINDOWS["validation"] and report["published_results_match"] is True
            and report.get("published_query_signatures_match", True) is True and report["reserved_test"] == "locked"
            and nonnegative_counts(report["reserved_test_ranked_queries"], report["formal_scored_queries"])
            and report["reserved_test_ranked_queries"] == report["formal_scored_queries"] == 0,
            "Unexpected scope for August development results")
    summary = {key: report[key] for key in (
        "role", "window_utc_ms", "published_results_match", "published_query_signatures_match",
        "formal_scored_queries", "reserved_test", "reserved_test_ranked_queries",
        "canonical_august_events", "frozen_training_commit",
    ) if key in report}
    summary["scenarios"] = {}
    for name, result in scenario_results(report).items():
        check_paired_result(result)
        candidate = result["arms"]["candidate"]["hit_queries"]
        baseline = result["arms"]["baseline"]["hit_queries"]
        summary["scenarios"][name] = {
            "coverage_queries": result["coverage_queries"], "scorable_queries": result["scorable_queries"],
            "candidate_hits": candidate, "baseline_hits": baseline, "net_hits": candidate - baseline,
            "gained_hits": result["paired_first_hit_changes"]["gain"],
            "lost_hits": result["paired_first_hit_changes"]["loss"],
            "all_gates_pass": result["all_gates_pass"],
        }
    return summary


def verification_markdown(report):
    """Render only aggregate development counts after successful source and result checks."""
    labels = {"browse": "瀏覽", "cart": "加購", "purchase": "購買"}
    summary = summarize_verification(report)
    comparisons, changes, intervals = [], [], []
    for name, result in scenario_results(report).items():
        label, row = labels[name], summary["scenarios"][name]
        scored, total = row["scorable_queries"], row["coverage_queries"]
        base, candidate = row["baseline_hits"], row["candidate_hits"]
        net, gain, loss = row["net_hits"], row["gained_hits"], row["lost_hits"]
        pair = result["paired_first_hit_changes"]
        both = pair["earlier"] + pair["same"] + pair["later"]
        miss = pair["both_miss"]
        comparisons.append(
            f"| {label} | {total:,} | {scored:,} | {total-scored:,} | {base:,} | {candidate:,} | {net:+,} |"
        )
        changes.append(
            f"| {label} | {gain:,} | {loss:,} | {both:,} | {miss:,} | "
            f"{pair['earlier']:,} | {pair['same']:,} | {pair['later']:,} |"
        )
        bootstrap = result["visitor_bootstrap"]
        low, high = bootstrap["hit_rate_delta_95_percentile"]
        require(nonnegative_counts(bootstrap["visitors"], bootstrap["replicates"])
                and 0 < bootstrap["visitors"] <= scored and bootstrap["replicates"] > 0
                and all(type(x) in (float, int) for x in (low, high)) and -1 <= low <= high <= 1,
                "Invalid August visitor bootstrap interval")
        passed = "通過" if row["all_gates_pass"] else "未通過"
        intervals.append(
            f"| {label} | {base/scored:.3%} | {candidate/scored:.3%} | {100*net/scored:+.3f} | "
            f"{bootstrap['visitors']:,} | {bootstrap['replicates']:,} | {100*low:+.3f} 至 {100*high:+.3f} | {passed} |"
        )
    return "\n".join([
        "## Retailrocket 2015 年 8 月推薦驗證", "",
        "重算結果與已發布的開發報告相符。正式計分 0 筆，9 月保留測試維持封存，排名 0 筆。", "",
        "### 前十名多命中幾筆？", "",
        "| 場景 | 全部查詢 | 可評分 | 未評分 | 基準命中 | 候選命中 | 淨增減 |",
        "|---|---:|---:|---:|---:|---:|---:|", *comparisons, "",
        "### 兩榜的差異來自哪裡？", "",
        "前四欄數字合計為可評分查詢數。最後三欄只拆分兩榜皆命中的查詢，比較候選榜首次命中的位置。", "",
        "| 場景 | 僅候選命中 | 僅基準命中 | 兩榜皆中 | 兩榜皆未中 | 提前 | 同名次 | 延後 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|", *changes, "",
        "### 命中率差多少？", "",
        "命中率的分母是可評分查詢。差距以候選減基準，使用未四捨五入的數值。95% 區間按訪客成對重抽估算。", "",
        "| 場景 | 基準命中率 | 候選命中率 | 差距（百分點） | 訪客 | 重抽次數 | 95% 區間（百分點） | 開發門檻 |",
        "|---|---:|---:|---:|---:|---:|---:|---|", *intervals, "",
        "開發門檻只適用於這批歷史查詢。正式採用仍需獨立名冊驗收，實際轉換率與營收影響尚未驗證。",
    ])


def check_inputs(root=ROOT, *, browse=False):
    """Verify local inputs without loading rankers, scoring, or writing to a backup."""
    checks = {"training_index": lambda: rebuilt_index.manifest(root, root / rebuilt_index.DIRECTORY)}
    if browse:
        from scripts.rebuild_browse_acceptance_inputs import load
        checks["browse_inputs"] = lambda: load(root)
    else:
        checks["retailrocket_zip"] = lambda: check_archive(root)
    results = {}
    for name, check in checks.items():
        try:
            check()
        except FileNotFoundError:
            results[name] = "missing"
        except OSError:
            results[name] = "unreadable"
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, StopIteration):
            results[name] = "invalid"
        else:
            results[name] = "verified"
    status = "inputs_checked"
    if any(value in {"invalid", "unreadable"} for value in results.values()):
        status = "input_error"
    elif "missing" in results.values():
        status = "pending_data"
    return {
        "status": status, "scope": "august_development_inputs", "checks": results,
        "development_queries_ranked": 0, "formal_scored_queries": 0,
        "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def verification_cli(description, run, argv, *, browse=False):
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--check-inputs", action="store_true",
                        help="Only verify the training index and scenario input files, without ranking")
    output.add_argument("--summary", action="store_true",
                        help="Run the complete August development verification and print only key counts and scope")
    output.add_argument("--markdown", action="store_true",
                        help="Print a Traditional Chinese comparison after the complete August development verification")
    args = parser.parse_args(argv)
    if args.check_inputs:
        report = check_inputs(browse=browse)
        print(json.dumps(report, indent=2))
        if report["status"] != "inputs_checked":
            raise SystemExit(2 if report["status"] == "pending_data" else 1)
        return
    try:
        report = run()
    except FileNotFoundError:
        inputs = "本機訓練索引和八月瀏覽名冊" if browse else "本機訓練索引和 Retailrocket 原始 ZIP"
        parser.exit(2, f"八月開發驗證缺少必要檔案。請先用 --check-inputs 核對{inputs}，並確認專案收據齊全。\n")
    if args.markdown:
        print(verification_markdown(report))
        return
    print(json.dumps(summarize_verification(report) if args.summary else report, indent=2, allow_nan=False))


def main(argv=None):
    verification_cli(__doc__, verify, argv)


if __name__ == "__main__":
    main()
