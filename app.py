from datetime import date, timedelta

import pandas as pd
import streamlit as st


from tripdb.db import rows
from tripdb.planner import create_trip, replace_item
from tripdb.queries import audit, candidates, categories, itinerary, recommend, search_destinations, seasonal_weather



def show_results(data, cols, nums=()):
    df = pd.DataFrame(data, columns=list(cols))
    for c in nums:

        df[c] = pd.to_numeric(df[c]).round(2)
    if 'environment' in df:
        df['environment'] = df['environment'].replace({
            'indoor': 'Indoor', 'outdoor': 'Outdoor', 'unknown': 'Not specified'})
    if 'within_limit' in df:
        df['within_limit'] = df['within_limit'].replace({1: 'Yes', 0: 'No'})
    st.dataframe(df.rename(columns=cols), hide_index=True)


st.set_page_config(page_title='TripDB | Travel planner', page_icon='🌍', layout='wide')
st.title('TripDB')
st.caption('Plan a 1–7 day trip using local attractions and historical seasonal weather.')


try:
    data1 = categories()
except Exception:
    st.error('MySQL is unavailable or the schema is not initialized. Follow the setup steps in README.md, then refresh.')
    st.stop()

data2 = {}
for c in data1:
    data2[c['category_name']] = c['category_id']
with st.sidebar:
    st.header('Trip preferences')
    defaults = []
    for n in ['Museums','Parks']:
        if n in data2:

            defaults.append(n)

    vals = st.multiselect('Interests', list(data2), default=defaults)
    ids = []

    for n in vals:
        ids.append(data2[n])
    start = st.date_input('Start date', date.today()+timedelta(days=14))
    days = st.slider('Trip length (days)', 1, 7, 3)
    limit = st.slider('Maximum activities per day', 1, 8, 3)
    temps = st.slider('Preferred monthly mean temperature (°C)', -20, 45, (10,30))
    rain = st.slider('Preferred maximum mean daily precipitation (mm)', 0.0, 20.0, 3.0, 0.5)

tab1, tab2, tab3 = st.tabs(['Find a destination','Seasonal recommendations','Saved itineraries'])

with tab1:
    with st.form('destination_search'):
        name = st.text_input('City name starts with', 'Los Angeles')
        country = st.text_input('Country code (optional)', 'US', max_chars=2,
                                help='Clear this field to search all countries.')
        submitted = st.form_submit_button('Search destinations')
    if submitted:
        st.session_state['destinations'] = search_destinations(name, country)
    data = st.session_state.get('destinations', [])
    if data:
        d = st.selectbox('Destination', data, format_func=lambda d: f'{d["name"]}, {d["region"]}, {d["country_code"]}')
        num = d['destination_id']
        info = rows('SELECT * FROM destinations WHERE destination_id=%s', (num,))[0]
        st.write(f'Selected destination: **{info["name"]}, {info["region"]}, {info["country_code"]}**')
        weather = seasonal_weather(num,start.month)
        if weather:
            st.write('Historical conditions for the starting month')
            show_results(weather, {
                'avg_temp_c': 'Average temperature (°C)',
                'avg_precipitation_mm': 'Average daily rain (mm)',
                'avg_sunshine_hours': 'Average daily sunshine (hours)',
            }, ('avg_temp_c', 'avg_precipitation_mm', 'avg_sunshine_hours'))
            avg = weather[0]['avg_temp_c']
            if avg is not None and not temps[0] <= float(avg) <= temps[1]:
                st.warning('This destination falls outside your preferred monthly mean temperature range.')
        stuff = candidates(num, ids)
        st.write(f'{len(stuff)} matching attractions')
        if stuff:
            show_results(stuff, {
                'name': 'Attraction', 'categories': 'Interests',
                'environment': 'Estimated setting',
                'distance_km': 'Distance from city center (km)',
                'estimated_visit_minutes': 'Estimated visit (minutes)',
            }, ('distance_km',))
        ready = info['attraction_load_status'] == info['weather_load_status'] == 'complete'
        if not ready:
            st.info('Itinerary planning is unavailable for this destination. Try a destination from Seasonal recommendations.')
        if st.button('Generate and save itinerary', disabled=not ready or not ids):
            try:
                new_id = create_trip(num,start,start+timedelta(days=days-1),limit,ids,*temps,rain)
                st.session_state['last_trip_id'] = new_id
                st.success(f'Saved trip #{new_id}. Open Saved itineraries to review or modify it.')
            except ValueError as exc:
                st.error(str(exc))
    elif submitted:
        st.info('No matching destinations. Try another prefix or country code.')

with tab2:
    st.write('Find destinations covering every selected interest and your seasonal weather preferences.')
    st.caption('Historical averages apply to the starting month.')
    if st.button('Find matching destinations', disabled=not ids):
        result = recommend(ids,start.month,*temps,rain)

        show_results(result, {
            'name': 'Destination', 'country_code': 'Country',
            'attraction_count': 'Matching attractions',
            'avg_temp_c': 'Average temperature (°C)',
            'avg_precipitation_mm': 'Average daily rain (mm)',
        }, ('avg_temp_c', 'avg_precipitation_mm'))
        if not result:
            st.info('No destinations match. Try broadening your preferences.')



with tab3:
    data3 = rows('''SELECT t.*,d.name,d.country_code FROM trips t JOIN destinations d ON t.destination_id=d.destination_id
                    ORDER BY t.trip_id DESC LIMIT 100''')
    if not data3:
        st.info('Generate an itinerary to save your first trip.')
    else:
        trip = st.selectbox('Saved trip', data3, format_func=lambda t: f'Trip {t["trip_id"]} · {t["name"]} · {t["start_date"]}–{t["end_date"]}')
        lst = itinerary(trip['trip_id'])
        show_results(lst, {
            'day_number': 'Day', 'position': 'Stop', 'name': 'Activity',
            'estimated_visit_minutes': 'Estimated visit (minutes)',
            'environment': 'Estimated setting',
        })
        check = audit(trip['trip_id'])
        st.write('Daily activity limits and estimated visit time')
        show_results(check['daily'], {
            'day_number': 'Day', 'activities': 'Activities',
            'total_minutes': 'Estimated visit time (minutes)',
            'within_limit': 'Within daily limit',
        })
        missing = []
        for c in check['missing_categories']:
            missing.append(c['category_name'])
        if missing:
            st.warning('Requested interests not represented: ' + ', '.join(missing))
        days2 = (trip['end_date']-trip['start_date']).days+1
        used = []
        for r in check['daily']:
            if r['day_number'] not in used:
                used.append(r['day_number'])
        if len(used) < days2:
            st.warning('Some days have no activities because matching attractions were exhausted.')
        st.write('Replace an activity')
        indoor = st.checkbox('Show only estimated indoor alternatives')
        opts = candidates(trip['destination_id'], trip_id=trip['trip_id'], indoor=indoor)
        if lst and opts:
            x = st.selectbox('Current activity', lst, format_func=lambda i: f'Day {i["day_number"]}, #{i["position"]}: {i["name"]}')
            y = st.selectbox('Alternative attraction', opts, format_func=lambda a: f'{a["name"]} · {a["distance_km"]} km · {a["environment"]}')
            if st.button('Save replacement'):
                try:
                    replace_item(x['item_id'], y['attraction_id'])
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        else:
            st.info('No unused alternatives match the current replacement filter.')

st.caption('Sources: GeoNames (CC BY), Geoapify / OpenStreetMap contributors, and Open-Meteo / ERA5. See README for attribution links.')
