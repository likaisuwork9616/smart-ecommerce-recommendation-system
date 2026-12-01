"""Verify the original ten SELECTs in a read-only native MySQL transaction against their CSV controls."""
import argparse
from hashlib import sha256
import json

import pymysql

from scripts import verify_olist_business_sql as olist


OUTPUT = olist.ROOT / 'reports/mainline/olist_business_mysql_20261201.json'


class QuerySession:
    def __init__(self, cursor):
        self.cursor = cursor
        self.row_counts = []

    def execute(self, statement):
        self.cursor.execute(statement)
        self.row_counts.append(self.cursor.rowcount)
        return self.cursor


def study():
    from scripts.db_config import DB_CONFIG

    portable = json.loads(olist.OUTPUT.read_bytes())
    sql = (olist.ROOT / olist.SQL).read_text(encoding='utf-8')
    statements = olist.select_statements(sql)
    if sha256(sql.encode()).hexdigest() != portable['sql_sha256_utf8_lf']:
        raise ValueError('The original ten statements differ from the portable audit')
    for source in portable['sources']:
        actual = olist.descriptor(olist.ROOT / source['path'], olist.ROOT)
        if actual['sha256'] != source['sha256']:
            raise ValueError('An Olist source differs from the audited inventory')
    reference = olist.controls(olist.ROOT)
    config = {**DB_CONFIG, 'connect_timeout': 8, 'read_timeout': 120}
    with pymysql.connect(**config) as db:
        try:
            with db.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
                cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
                cursor.execute('SELECT VERSION()')
                version = cursor.fetchone()[0]
                session = QuerySession(cursor)
                results = olist.summarize(session, statements, reference)
        finally:
            db.rollback()
    checks = []
    for (key, result), rows in zip(results.items(), session.row_counts, strict=True):
        # JSON storage represents the integer delivery-day histogram keys as strings.
        normalized = json.loads(json.dumps(result, allow_nan=False))
        if normalized != portable[key]:
            raise ValueError('Native MySQL and the portable audit differ: ' + key)
        digest = sha256(json.dumps(normalized, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        checks.append({'query': key, 'returned_rows': rows, 'summary_sha256': digest})
    return {'server_version': version, 'transaction': 'REPEATABLE READ, WITH CONSISTENT SNAPSHOT, READ ONLY; rollback',
            'source_sql': olist.SQL, 'sql_sha256_utf8_lf': portable['sql_sha256_utf8_lf'],
            'portable_reference': olist.OUTPUT.relative_to(olist.ROOT).as_posix(),
            'queries': checks, 'matching_queries': len(checks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study()
    if args.check:
        published = json.loads(OUTPUT.read_bytes())
        # The linked results must reproduce across compatible MySQL patch releases.
        if {**report, 'server_version': published['server_version']} != published:
            raise ValueError('The native result no longer matches the published verification')
    else:
        OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(f"MySQL {report['server_version']}: all {report['matching_queries']} original queries match.")


if __name__ == '__main__':
    main()
