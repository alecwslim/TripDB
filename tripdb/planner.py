from datetime import timedelta

from .db import rows, connect
from .queries import candidates, seasonal_weather



def validate_dates(start, end, max_activities):
    days = (end-start).days+1
    if not 1 <= days <= 7:
        raise ValueError('A trip must be between 1 and 7 days.')
    if not 1 <= max_activities <= 8:
        raise ValueError('Choose between 1 and 8 activities per day.')
    return days


def choose_activities(options, days, max_activities, preferred_names, wet_days):
    """Greedy category coverage, then distance; each place appears at most once.

    Unknown environments never qualify as weather-safe indoor substitutes.
    Slots may remain empty rather than inventing eligible attractions.
    """
    remaining = list(options)
    output = []
    uncovered = []

    for name in preferred_names:
        if name not in uncovered:
            uncovered.append(name)

    for day in range(1, days+1):
        for position in range(1, max_activities+1):
            best_activity = None

            best_score = None
            for activity in remaining:
                activity_categories = (activity.get('categories') or '').split(', ')
                new_interests = 0
                for name in uncovered:
                    if name in activity_categories:

                        new_interests += 1
                indoor_priority = 1
                if day not in wet_days or activity['environment'] == 'indoor':
                    indoor_priority = 0
                score = (-new_interests, indoor_priority,
                         float(activity['distance_km']), activity['attraction_id'])
                if best_score is None or score < best_score:

                    best_activity = activity
                    best_score = score
            if best_activity is None:


                break
            item = best_activity
            remaining.remove(item)
            for name in (item.get('categories') or '').split(', '):
                if name in uncovered:
                    uncovered.remove(name)
            reason = 'Matches selected interests; ranked by category coverage and distance from destination.'
            if day in wet_days:
                reason += ' Historical month is wet; indoor options preferred.'
            output.append((day, position, item, reason))
    return output


def create_trip(destination_id, start, end, max_activities, category_ids,
                temp_min=None, temp_max=None, rain_max=3.0):


    days = validate_dates(start, end, max_activities)
    if not category_ids:
        raise ValueError('Choose at least one interest.')
    if temp_min is not None and temp_max is not None and temp_min > temp_max:
        raise ValueError('Minimum temperature cannot exceed maximum temperature.')
    dest = rows('SELECT * FROM destinations WHERE destination_id=%s', (destination_id,))
    if not dest or dest[0]['attraction_load_status'] != 'complete' or dest[0]['weather_load_status'] != 'complete':
        raise ValueError('Collect complete attraction and weather data before generating a trip.')
    names = {c['category_id']: c['category_name'] for c in rows('SELECT * FROM categories')}
    if not set(category_ids) <= names.keys():
        raise ValueError('Unknown interest')
    options = candidates(destination_id, category_ids)


    if not options:
        raise ValueError('No attractions match the selected interests.')
    wet_days = set()

    for day in range(1, days+1):
        weather = seasonal_weather(destination_id, (start+timedelta(days=day-1)).month)
        if weather and weather[0]['avg_precipitation_mm'] is not None and rain_max is not None:
            if float(weather[0]['avg_precipitation_mm']) > rain_max:
                wet_days.add(day)
    selected = choose_activities(options, days, max_activities, [names[x] for x in category_ids], wet_days)

    with connect() as conn, conn.cursor() as cur:
        cur.execute('''INSERT INTO trips(destination_id,start_date,end_date,max_activities_per_day,
            preferred_temp_min_c,preferred_temp_max_c,max_avg_precipitation_mm) VALUES (%s,%s,%s,%s,%s,%s,%s)''',
                    (destination_id,start,end,max_activities,temp_min,temp_max,rain_max))
        trip_id = cur.lastrowid
        cur.executemany('INSERT INTO prefers VALUES (%s,%s)', [(trip_id,c) for c in set(category_ids)])
        cur.executemany('''INSERT INTO itinerary_items(trip_id,attraction_id,day_number,position,
            estimated_visit_minutes,selection_reason) VALUES (%s,%s,%s,%s,%s,%s)''',
                        [(trip_id,a['attraction_id'],day,pos,a['estimated_visit_minutes'],reason)
                         for day,pos,a,reason in selected])
        conn.commit()

    return trip_id


def replace_item(item_id, attraction_id):
    with connect() as conn, conn.cursor() as cur:
        cur.execute('''SELECT i.*,t.destination_id FROM itinerary_items i JOIN trips t ON i.trip_id=t.trip_id
                       WHERE i.item_id=%s''', (item_id,))
        item = cur.fetchone()
        if not item:
            raise ValueError('Unknown itinerary item')
        cur.execute('''SELECT a.* FROM attractions a JOIN contains da ON a.attraction_id=da.attraction_id
                       WHERE da.destination_id=%s AND a.attraction_id=%s''', (item['destination_id'],attraction_id))
        attraction = cur.fetchone()


        if not attraction:
            raise ValueError('Replacement must belong to the trip destination.')
        cur.execute("SELECT item_id FROM itinerary_items WHERE trip_id=%s AND attraction_id=%s AND role='primary' AND item_id<>%s",
                    (item['trip_id'],attraction_id,item_id))
        if cur.fetchone():
            raise ValueError('This attraction is already a primary activity.')
        cur.execute('''UPDATE itinerary_items SET attraction_id=%s,estimated_visit_minutes=%s,
                       selection_reason=%s WHERE item_id=%s''',
                    (attraction_id,attraction['estimated_visit_minutes'],'User-selected replacement from the destination attraction catalog.',item_id))
        conn.commit()
