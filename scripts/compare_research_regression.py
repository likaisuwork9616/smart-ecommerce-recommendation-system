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


def parse_log(path):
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

    # Retain subtest labels and repeats. Omit paths, traceback line numbers and messages.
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
        problems[kind, name, exception.group(1)] += 1
    for kind, label in (("ERROR", "errors"), ("FAIL", "failures")):
        if sum(n for key, n in problems.items() if key[0] == kind) != counts[label]:
            raise ValueError("Problem details do not match unittest summary")
    return {"tests": int(total), "seconds": float(seconds), "status": status, **counts}, problems


def describe(problems):
    return [{"kind": kind, "case": case, "exception": exc, "count": count}
            for (kind, case, exc), count in sorted(problems.items())]


def compare_logs(previous, current):
    baseline, old = parse_log(previous)
    latest, new = parse_log(current)
    return {
        "previous": baseline, "current": latest,
        "same_problems": old == new, "added": describe(new - old), "removed": describe(old - new),
        "test_count_change": latest["tests"] - baseline["tests"],
        "skip_count_change": latest.get("skipped", 0) - baseline.get("skipped", 0),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    args = parser.parse_args(argv)
    try:
        result = compare_logs(args.previous, args.current)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    return int(result["current"]["status"] != "OK")


if __name__ == "__main__":
    raise SystemExit(main())
