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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("--summary", action="store_true",
                        help="Count known archive blockers without emitting case names, paths or exception messages")
    args = parser.parse_args(argv)
    try:
        result = compare_logs(args.previous, args.current, summary=args.summary)
    except (OSError, ValueError) as error:
        if args.summary and isinstance(error, OSError):
            parser.error("Cannot read a regression log")
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    return int(result["current"]["status"] != "OK")


if __name__ == "__main__":
    raise SystemExit(main())
