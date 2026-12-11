import argparse
import json
from pathlib import Path


from .db import initialize, rows
from .ingest import load_attractions, load_catalog, load_weather, seed_categories
from .queries import search_destinations



def main():
    p = argparse.ArgumentParser(description='TripDB ingestion and database tools')
    cmds = p.add_subparsers(dest='command', required=True)
    cmds.add_parser('init')
    c = cmds.add_parser('catalog')
    c.add_argument('--zip', type=Path)
    s = cmds.add_parser('search')
    s.add_argument('name', nargs='?', default='')
    s.add_argument('--country', default='')
    l = cmds.add_parser('collect')
    l.add_argument('destination_ids', type=int, nargs='+')
    l.add_argument('--provider', choices=['weather','attractions','both'], default='both')
    l.add_argument('--force', action='store_true')
    l.add_argument('--max-pages', type=int, default=10)
    l.add_argument('--page-size', type=int, default=100)
    cmds.add_parser('status')
    b = cmds.add_parser('benchmark')
    b.add_argument('--repetitions', type=int, default=7)
    a = p.parse_args()
    try:
        if a.command == 'init':
            initialize()
            seed_categories()
            print('Schema and categories initialized.')
        elif a.command == 'catalog':
            print(f'Loaded {load_catalog(a.zip)} GeoNames destinations.')
        elif a.command == 'search':
            print(json.dumps(search_destinations(a.name, a.country), default=str, indent=2))
        elif a.command == 'collect':
            for num in a.destination_ids:
                if a.provider in ('weather','both'):
                    print(f'{num}: {load_weather(num,a.force)} weather rows loaded.')
                if a.provider in ('attractions','both'):
                    print(f'{num}: {load_attractions(num,a.force,a.max_pages,a.page_size)} attractions loaded.')
        elif a.command == 'status':
            for t in ['destinations','attractions','contains','weather_daily','trips','itinerary_items']:
                print(t, rows(f'SELECT COUNT(*) AS n FROM {t}')[0]['n'])
        else:
            from .benchmark import run_benchmarks
            print(run_benchmarks(a.repetitions))
    except Exception as e:
        # HTTP exceptions are sanitized by ingest.fetch; SQL errors omit passwords.
        p.exit(1, f'{type(e).__name__}: {e}\n')


if __name__ == '__main__':
    main()
