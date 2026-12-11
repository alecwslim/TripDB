import io
import json
import os

import time
import zipfile
from datetime import date

from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


from .db import ROOT, connect, load_env, rows
from .providers import API_CATEGORIES, CATEGORY_RULES, WEATHER_FIELDS, classify, distance_km, parse_cities, parse_weather


def fetch(url, params=None):
    """Bounded retry; do not expose provider URLs containing credentials."""
    if params:
        url += '?' + urlencode(params)
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={'User-Agent': 'DSCI551-TripDB/0.1'}), timeout=90) as response:
                return response.read()
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise RuntimeError(f'Provider returned HTTP {exc.code}; collection can be retried.') from None
            delay = min(30, max(1, int(exc.headers.get('Retry-After', '2')))) if exc.headers.get('Retry-After', '2').isdigit() else 2
            time.sleep(delay * (attempt + 1))
        except (URLError, TimeoutError):
            if attempt == 2:
                raise RuntimeError('Provider connection failed after three attempts.') from None
            time.sleep(2 ** attempt)


def seed_categories():
    # Only insert categories that are missing from the lookup table.
    existing = {r['category_name'] for r in rows('SELECT category_name FROM categories')}
    missing = [(name,) for name in CATEGORY_RULES if name not in existing]
    if not missing:

        return
    with connect() as conn, conn.cursor() as cur:
        cur.executemany('INSERT INTO categories(category_name) VALUES (%s)',
                        missing)

        conn.commit()


def collection_status(destination_id, field, status):
    """Track only the readiness needed by recommendations and trip generation."""
    if field not in ('attraction', 'weather'):
        raise ValueError('Unknown collection type')
    with connect() as conn, conn.cursor() as cur:
        cur.execute(f'UPDATE destinations SET {field}_load_status=%s WHERE destination_id=%s',
                    (status, destination_id))
        if status == 'complete':
            timestamp = 'attractions_loaded_at' if field == 'attraction' else 'weather_loaded_at'
            cur.execute(f'UPDATE destinations SET {timestamp}=UTC_TIMESTAMP() WHERE destination_id=%s',
                        (destination_id,))
        conn.commit()


def load_catalog(path=None):
    content = path.read_bytes() if path else fetch('https://download.geonames.org/export/dump/cities15000.zip')
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        records = parse_cities(archive.read('cities15000.txt').decode('utf-8'))
    with connect() as conn, conn.cursor() as cur:
        cur.execute('SELECT geonames_id FROM destinations')
        existing_ids = {row['geonames_id'] for row in cur.fetchall()}
        inserts, updates = [], []
        for record in records:
            if record[0] in existing_ids:

                updates.append(record[1:] + (record[0],))
            else:
                inserts.append(record)
        if inserts:
            cur.executemany("""INSERT INTO destinations(geonames_id,name,region,country_code,latitude,longitude,population,timezone)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", inserts)
        if updates:
            cur.executemany("""UPDATE destinations SET name=%s,region=%s,country_code=%s,
                latitude=%s,longitude=%s,population=%s,timezone=%s WHERE geonames_id=%s""", updates)
        conn.commit()
    seed_categories()
    return len(records)



def destination(destination_id):
    result = rows('SELECT * FROM destinations WHERE destination_id=%s', (destination_id,))
    if not result:
        raise ValueError('Unknown destination')
    return result[0]


def add_features(content, places):
    features = json.loads(content)['features']
    for feature in features:
        properties = feature['properties']
        places[properties['place_id']] = properties
    return len(features)


def load_weather(destination_id, force=False):

    dest = destination(destination_id)
    if dest['weather_load_status'] == 'complete' and not force:
        return 0
    collection_status(destination_id, 'weather', 'loading')
    try:
        records = []

        for year in range(2021, 2026):
            start, end = date(year, 1, 1), date(year, 12, 31)
            content = fetch('https://archive-api.open-meteo.com/v1/archive', {
                'latitude': dest['latitude'], 'longitude': dest['longitude'],
                'start_date': start.isoformat(), 'end_date': end.isoformat(),
                'daily': ','.join(WEATHER_FIELDS), 'timezone': dest['timezone'],
                'models': 'era5', 'temperature_unit': 'celsius', 'precipitation_unit': 'mm',
            })


            records.extend((destination_id, *r) for r in parse_weather(json.loads(content), start, end))
        # Validate all five years before replacing the destination's weather.
        with connect() as conn, conn.cursor() as cur:
            cur.execute('DELETE FROM weather_daily WHERE destination_id=%s', (destination_id,))
            cur.executemany('INSERT INTO weather_daily VALUES (%s,%s,%s,%s,%s,%s)', records)
            conn.commit()
    except BaseException:
        collection_status(destination_id, 'weather', 'failed')
        raise
    collection_status(destination_id, 'weather', 'complete')
    return len(records)



def load_attractions(destination_id, force=False, max_pages=10, page_size=100):
    if max_pages < 1:
        raise ValueError('max_pages must be positive')
    if not 1 <= page_size <= 500:
        raise ValueError('page_size must be between 1 and 500')
    load_env()
    key = os.getenv('GEOAPIFY_API_KEY')
    if not key:
        raise ValueError('Set GEOAPIFY_API_KEY in .env to collect attractions.')
    dest = destination(destination_id)
    if not force and dest['attraction_load_status'] == 'complete':
        return 0

    seed_categories()
    collection_status(destination_id, 'attraction', 'loading')
    try:


        places, complete = {}, True
        # A separate entertainment pass avoids observed omissions of museums in
        # broad multi-category responses.
        category_queries = [API_CATEGORIES, 'entertainment']
        for category_query in category_queries:

            exhausted = False
            # Live entertainment searches returned empty for limit=500 despite
            # matching results at limit=100. Keep that pass at the verified size,
            # preserving the same overall per-pass record budget.
            query_page_size = min(page_size, 100) if category_query == 'entertainment' else page_size
            query_max_pages = (max_pages * page_size + query_page_size - 1) // query_page_size

            for page in range(query_max_pages):
                content = fetch('https://api.geoapify.com/v2/places', {
                    'categories': category_query,
                    'filter': f'circle:{dest["longitude"]},{dest["latitude"]},25000',
                    'bias': f'proximity:{dest["longitude"]},{dest["latitude"]}',
                    'limit': query_page_size, 'offset': page*query_page_size, 'apiKey': key,
                })
                if add_features(content, places) < query_page_size:

                    exhausted = True
                    break
                time.sleep(0.5)


            complete = complete and exhausted
        with connect() as conn, conn.cursor() as cur:
            cats = {c['category_name']: c['category_id'] for c in rows('SELECT * FROM categories')}
            if complete:
                cur.execute('DELETE FROM contains WHERE destination_id=%s', (destination_id,))
            for source_id, p in places.items():
                interests, environment, minutes = classify(p.get('categories', []))
                values = (str(p.get('name') or p.get('formatted') or 'Unnamed place')[:255],
                          p['lat'], p['lon'],
                          str(p['formatted'])[:500] if p.get('formatted') is not None else None,
                          environment, minutes)
                cur.execute('SELECT attraction_id FROM attractions WHERE source_place_id=%s', (source_id,))
                existing = cur.fetchone()
                if existing:
                    attraction_id = existing['attraction_id']
                    cur.execute('''UPDATE attractions SET name=%s,latitude=%s,longitude=%s,
                        address=%s,environment=%s,estimated_visit_minutes=%s WHERE attraction_id=%s''',
                                values + (attraction_id,))
                else:
                    cur.execute('''INSERT INTO attractions(source_place_id,name,latitude,longitude,address,environment,estimated_visit_minutes)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)''', (source_id,) + values)
                    attraction_id = cur.lastrowid
                cur.execute('DELETE FROM classified_as WHERE attraction_id=%s', (attraction_id,))
                for name in interests:
                    cur.execute('INSERT INTO classified_as VALUES (%s,%s)', (attraction_id, cats[name]))
                distance = distance_km(dest['latitude'], dest['longitude'], p['lat'], p['lon'])
                cur.execute('SELECT attraction_id FROM contains WHERE destination_id=%s AND attraction_id=%s',
                            (destination_id, attraction_id))
                if cur.fetchone():
                    cur.execute('UPDATE contains SET distance_km=%s WHERE destination_id=%s AND attraction_id=%s',
                                (distance, destination_id, attraction_id))
                else:
                    cur.execute('INSERT INTO contains VALUES (%s,%s,%s)',
                                (destination_id, attraction_id, distance))
            conn.commit()
    except BaseException:
        collection_status(destination_id, 'attraction', 'failed')
        raise
    collection_status(destination_id, 'attraction', 'complete' if complete else 'partial')
    return len(places)
