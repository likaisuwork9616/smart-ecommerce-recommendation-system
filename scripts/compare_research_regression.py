"""Compare two completed unittest text logs without treating existing errors as passes."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re


SUMMARY = re.compile(
    r"^-{70}\nRan (\d+) tests? in ([0-9]+(?:\.[0-9]+)?)s\n\n"
    r"(FAILED|OK)(?: \(([^()\n]*)\))?$", re.MULTILINE,
)
PROBLEM = re.compile(r"^={70}\n(ERROR|FAIL): (.+?)\n(?:.*\n)*?^-{70}\n", re.MULTILINE)
EXCEPTION = re.compile(r"^([\w.]+)(?:: .*)?$", re.MULTILINE)
ARCHIVE_FILES = {"locked_scope.json", "audited_result.json", "tests.log", "request.json"}
SEAL = re.compile(r"V(?:75|77|80)_(?:FIXTURE|METHOD)_SEAL_SHA256")


def archive_reason(exception, line):
    """Emit only known public archive names. Unknown messages stay out of summaries."""
    message = line.partition(": ")[2]
    if exception == "FileNotFoundError":
        match = re.search(r"""(?:^|: )(['"])(?:.*[\\/])?([^\\/'"]+)\1$""", message)
        if match and match[2] in ARCHIVE_FILES:
            return "missing_file:" + match[2]
    elif exception == "KeyError":
        if len(message) >= 2 and message[0] == message[-1] == "'" and SEAL.fullmatch(message[1:-1]):
            return "missing_key:" + message[1:-1]
    elif exception.rsplit(".", 1)[-1] == "SourceAuthorityError":
        prefix = "Previously sealed SHA anchor required: "
        if message.startswith(prefix) and SEAL.fullmatch(message[len(prefix):]):
            return "required_anchor:" + message[len(prefix):]
    elif exception == "FileExistsError" and message == "Existing real request or result forbids another measurement":
        return "repeat_measurement_blocked"
    return "unclassified"


def parse_log(path, *, include_reasons=False):
    raw = path.read_bytes()
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    text = "\n".join(raw.decode(encoding, errors="replace").splitlines()).rstrip()
    summaries = list(SUMMARY.finditer(text))
    if len(summaries) != 1 or summaries[0].end() != len(text):
        raise ValueError("Expected a single completed unittest summary at the end of the log")
    match = summaries[0]
    total, seconds, status, details = match.groups()
    counts = Counter()
    if details:
        for entry in details.split(", "):
            label, _, number = entry.partition("=")
            if label not in {"errors", "failures", "skipped", "expected failures", "unexpected successes"}:
                raise ValueError("Unknown unittest summary field")
            if label in counts or not number.isdecimal():
                raise ValueError("Invalid unittest summary count")
            counts[label] = int(number)
    if not int(total) or counts["unexpected successes"]:
        raise ValueError("Need a non-empty suite without unexpected successes")
    if (status == "FAILED") != bool(counts["errors"] + counts["failures"]):
        raise ValueError("Inconsistent unittest status and counts")

    # Keep identities for comparison, even when suppressing them in the published summary.
    problems = Counter()
    headers = list(PROBLEM.finditer(text, 0, match.start()))
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else match.start()
        trace = text[header.end():end]
        _, marker, final_trace = trace.rpartition("Traceback (most recent call last):")
        exception = EXCEPTION.search(final_trace)
        if not marker or exception is None:
            raise ValueError("Missing traceback or exception type")
        kind, name = header.groups()
        key = (kind, name, exception.group(1))
        if include_reasons:
            key += (archive_reason(exception.group(1), exception.group()),)
        problems[key] += 1
    for kind, label in (("ERROR", "errors"), ("FAIL", "failures")):
        if sum(n for key, n in problems.items() if key[0] == kind) != counts[label]:
            raise ValueError("Problem details do not match unittest summary")
    return {"tests": int(total), "seconds": float(seconds), "status": status, **counts}, problems


def describe(problems):
    return [{"kind": kind, "case": case, "exception": exc, "count": count}
            for (kind, case, exc), count in sorted(problems.items())]


def group_problems(rows, key):
    counts = Counter()
    for problem, count in rows.items():
        counts[key(problem)] += count
    return counts


def compare_logs(previous, current, *, summary=False):
    baseline, old = parse_log(previous, include_reasons=summary)
    latest, new = parse_log(current, include_reasons=summary)
    result = {
        "previous": baseline, "current": latest,
        "test_count_change": latest["tests"] - baseline["tests"],
        "skip_count_change": latest.get("skipped", 0) - baseline.get("skipped", 0),
    }
    if not summary:
        return {**result, "same_problems": old == new, "added": describe(new - old), "removed": describe(old - new)}

    def reasons(rows):
        return dict(sorted(group_problems(rows, lambda key: key[-1]).items()))

    old_cases = group_problems(old, lambda key: key[:3])
    new_cases = group_problems(new, lambda key: key[:3])
    return {
        **result, "same_problems": old_cases == new_cases,
        "added_count": (new_cases - old_cases).total(), "removed_count": (old_cases - new_cases).total(),
        "same_problems_and_reasons": old == new,
        "previous_reasons": reasons(old), "current_reasons": reasons(new),
        "added_by_reason": reasons(new - old), "removed_by_reason": reasons(old - new),
    }


def markdown_summary(result):
    """Report only aggregate counts. Never interpolate names, paths or arbitrary error messages."""
    statuses = {"FAILED": "未通過", "OK": "通過"}
    reasons = {
        "missing_file": "缺少封存檔案", "required_anchor": "缺少既有來源憑證",
        "missing_key": "缺少封存指紋鍵值", "repeat_measurement_blocked": "拒絕重複量測",
        "unclassified": "未分類",
    }
    lines = [
        f"# 完整研究測試比對（本次{statuses[result['current']['status']]}）", "",
        "| 紀錄 | 結果 | 測試數 | 錯誤 | 斷言失敗 | 略過 | 預期失敗 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for key, label in (("previous", "上次"), ("current", "本次")):
        entry = result[key]
        counts = [entry.get(field, 0) for field in ("tests", "errors", "failures", "skipped", "expected failures")]
        lines.append(f"| {label} | {statuses[entry['status']]} | " + " | ".join(map(str, counts)) + " |")
    lines.extend([
        "", f"按用例、子案例、例外類型和出現次數比較，新增 {result['added_count']} 次，"
        f"消失 {result['removed_count']} 次。", "",
        "| 原因 | 上次 | 本次 | 新增 | 消失 |", "|---|---:|---:|---:|---:|",
    ])
    columns = []
    for name in ("previous_reasons", "current_reasons", "added_by_reason", "removed_by_reason"):
        counts = Counter()
        for reason, number in result[name].items():
            counts[reason.partition(":")[0]] += number
        columns.append(counts)
    for category, label in reasons.items():
        lines.append(f"| {label} | " + " | ".join(str(c[category]) for c in columns) + " |")
    lines.extend([
        "", "表格先逐一比對每個用例的原因，再加總出現次數。同一用例改為缺另一份檔案時，"
        "會各新增和消失一次。同一份缺檔也可能影響多個用例。",
    ])
    if any(c["unclassified"] for c in columns):
        lines.append("未分類只比對到例外類型，請在本機查閱原始紀錄確認原因。")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--summary", action="store_true",
                      help="Count known archive blockers without emitting case names, paths or exception messages")
    mode.add_argument("--markdown", action="store_true", help="Show the aggregate comparison in Traditional Chinese")
    args = parser.parse_args(argv)
    summary = args.summary or args.markdown
    try:
        result = compare_logs(args.previous, args.current, summary=summary)
    except (OSError, ValueError) as error:
        if summary and isinstance(error, OSError):
            parser.error("Cannot read a regression log")
        parser.error(str(error))
    print(markdown_summary(result) if args.markdown else json.dumps(result, indent=2))
    return int(result["current"]["status"] != "OK")


if __name__ == "__main__":
    raise SystemExit(main())
