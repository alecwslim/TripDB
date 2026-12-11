"""Populate the documented sample by stable GeoNames ID; supports safe resume."""
import argparse
import json

import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from tripdb.db import ROOT, rows
from tripdb.ingest import load_attractions, load_weather


def main():

    p = argparse.ArgumentParser()
    p.add_argument('--provider',choices=['weather','attractions','both'],required=True)
    p.add_argument('--force',action='store_true')
    p.add_argument('--max-pages',type=int,default=10)
    p.add_argument('--page-size',type=int,default=100)
    args = p.parse_args()

    n = 0
    for x in json.loads((ROOT/'data/benchmark_destinations.json').read_text()):
        try:
            data = rows('SELECT destination_id FROM destinations WHERE geonames_id=%s',(x['geonames_id'],))
            if not data:
                raise ValueError('City absent from imported catalog')
            num = data[0]['destination_id']
            if args.provider in ('weather','both'):
                print(x['name'],'weather',load_weather(num,args.force),flush=True)
            if args.provider in ('attractions','both'):
                n2 = load_attractions(num,args.force,args.max_pages,args.page_size)
                s = rows('SELECT attraction_load_status AS status FROM destinations WHERE destination_id=%s',(num,))[0]['status']
                print(x['name'],'attractions',n2,s,flush=True)
        except Exception as e:
            n += 1
            print(x['name'],type(e).__name__,str(e),flush=True)
    if n:
        p.exit(1,f'{n} destination(s) failed. Correct the cause and rerun to resume.\n')


if __name__ == '__main__':
    main()
