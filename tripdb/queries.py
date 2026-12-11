"""Application questions expressed as parameterized MySQL queries."""
from .db import rows


def destination_search_query(name='', country='', limit=100):
    # Shared by the app and the index experiment, including literal-prefix escaping.
    escaped = name.replace('!', '!!').replace('%', '!%').replace('_', '!_')
    sql = "SELECT * FROM destinations WHERE name LIKE %s ESCAPE '!'"
    params = [escaped + '%']
    if country:
        sql += ' AND country_code=%s'
        params.append(country.upper())
    return sql + ' ORDER BY name,destination_id LIMIT %s', (*params, limit)


def search_destinations(name='', country='', limit=100):
    sql, params = destination_search_query(name, country, limit)


    return rows(sql, params)


def categories():
    return rows('SELECT * FROM categories ORDER BY category_name')



def add_category_names(activities):
    # Fetch category memberships with a join, then format the names for display.
    if not activities:
        return activities
    ids = [activity['attraction_id'] for activity in activities]
    placeholders = ','.join(['%s'] * len(ids))
    memberships = rows(f'''SELECT ac.attraction_id,c.category_name
        FROM classified_as ac JOIN categories c ON ac.category_id=c.category_id
        WHERE ac.attraction_id IN ({placeholders})
        ORDER BY c.category_name''', ids)
    names = {}
    for membership in memberships:
        attraction_id = membership['attraction_id']
        if attraction_id not in names:
            names[attraction_id] = []
        names[attraction_id].append(membership['category_name'])
    for activity in activities:
        category_names = names.get(activity['attraction_id'], [])
        activity['categories'] = ', '.join(category_names) if category_names else None
    return activities


def candidates(destination_id, category_ids=(), indoor=False, trip_id=None):
    # EXISTS filters membership without multiplying attraction rows.
    sql = '''SELECT a.*,da.distance_km
        FROM contains da JOIN attractions a ON da.attraction_id=a.attraction_id
        WHERE da.destination_id=%s'''
    params = [destination_id]
    if category_ids:
        sql += ' AND EXISTS (SELECT 1 FROM classified_as ac WHERE ac.attraction_id=a.attraction_id AND ac.category_id IN (' + ','.join(['%s']*len(category_ids)) + '))'
        params.extend(category_ids)
    if indoor:
        sql += " AND a.environment='indoor'"
    if trip_id is not None:
        sql += " AND NOT EXISTS (SELECT 1 FROM itinerary_items i WHERE i.trip_id=%s AND i.attraction_id=a.attraction_id AND i.role='primary')"
        params.append(trip_id)
    activities = rows(sql + ' ORDER BY da.distance_km,a.attraction_id', params)
    return add_category_names(activities)


def seasonal_weather(destination_id, month):
    return rows('''SELECT MONTH(observation_date) AS month,COUNT(*) AS days,
        COUNT(temp_max_c) AS temperature_days,COUNT(precipitation_mm) AS precipitation_days,
        AVG((temp_max_c+temp_min_c)/2) AS avg_temp_c,
        AVG(precipitation_mm) AS avg_precipitation_mm,
        AVG(sunshine_seconds)/3600 AS avg_sunshine_hours
        FROM weather_daily WHERE destination_id=%s AND MONTH(observation_date)=%s
        GROUP BY MONTH(observation_date)''', (destination_id, month))


def recommend(category_ids, month, temp_min, temp_max, rain_max):
    if not category_ids:
        raise ValueError('Choose at least one interest for destination recommendations.')
    placeholders = ','.join(['%s']*len(category_ids))
    return rows(f'''WITH coverage AS (
        SELECT da.destination_id,COUNT(DISTINCT ac.category_id) AS category_count,
               COUNT(DISTINCT da.attraction_id) AS attraction_count
        FROM contains da JOIN classified_as ac ON da.attraction_id=ac.attraction_id
        WHERE ac.category_id IN ({placeholders}) GROUP BY da.destination_id
        HAVING COUNT(DISTINCT ac.category_id)=%s
    ), climate AS (
        SELECT destination_id,AVG((temp_max_c+temp_min_c)/2) AS avg_temp_c,
               AVG(precipitation_mm) AS avg_precipitation_mm
        FROM weather_daily WHERE MONTH(observation_date)=%s GROUP BY destination_id
        HAVING COUNT(temp_max_c)=COUNT(*) AND COUNT(temp_min_c)=COUNT(*)
               AND COUNT(precipitation_mm)=COUNT(*)
    ) SELECT d.destination_id,d.name,d.country_code,c.attraction_count,w.avg_temp_c,w.avg_precipitation_mm
      FROM destinations d JOIN coverage c ON d.destination_id=c.destination_id
      JOIN climate w ON d.destination_id=w.destination_id
      WHERE d.attraction_load_status='complete' AND d.weather_load_status='complete'
        AND w.avg_temp_c BETWEEN %s AND %s AND w.avg_precipitation_mm<=%s
      ORDER BY c.attraction_count DESC,d.destination_id LIMIT 100''',
                (*category_ids, len(set(category_ids)), month, temp_min, temp_max, rain_max))



def itinerary(trip_id):
    activities = rows('''SELECT i.*,a.name,a.environment,da.distance_km
        FROM itinerary_items i JOIN attractions a ON i.attraction_id=a.attraction_id
        JOIN trips t ON i.trip_id=t.trip_id
        LEFT JOIN contains da ON da.destination_id=t.destination_id AND da.attraction_id=i.attraction_id
        WHERE i.trip_id=%s ORDER BY i.day_number,i.position''', (trip_id,))
    return add_category_names(activities)



def audit(trip_id):
    daily = rows('''SELECT i.day_number,COUNT(*) AS activities,SUM(i.estimated_visit_minutes) AS total_minutes,
        COUNT(*)<=t.max_activities_per_day AS within_limit
        FROM itinerary_items i JOIN trips t ON i.trip_id=t.trip_id
        WHERE i.trip_id=%s AND i.role='primary'
        GROUP BY i.day_number,t.max_activities_per_day ORDER BY i.day_number''', (trip_id,))
    missing = rows('''SELECT c.category_name FROM prefers tc JOIN categories c ON tc.category_id=c.category_id
        WHERE tc.trip_id=%s AND NOT EXISTS (
            SELECT 1 FROM itinerary_items i JOIN classified_as ac ON i.attraction_id=ac.attraction_id
            WHERE i.trip_id=tc.trip_id AND i.role='primary' AND ac.category_id=tc.category_id)
        ORDER BY c.category_name''', (trip_id,))
    return {'daily': daily, 'missing_categories': missing}
