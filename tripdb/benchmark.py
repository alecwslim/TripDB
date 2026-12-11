"""Reproducible physical-design experiments on a fixed, existing dataset.

Temporary bench_* indexes are compared; the chosen destination search index is
temporarily removed for its baseline and restored afterward. Foreign-key/primary-key indexes
are retained in the baseline. Run while ingestion and UI writes are paused.
"""
import json
import platform
import statistics
import time
from datetime import datetime, timezone

from .db import ROOT, connect
from .queries import destination_search_query

EXPERIMENTS = {
    'destination_search': {
        'question': 'Which destinations in a country match a city-name prefix?',
        'sql': destination_search_query('San', 'US')[0],
        'params': destination_search_query('San', 'US')[1], 'table': 'destinations',
        'designs': [None, '(country_code)', '(name)', '(country_code,name)'],
    },
    'nearby_attractions': {
        'question': 'Which attractions are nearest to a destination?',
        'sql': 'SELECT attraction_id,distance_km FROM contains WHERE destination_id=%s AND distance_km<=%s ORDER BY distance_km,attraction_id',
        'params': None, 'table': 'contains',
        'designs': [None, '(destination_id,distance_km)', '(distance_km,destination_id)'],
    },
    'weather_range': {
        'question': 'What daily historical conditions occurred at a destination in a date range?',
        'sql': 'SELECT observation_date,temp_max_c,precipitation_mm FROM weather_daily WHERE destination_id=%s AND observation_date BETWEEN %s AND %s ORDER BY observation_date',
        'params': None, 'table': 'weather_daily',
        'designs': [None, '(observation_date,destination_id)', '(destination_id,observation_date,temp_max_c,precipitation_mm)'],
    },
    'indoor_category_summary': {
        'question': 'Which interests have the most estimated indoor attractions near a destination?',
        'sql': '''SELECT c.category_name,COUNT(DISTINCT a.attraction_id) AS attraction_count,
            AVG(da.distance_km) AS avg_distance_km FROM contains da
            JOIN attractions a ON da.attraction_id=a.attraction_id
            JOIN classified_as ac ON a.attraction_id=ac.attraction_id
            JOIN categories c ON ac.category_id=c.category_id
            WHERE da.destination_id=%s AND a.environment='indoor'
            GROUP BY c.category_id,c.category_name
            ORDER BY attraction_count DESC,c.category_name''',
        'params': None, 'table': 'attractions',
        'designs': [None, '(environment)', '(environment,attraction_id)'],
    },
}


def run_benchmarks(repetitions=7):
    if repetitions < 3:
        raise ValueError('Use at least three repetitions.')
    conn = connect()
    output = {'recorded_at_utc': datetime.now(timezone.utc).isoformat(),
              'python': platform.python_version(), 'cache_policy': 'one warmup per design; warm-cache measurements',
              'repetitions': repetitions, 'experiments': []}
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT VERSION() AS version')
            output['mysql'] = cur.fetchone()['version']
            tables = ['destinations', 'attractions', 'contains', 'weather_daily']
            output['row_counts'] = {}
            for table in tables:
                cur.execute(f'SELECT COUNT(*) AS n FROM {table}')
                output['row_counts'][table] = cur.fetchone()['n']
            cur.execute("SELECT destination_id FROM destinations WHERE weather_load_status='complete' ORDER BY destination_id LIMIT 1")
            weather_dest = cur.fetchone()
            cur.execute('SELECT destination_id FROM contains GROUP BY destination_id ORDER BY COUNT(*) DESC,destination_id LIMIT 1')
            attraction_dest = cur.fetchone()
            for name, spec in EXPERIMENTS.items():
                if name == 'weather_range' and not weather_dest or name in ('nearby_attractions','indoor_category_summary') and not attraction_dest:
                    output['experiments'].append({'name': name, 'status': 'skipped: no populated data'})
                    continue
                params = spec['params']
                if name == 'weather_range':
                    params = (weather_dest['destination_id'], '2021-06-01', '2021-08-31')
                if name == 'nearby_attractions':
                    params = (attraction_dest['destination_id'], 10)
                if name == 'indoor_category_summary':
                    params = (attraction_dest['destination_id'],)
                table, index = spec['table'], 'bench_' + name
                cur.execute(f'SHOW INDEX FROM {table} WHERE Key_name=%s', (index,))
                if cur.fetchone():
                    raise ValueError(f'{index} already exists; remove it explicitly before benchmarking.')
                cur.execute(f'ANALYZE TABLE {table}')
                result = {'name': name, 'question': spec['question'], 'sql': spec['sql'], 'params': params, 'designs': []}
                baseline_rows = None
                # Compare alternatives without the chosen search index masking the baseline.
                restore_search_index = False
                if name == 'destination_search':
                    cur.execute("SHOW INDEX FROM destinations WHERE Key_name='idx_destinations_country_name'")
                    restore_search_index = bool(cur.fetchone())
                    if restore_search_index:
                        cur.execute('DROP INDEX idx_destinations_country_name ON destinations')
                try:
                    for design in spec['designs']:
                        if design:
                            cur.execute(f'CREATE INDEX {index} ON {table} {design}')
                        try:
                            cur.execute(f'ANALYZE TABLE {table}')
                            cur.execute('EXPLAIN FORMAT=JSON ' + spec['sql'], params)
                            plan = cur.fetchone()
                            cur.execute('EXPLAIN ANALYZE ' + spec['sql'], params)
                            actual = cur.fetchone()
                            cur.execute(spec['sql'], params)
                            expected = list(cur.fetchall())
                            if baseline_rows is None:
                                baseline_rows = expected
                            elif expected != baseline_rows:
                                raise RuntimeError('Query results differ between physical designs.')
                            times = []
                            for _ in range(repetitions):
                                before = time.perf_counter()
                                cur.execute(spec['sql'], params)
                                got = list(cur.fetchall())
                                times.append((time.perf_counter()-before)*1000)
                                if got != expected:
                                    raise RuntimeError('Query results changed during benchmark.')
                            result['designs'].append({'index': design or 'baseline: existing primary/unique/foreign-key indexes',
                                'result_rows': len(expected), 'client_elapsed_ms': times,
                                'median_ms': statistics.median(times), 'explain_json': plan, 'explain_analyze': actual})
                        finally:
                            if design:
                                cur.execute(f'DROP INDEX {index} ON {table}')
                finally:
                    if restore_search_index:
                        cur.execute('CREATE INDEX idx_destinations_country_name ON destinations(country_code,name)')
                        cur.execute('ANALYZE TABLE destinations')
                    conn.commit()
                output['experiments'].append(result)
    finally:
        conn.close()
    folder = ROOT / 'output/benchmarks'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json'
    path.write_text(json.dumps(output, indent=2, default=str))
    return path
