"""Reconstruct the published UCI customer activity aggregates from the original workbook."""
import argparse
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts import uci_rfm_reference as reference, uci_rfm_temporal as temporal
from scripts.audit_uci_retail_ii import sha
from scripts.audit_uci_rfm_next_year_activity import ORIGINAL, OUTPUT as PUBLISHED, ROOT, score_cohort
from scripts.freeze_uci_rfm_contract import POLICY


OUTPUT = Path('.runtime/uci-rfm/next-year-activity.json')


def read_json(path):
    return json.loads(path.read_bytes())


def customer_snapshot(db, window, arm, fields):
    rows, invoices, customers = reference.expected(reference.prepare(db, window), arm)
    # The reference streams populate paid invoices before assigning customer states.
    for _ in rows():
        pass
    for _ in invoices():
        pass
    return [dict(zip(fields, row, strict=True)) for row in customers()]


def cohort_rows(rows):
    for row in rows:
        yield {**row, 'rfm_usable': 'true' if row['rfm_usable'] else 'false'}


def rebuild(root=ROOT):
    published = read_json(root / PUBLISHED.relative_to(ROOT))
    source = next(record for record in published['verified_sources'] if record['path'] == ORIGINAL)
    workbook = root / ORIGINAL
    if workbook.stat().st_size != source['bytes'] or sha(workbook) != source['sha256']:
        raise ValueError('UCI workbook differs from the published source')
    policy = read_json(root / POLICY)
    arm = next(item for item in policy['arms'] if item['id'] == 'main')
    fields = policy['planned_outputs']['customers_fields']
    snapshots = {}
    with closing(reference.database(':memory:')) as db:
        reference.load_workbook(db, workbook)
        for window in policy['windows']:
            rows = customer_snapshot(db, window, arm, fields)
            snapshots[window['id']] = rows
            print(f"{window['id']} main snapshot rebuilt for {len(rows):,} customers", flush=True)
    if sha(workbook) != source['sha256']:
        raise ValueError('UCI workbook changed during reconstruction')

    first, second = snapshots['T1'], snapshots['T2']
    cuts = temporal.fit_reference(first, 'main/T1')
    scored = temporal.apply(first, cuts)
    cohort, _ = score_cohort(cohort_rows(scored), cohort_rows(second), cuts['axes'])
    if any(value != published[key] for key, value in cohort.items()):
        raise ValueError('Reconstructed UCI groups differ from the published aggregates')
    return {'source': source, 'reference': PUBLISHED.relative_to(ROOT).as_posix(),
            'windows_start_inclusive_end_exclusive': published['windows_start_inclusive_end_exclusive'], **cohort}


def save_or_check(report, path, *, check):
    if check or path.exists():
        if read_json(path) != report:
            raise ValueError(f'Saved RFM report differs from the workbook reconstruction: {path}')
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.report-', dir=path.parent) as temporary:
        staged = Path(temporary) / path.name
        staged.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
        path.hardlink_to(staged)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Recompute and compare the saved aggregate report')
    args = parser.parse_args()
    report = rebuild()
    save_or_check(report, ROOT / OUTPUT, check=args.check)
    for group in report['axes']['F']['levels']:
        print(f"F{group['score']}: {group['complete_active']:,} / {group['customers']:,} complete active next year")
    print(f'All 15 RFM groups and their joined cohort match the published aggregates. Report: {OUTPUT.as_posix()}')


if __name__ == '__main__':
    main()
