"""Replay the frozen cold/warm product-category development pairs, or verify a private JSONL packet."""
import argparse
from collections import Counter
from contextlib import closing, contextmanager
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

from scripts.audit_retailrocket_cart_support import DB, GAP_MS, ROOT
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of, training_catalog
from scripts.evaluate_june_single_product_category_fill import study as replay_june
from scripts.evaluate_single_product_category_fill import COLD, SOURCES, WARM, PairedQueries, category_policies
from scripts.evaluate_single_product_next_view import evaluate_month, transitions
from scripts.score_home_first_view_acceptance import BOOTSTRAP
from scripts.score_recommendation_acceptance import packet_rows, require


FREEZE = ROOT / "docs/contracts/product_page_category_development_v1.json"
SCHEMA = "single_product_category_development_v1"
MONTHS = ("2015-06", "2015-07", "2015-08")
DIRECT, CATEGORY, GLOBAL = SOURCES
SCOPE = ("cold", "warm")
ROW_FIELDS = {"visitor", "timestamp", "seed", "next_timestamp", "targets", "temperature",
              "seed_category", "baseline", "candidate"}
SEPTEMBER_START = 1441065600000


def load_freeze():
    freeze = json.loads(FREEZE.read_bytes())
    require(freeze["schema"] == SCHEMA and tuple(freeze["development_months"]) == MONTHS
            and freeze["role"] == "development_replay" and freeze["adoption_thresholds"] is None
            and SOURCES == ("direct_co_view", "category_popularity", "global_popularity"),
            "Unexpected development contract")
    return freeze


def manifest_header(month, freeze):
    require(month in MONTHS, "Only the three frozen development months may be scored")
    spec = freeze["development_months"][month]
    train, window = spec["train_ms"], spec["development_ms"]
    require(train[0] < train[1] == window[0] < window[1] <= SEPTEMBER_START, "Forbidden evaluation window")
    return {"schema": SCHEMA, "role": "development_replay", "month": month, "frozen_source": spec}


def valid_id(value):
    return isinstance(value, str) and value.isascii() and value.isdecimal() and str(int(value)) == value


def unpack_slots(slots, allowed):
    require(isinstance(slots, (tuple, list)) and len(slots) == TOP_K, "Each arm must supply ten slots")
    items, sources = [], []
    for slot in slots:
        require(isinstance(slot, (tuple, list)) and len(slot) == 2 and valid_id(slot[0])
                and slot[1] in allowed, "Invalid item or slot source")
        items.append(slot[0])
        sources.append(slot[1])
    require(len(set(items)) == TOP_K, "Duplicate item within one arm")
    return tuple(items), tuple(sources)


class DevelopmentPairs:
    def __init__(self, spec):
        self.spec = spec
        self.previous_key = None
        self.roster = sha256()
        self.temperatures = sha256()
        self.rankings = sha256()
        self.rows = Counter()
        self.summaries = {name: PairedQueries() for name in ("all", *SCOPE)}

    def add(self, row):
        require(isinstance(row, dict) and row.keys() == ROW_FIELDS, "Unexpected paired-row schema")
        visitor, t, seed, next_t = (row[k] for k in ("visitor", "timestamp", "seed", "next_timestamp"))
        temp, category, targets = (row[k] for k in ("temperature", "seed_category", "targets"))
        start, end = self.spec["development_ms"]
        require(valid_id(visitor) and valid_id(seed) and type(t) is int and type(next_t) is int
                and start <= t < next_t < end and next_t <= t + GAP_MS <= end,
                "Invalid key or label outside the complete development horizon")
        key = (visitor, t)
        require(self.previous_key is None or self.previous_key < key, "Duplicate or unsorted query key")
        require(temp in SCOPE and (category is None or valid_id(category)), "Invalid query metadata")
        require(isinstance(targets, (tuple, list)) and targets and all(map(valid_id, targets))
                and list(targets) == sorted(set(targets), key=int), "Invalid or unordered next-view basket")
        baseline, before_sources = unpack_slots(row["baseline"], (DIRECT, GLOBAL))
        candidate, after_sources = unpack_slots(row["candidate"], SOURCES)
        direct = before_sources.count(DIRECT)
        same_category = after_sources.count(CATEGORY)
        require(before_sources == (DIRECT,) * direct + (GLOBAL,) * (TOP_K - direct)
                and after_sources == (DIRECT,) * direct + (CATEGORY,) * same_category
                + (GLOBAL,) * (TOP_K - direct - same_category), "Invalid slot-source order or direct count")
        require(baseline[:direct] == candidate[:direct] and seed not in baseline[:direct],
                "Direct co-view item or position moved")
        require(temp != "cold" or (not direct and seed not in baseline and seed not in candidate),
                "Cold baseline/candidate must exclude the seed and direct items")
        require((not same_category or category is not None) and (direct < TOP_K or category is None),
                "Category source disagrees with the lookup")
        prefix = candidate[:direct + same_category]
        require(seed not in prefix, "A category seat cannot repeat the seed")
        remaining = tuple(item for item in baseline[direct:] if item not in prefix)
        require(candidate == (prefix + remaining)[:TOP_K], "Global suffix must retain original order")
        before, after = first_hit(baseline, targets), first_hit(candidate, targets)
        cold = temp == "cold"
        cold_policy = candidate if cold else baseline
        ranks = [None if cold else before, before, after if cold else before, after]
        digest_row(self.roster, [visitor, t, seed, next_t, targets])
        digest_row(self.temperatures, [visitor, t, seed, temp])
        digest_row(self.rankings, [visitor, t, seed, targets, direct, category, baseline, cold_policy,
                                   candidate, same_category, ranks])
        for name in ("all", temp):
            self.summaries[name].add(visitor, before, after, baseline != candidate)
        self.previous_key = key
        self.rows[temp] += 1

    def report(self, reference):
        require(all(self.rows[k] == self.spec[k + "_queries"] for k in SCOPE),
                "Cold/warm denominators differ from the frozen development roster")
        require(self.roster.hexdigest() == self.spec["single_page_roster_sha256"],
                "Development roster or targets differ")
        require(self.temperatures.hexdigest() == self.spec["query_temperature_sha256"],
                "Development cold/warm membership differs for one or more queries")
        require(self.rankings.hexdigest() == self.spec["fallback_rankings_first_hits_and_sources_sha256"],
                "Frozen rankings, seat sources, category, or temperature differ")
        pairs = {name: value.report() for name, value in self.summaries.items()}
        for temp, comparison in (("cold", COLD), ("warm", WARM)):
            require(pairs[temp] == reference["comparisons"][comparison][temp],
                    "Scoped paired scores differ from the original development report")
        return {"with_ten_in_both_arms": sum(self.rows.values()), "single_page_roster_sha256": self.roster.hexdigest(),
                "query_temperature_sha256": self.temperatures.hexdigest(),
                "fallback_rankings_first_hits_and_sources_sha256": self.rankings.hexdigest(), "paired": pairs}


def reference_for(month, spec):
    source = json.loads((ROOT / spec["reference"]).read_bytes())
    ref = source["june"] if month == "2015-06" else source["months"][month]
    train = ref["training"]["category_popularity"] if month == "2015-06" else ref["training"]
    require(train["ranked_items_views_and_categories_sha256"] == spec["training_catalog_sha256"]
            and all(ref[k] == spec[k] for k in ("single_page_roster_sha256", "original_p0_c1_rankings_sha256",
                                                 "fallback_rankings_first_hits_and_sources_sha256"))
            and source["reserved_test"] == "locked"
            and source["formal_scored_queries"] == source["reserved_test_ranked_queries"] == 0,
            "Source report does not match the frozen development release")
    return ref


def paired_row(visitor, t, seed, next_t, targets, warm, direct, category, lists, category_seats):
    _, baseline, _, candidate = lists
    def slots(items, same_category):
        sources = [DIRECT] * direct + [CATEGORY] * same_category + [GLOBAL] * (TOP_K - direct - same_category)
        return list(zip(items, sources, strict=True))
    return {"visitor": visitor, "timestamp": t, "seed": seed, "next_timestamp": next_t, "targets": targets,
            "temperature": "warm" if warm else "cold", "seed_category": category,
            "baseline": slots(baseline, 0), "candidate": slots(candidate, category_seats)}


def labelled_times(db, spec):
    start, end = spec["development_ms"]
    events = db.execute("SELECT v,t,i FROM qualified WHERE role=? AND e='view' AND t>=? AND t<? ORDER BY v,t",
                        (spec["ledger_role"], start, end))
    for v, t, seeds, next_t, targets in transitions(events):
        if len(seeds) == 1 and next_t is not None and next_t <= t + GAP_MS <= end:
            yield v, t, seeds[0], next_t, targets


def replay_month(month, freeze, write_row=None):
    spec = manifest_header(month, freeze)["frozen_source"]
    reference = reference_for(month, spec)
    audit = DevelopmentPairs(spec)
    timed = None

    def observer_factory(observed_month, db, page):
        nonlocal timed
        require(observed_month == month, "Development source month changed")
        item_categories, popular, categories, train = training_catalog(db, spec["train_ms"])
        require(train["ranked_items_views_and_categories_sha256"] == spec["training_catalog_sha256"]
                and page.catalog == item_categories.keys() and tuple(popular) == page.popularity[:len(popular)],
                "Ranking arms do not have the same frozen training inputs")
        timed = labelled_times(db, spec)
        direct_count = lru_cache(maxsize=None)(page.direct_count)

        def observe(visitor, t, seed, targets, _, original):
            joined = next(timed, None)
            require(joined is not None and joined[:3] == (visitor, t, seed) and joined[4] == targets,
                    "Different anchor, visitor or target across the arms")
            direct = direct_count(seed) if original else 0
            category = category_as_of(db, seed, t)[0] if direct < TOP_K else None
            lists, n = category_policies(seed, original, direct, category, popular, categories)
            row = paired_row(visitor, t, seed, joined[3], targets, bool(original), direct, category, lists, n)
            audit.add(row)
            if write_row is not None:
                write_row(row)
            if audit.rows.total() == spec["cold_queries"] + spec["warm_queries"]:
                require(next(timed, None) is None, "Unexpected additional timed queries")
        return observe

    if month == "2015-06":
        page = replay_june(observer_factory=observer_factory)["june"]["baseline"]
    else:
        uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            page = evaluate_month(db, month, observer_factory=observer_factory)
    require(page["single_product_pages"]["rankings_sha256"] == spec["original_p0_c1_rankings_sha256"],
            "Original product-page rankings differ from the frozen catalog")
    return audit.report(reference)


@contextmanager
def private_packet_writer(month, freeze):
    parent = ROOT / ".runtime/product_page_category_development"
    parent.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix=month + "-", dir=parent))
    path, digest = directory / "pairs.jsonl", sha256()
    try:
        with path.open("xb") as stream:
            def write(row):
                line = (json.dumps(row, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")
                digest.update(line)
                stream.write(line)
            yield write, directory
        manifest = {**manifest_header(month, freeze), "pairs": {"file": path.name, "sha256": digest.hexdigest()}}
        (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    except BaseException:
        path.unlink(missing_ok=True)
        (directory / "manifest.json").unlink(missing_ok=True)
        directory.rmdir()
        raise


def score_packet(manifest_path, freeze, *, observe_verified_clusters=None):
    path = Path(manifest_path).resolve()
    manifest = json.loads(path.read_bytes())
    require(isinstance(manifest, dict), "Expected a private development packet manifest")
    month = manifest.get("month")
    expected = manifest_header(month, freeze)
    require(set(manifest) == {*expected, "pairs"} and all(manifest[k] == v for k, v in expected.items()),
            "Only a frozen development manifest is accepted; formal use is unavailable")
    descriptor = manifest["pairs"]
    require(isinstance(descriptor, dict) and descriptor.keys() == {"file", "sha256"}
            and descriptor["file"] == "pairs.jsonl" and isinstance(descriptor["sha256"], str)
            and len(descriptor["sha256"]) == 64
            and all(c in "0123456789abcdef" for c in descriptor["sha256"]), "Invalid private packet descriptor")
    spec = expected["frozen_source"]
    audit = DevelopmentPairs(spec)
    reference = reference_for(month, spec)
    with packet_rows(path, descriptor) as records:
        for row in records:
            audit.add(row)
    report = audit.report(reference)
    if observe_verified_clusters is not None:
        observe_verified_clusters(month, {name: pair.by_visitor for name, pair in audit.summaries.items()})
    return month, report


def result(months, freeze):
    return {"role": freeze["role"], "contract": FREEZE.relative_to(ROOT).as_posix(), "months": months,
            "visitor_bootstrap": BOOTSTRAP, "adoption_thresholds": None, "adoption_decision": freeze["adoption_decision"],
            "production_default": freeze["production_default"], "formal_scored_queries": 0,
            "reserved_test": "locked", "reserved_test_ranked_queries": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    replay = sub.add_parser("replay", help="Rebuild the allowlisted monthly rosters and rankings")
    replay.add_argument("--month", choices=MONTHS, help="Default: replay all three months")
    replay.add_argument("--write-private-packet", action="store_true", help="Also save the raw packet under .runtime/")
    packet = sub.add_parser("packet", help="Score a private export against the frozen development evidence")
    packet.add_argument("manifest", type=Path)
    for command in (replay, packet):
        command.add_argument("--output", type=Path, help="Write the aggregate JSON; default: stdout")
    args = parser.parse_args()
    freeze = load_freeze()
    months = {}
    if args.mode == "packet":
        month, summary = score_packet(args.manifest, freeze)
        months[month] = summary
    else:
        for month in ((args.month,) if args.month else MONTHS):
            if args.write_private_packet:
                with private_packet_writer(month, freeze) as (write, directory):
                    months[month] = replay_month(month, freeze, write)
                print(f"Private packet: {directory / 'manifest.json'}", file=sys.stderr)
            else:
                months[month] = replay_month(month, freeze)
    output = json.dumps(result(months, freeze), indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(output, encoding="utf-8", newline="\n")
    else:
        print(output, end="")


if __name__ == "__main__":
    main()
