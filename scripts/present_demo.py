"""Focused, reproducible live-demo views. Does not display .env or API keys."""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tripdb.db import ROOT, connect, rows


def show_table(records):
    if not records:
        print('(No rows)')
        return
    keys = list(records[0])
    values = [[str(row[k]) if row[k] is not None else 'NULL' for k in keys] for row in records]
    widths = [min(48, max(len(k), *(len(v[i]) for v in values))) for i,k in enumerate(keys)]
    def line(values):
        return ' | '.join(value[:width].ljust(width) for value,width in zip(values,widths))
    print(line(keys))
    print('-+-'.join('-'*width for width in widths))
    for record in values:
        print(line(record))


def section(title):
    print('\n' + title + '\n' + '='*len(title))


def overview():
    section('Actual MySQL database')
    for table in ['destinations','attractions','contains','categories',
                  'classified_as','weather_daily','trips','prefers','itinerary_items']:
        print(f'{table:26} {rows(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]:>8,}')
    show_table(rows('''SELECT ROUND(SUM(data_length+index_length)/1024/1024,2) AS approximate_MiB
        FROM information_schema.tables WHERE table_schema=DATABASE()'''))
    show_table(rows('''SELECT SUM(attraction_load_status='complete') AS attraction_destinations,
        SUM(weather_load_status='complete') AS weather_destinations FROM destinations'''))


def pipeline():
    section('Acquire -> transform -> MySQL')
    print('GeoNames: ZIP -> UTF-8 tab-delimited rows -> destinations')
    print('Geoapify: JSON pages -> provider IDs, categories, distances -> attraction tables')
    print('Open-Meteo: daily JSON arrays -> date/null validation -> weather_daily')
    print('Collect new data with python -m tripdb catalog or python -m tripdb collect ID --provider weather|attractions.')
    print('The following record is read from the stored database; this command does not acquire or reload data.')
    show_table(rows("""SELECT a.name,a.environment,a.estimated_visit_minutes,da.distance_km
        FROM contains da JOIN attractions a ON da.attraction_id=a.attraction_id
        WHERE da.destination_id=32359 ORDER BY da.distance_km,a.attraction_id LIMIT 1"""))


def schema():
    section('Implemented keys and relationships')
    print('destinations 1:N contains N:1 attractions')
    print('attractions 1:N classified_as N:1 categories')
    print('destinations 1:N weather_daily; destinations 1:N trips')
    print('trips 1:N prefers N:1 categories; trips 1:N itinerary_items N:1 attractions')
    for table in ['contains','weather_daily','itinerary_items']:
        print('\n'+table)
        show_table(rows('''SELECT column_name,column_type,column_key,is_nullable
            FROM information_schema.columns WHERE table_schema=DATABASE()
            AND table_name=%s ORDER BY ordinal_position''',(table,)))
    print('\nActual junction-table foreign keys:')
    show_table(rows('''SELECT column_name,referenced_table_name,referenced_column_name
        FROM information_schema.key_column_usage WHERE table_schema=DATABASE()
        AND table_name='contains' AND referenced_table_name IS NOT NULL'''))


QUERY_EXAMPLES = [
    ('Which museum or park activities are nearest to Los Angeles?', '''SELECT a.name,a.environment,da.distance_km
FROM contains da JOIN attractions a ON da.attraction_id=a.attraction_id
WHERE da.destination_id=%s AND EXISTS (
 SELECT 1 FROM classified_as ac JOIN categories c ON ac.category_id=c.category_id
 WHERE ac.attraction_id=a.attraction_id AND c.category_name IN ('Museums','Parks'))
ORDER BY da.distance_km,a.attraction_id LIMIT 8''', (32359,)),
    ('What does saved trip 1 contain, in day/position order?', '''SELECT i.day_number,i.position,a.name,i.estimated_visit_minutes
FROM itinerary_items i JOIN attractions a ON i.attraction_id=a.attraction_id
WHERE i.trip_id=%s ORDER BY i.day_number,i.position''',(1,)),
    ('Does each occupied day respect the activity limit?', '''SELECT i.day_number,COUNT(*) AS activities,
 SUM(i.estimated_visit_minutes) AS minutes,COUNT(*)<=t.max_activities_per_day AS within_limit
FROM itinerary_items i JOIN trips t ON i.trip_id=t.trip_id
WHERE i.trip_id=%s AND i.role='primary'
GROUP BY i.day_number,t.max_activities_per_day ORDER BY i.day_number''',(1,)),
    ('Which requested interests are missing from trip 1?', '''SELECT c.category_name FROM prefers tc JOIN categories c ON tc.category_id=c.category_id
WHERE tc.trip_id=%s AND NOT EXISTS (
 SELECT 1 FROM itinerary_items i JOIN classified_as ac ON i.attraction_id=ac.attraction_id
 WHERE i.trip_id=tc.trip_id AND i.role='primary' AND ac.category_id=tc.category_id)''',(1,)),
]


def query_examples():
    for question,sql,params in QUERY_EXAMPLES:
        section(question)
        print(sql,'\nParameters:',params,'\n')
        show_table(rows(sql,params))


def print_plan(plan):
    for line in str(next(iter(plan.values()))).splitlines():
        print(line if len(line)<=230 else line[:230]+' [long bound shortened for display]')


def experiment():
    from tripdb.queries import destination_search_query, search_destinations
    section('LIVE experiment: exact app search for San in US, limit 100')
    sql, params = destination_search_query('San', 'US')
    print(sql, '\nParameters:', params)
    index = 'idx_destinations_country_name'
    results = []
    plans = []
    baseline_rows = None
    with connect() as conn, conn.cursor() as cur:
        cur.execute('SHOW INDEX FROM destinations WHERE Key_name=%s', (index,))
        if cur.fetchone():
            cur.execute(f'DROP INDEX {index} ON destinations')
        try:
            for indexed in [False, True]:
                if indexed:
                    cur.execute(f'CREATE INDEX {index} ON destinations(country_code,name)')
                cur.execute('ANALYZE TABLE destinations')
                section('With selected index' if indexed else 'Without selected index')
                cur.execute('EXPLAIN ANALYZE ' + sql, params)
                plan = cur.fetchone()
                print_plan(plan)
                cur.execute(sql, params)
                expected = list(cur.fetchall())
                if baseline_rows is None:
                    baseline_rows = expected
                assert expected == baseline_rows, 'Index changed the search result.'
                times = []
                for _ in range(7):
                    before = time.perf_counter()
                    cur.execute(sql, params)
                    assert list(cur.fetchall()) == expected
                    times.append((time.perf_counter() - before) * 1000)
                results.append({'design': 'country/name index' if indexed else 'baseline',
                                'rows': len(expected), 'median_client_ms': round(statistics.median(times), 3)})
                plans.append(plan)
        finally:
            # Leave the actual product index installed, even after a failed rehearsal.
            cur.execute('SHOW INDEX FROM destinations WHERE Key_name=%s', (index,))
            if not cur.fetchone():
                cur.execute(f'CREATE INDEX {index} ON destinations(country_code,name)')
            cur.execute('ANALYZE TABLE destinations')
            conn.commit()
    assert search_destinations('San', 'US') == baseline_rows
    show_table(results)
    path = ROOT / 'output/benchmarks/app_destination_search.json'
    path.write_text(json.dumps({'sql': sql, 'params': params, 'repetitions': 7,
        'measurements': results, 'plans': plans, 'results_identical': True,
        'final_index': index}, indent=2, default=str))
    print('The app search returned identical results. Selected index remains installed.')


def evidence():
    section('Recorded experiment evidence (works without a database connection)')
    path=sorted((ROOT/'output/benchmarks').glob('[0-9]*.json'))[-1]
    data=json.loads(path.read_text())
    print('Recorded UTC:',data['recorded_at_utc'],'MySQL:',data['mysql'])
    for e in data['experiments']:
        section(e['question'])
        show_table([{'index':v['index'],'median_ms':round(v['median_ms'],3),'rows':v['result_rows']}
                    for v in e['designs']])
        if e['name']=='destination_search':
            print('\nRecorded baseline plan:');print_plan(e['designs'][0]['explain_analyze'])
            print('\nRecorded composite-index plan:');print_plan(e['designs'][-1]['explain_analyze'])


def join_plan():
    from tripdb.benchmark import EXPERIMENTS
    section('How MySQL executes a representative join and aggregation')
    spec=EXPERIMENTS['indoor_category_summary']
    params=(11369,)
    print('Question:',spec['question'],'\nParis destination_id:',params[0])
    print(spec['sql'])
    show_table(rows(spec['sql'],params))
    with connect() as conn,conn.cursor() as cur:
        cur.execute('EXPLAIN ANALYZE '+spec['sql'],params)
        print_plan(cur.fetchone())


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('step',choices=['overview','part-a','pipeline','schema','queries','experiment','evidence','join-plan'])
    args=parser.parse_args()
    actions={'overview':overview,'part-a':pipeline,'pipeline':pipeline,'schema':schema,
             'queries':query_examples,'experiment':experiment,'evidence':evidence,'join-plan':join_plan}
    actions[args.step]()
