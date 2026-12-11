"""Provider parsing and documented, deliberately conservative derived fields."""
import csv
import io

import math
from datetime import date

# Query only these supported categories. Provider category arrays are mapped to
# stable application interests; unmapped attractions are still usable without a filter.
CATEGORY_RULES = {
    'Museums': ('entertainment.museum',),
    'Arts': ('entertainment.culture',),
    'Parks': ('leisure.park', 'natural'),
    'Sights': ('tourism.sights',),
    'Attractions': ('tourism.attraction',),
    'Entertainment': ('entertainment',),
}
API_CATEGORIES = 'entertainment,tourism,leisure.park,natural'
WEATHER_FIELDS = ('temperature_2m_max', 'temperature_2m_min',
                  'precipitation_sum', 'sunshine_duration')


def category_matches(value, prefix):
    return value == prefix or value.startswith(prefix + '.')


def classify(categories):
    interests = []


    for name, prefixes in CATEGORY_RULES.items():
        if has_category(categories, prefixes):
            interests.append(name)

    indoor = has_category(categories, ['entertainment.museum',
        'entertainment.culture.theatre', 'entertainment.cinema'])
    outdoor = has_category(categories, ['leisure.park', 'natural',
        'tourism.attraction.viewpoint'])
    if indoor and not outdoor:
        environment = 'indoor'
    elif outdoor and not indoor:
        environment = 'outdoor'
    else:
        environment = 'unknown'

    if 'Museums' in interests:
        minutes = 120
    elif 'Parks' in interests:
        minutes = 90
    else:
        minutes = 60

    return interests, environment, minutes


def has_category(categories, prefixes):
    for category in categories:

        for prefix in prefixes:
            if category_matches(category, prefix):
                return True

    return False


def distance_km(lat1, lon1, lat2, lon2):
    a, b = math.radians(float(lat1)), math.radians(float(lat2))


    dlat, dlon = b-a, math.radians(float(lon2)-float(lon1))
    h = math.sin(dlat/2)**2 + math.cos(a)*math.cos(b)*math.sin(dlon/2)**2
    return round(6371.0088 * 2 * math.asin(math.sqrt(min(1, h))), 3)



def parse_cities(text):
    records = []
    for fields in csv.reader(io.StringIO(text), delimiter='\t'):
        if not fields:
            continue
        if len(fields) != 19:
            raise ValueError('GeoNames row must contain 19 tab-delimited fields')
        record = (int(fields[0]), fields[1], fields[10], fields[8],
                  float(fields[4]), float(fields[5]), int(fields[14]), fields[17])
        records.append(record)


    return records


def parse_weather(payload, start, end):
    daily = payload['daily']
    dates = daily['time']
    fields = []
    for key in WEATHER_FIELDS:

        fields.append(daily[key])
    expected = (end-start).days + 1
    if len(dates) != expected or any(len(x) != expected for x in fields):
        raise ValueError('Incomplete daily weather response')
    parsed = []
    for value in dates:


        parsed.append(date.fromisoformat(value))
    if len(set(parsed)) != expected or min(parsed) != start or max(parsed) != end:
        raise ValueError('Unexpected daily weather date coverage')
    records = []
    for i in range(len(parsed)):
        sunshine = fields[3][i]

        if sunshine is not None:
            sunshine = round(sunshine)
        records.append((parsed[i], fields[0][i], fields[1][i], fields[2][i], sunshine))

    return records
