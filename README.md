# TripDB

TripDB is a travel planner application developed in Streamlit for DSCI 551 with MySQL as its backend database. Users can search for destinations, receive recommendations based on interests and historic weather, and build, store and replace activities in their travel itinerary.

This guide explains how to run a fresh clone of the project on your machine. A populated SQL snapshot of the database is included, so you can try out the app without getting an API key or collecting data.

## Prerequisites

Install:

- **Git** to clone the repository.
- **Python 3.11 or newer**, with `pip` and `venv`. See the [Python downloads](https://www.python.org/downloads/) and [Streamlit installation guide](https://docs.streamlit.io/get-started/installation/command-line).
- **MySQL Server 8.0.18 or newer** and the **MySQL command-line client**. Install and start the server using the [MySQL installation instructions](https://dev.mysql.com/doc/refman/8.4/en/installing.html) for your operating system. MySQL Workbench is optional for inspecting tables and running the experiment SQL.

Before starting, check that you can run Git, Python, and the MySQL client from your terminal. The Python launcher is usually `py` on Windows; use `python3` on macOS or Linux.

## 1. Create a Python environment

**macOS / Linux:**

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

**Windows (Command Prompt):**

```bat
py -3 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
copy .env.example .env
```

Keep the virtual environment active whenever you run the Python commands below. Install from `requirements.txt`. The separate `requirements-lock.txt` file records the package versions from the original verified environment.

## 2. Create the MySQL database and account

Start MySQL Server, then connect with an administrator account. On a typical installation, use:

```sh
mysql -u root -p
```

Enter the password for your MySQL administrator account when prompted. Some Linux installations use `sudo mysql` for the first administrator login instead.

Run the following SQL. Replace `choose_a_password` with a password of your choice, and use the same password in step 3:

```sql
CREATE DATABASE tripdb CHARACTER SET utf8mb4;
CREATE USER 'tripdb'@'127.0.0.1' IDENTIFIED BY 'choose_a_password';
GRANT ALL PRIVILEGES ON tripdb.* TO 'tripdb'@'127.0.0.1';
EXIT;
```

This setup uses a new database named `tripdb`. If you already have a database with that name, pick a different one and use it in both the SQL and `.env`. The account needs database-wide privileges to initialize the tables, import the snapshot, save changes from the app, and run the index experiments.

## 3. Configure the connection

Open the `.env` file created in step 1 and set:

```dotenv
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=tripdb
MYSQL_USER=tripdb
MYSQL_PASSWORD=choose_a_password
GEOAPIFY_API_KEY=
```

Use the actual port configured for your MySQL installation if it differs from `3306`. Leave `MYSQL_UNIX_SOCKET` unset for this TCP connection. Keep `.env` private; it is excluded by `.gitignore`.

You do not need an API key to use the included data. Add `GEOAPIFY_API_KEY` only when collecting fresh attraction data. Settings already exported in your terminal override `.env`. If old `MYSQL_*` settings point to another database, clear them or open a new terminal.

## 4. Import the included data

Use the new, empty database for this import because the snapshot recreates the project tables. Run the command below and enter the `tripdb` account password you chose in step 2:

```sh
mysql --host=127.0.0.1 --port=3306 --user=tripdb --password --default-character-set=utf8mb4 tripdb
```

At the `mysql>` prompt, run:

```sql
SOURCE data/tripdb_snapshot.sql;
EXIT;
```

`SOURCE` works from the MySQL client on Windows, macOS, and Linux. Start the client from the repository root so the relative file path resolves. Match the command's host, port, user, and database to your `.env` if you changed them.

Back in your terminal, initialize and check the database:

```sh
python -m tripdb init
python -m tripdb status
```

The snapshot contains 9 tables with destinations, attractions, weather and sample saved trips already loaded. In the status output look for **34,247 destinations**, **33,345 attractions**, and **40,172 weather records**. No database users or API credentials are included in the snapshot.

## 5. Start the app

With the virtual environment active and MySQL running:

```sh
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Open [TripDB](http://127.0.0.1:8501) in your browser. Keep this terminal running while you use the app. Press `Ctrl+C` in the terminal when you want to stop it.

## Data acquisition

The included snapshot has the data needed to run the app and experiments. To collect data directly from the providers, run:

```sh
python -m tripdb init
python -m tripdb catalog
python scripts/collect_sample.py --provider weather
python scripts/collect_sample.py --provider attractions
```

Geoapify collection requires `GEOAPIFY_API_KEY` in `.env`. GeoNames and historical Open-Meteo collection do not require a key. GeoNames loads its cities15000 ZIP; the loader also accepts a supplied ZIP with `catalog --zip PATH`.

For another destination:

```sh
python -m tripdb search 'Los Angeles' --country US
python -m tripdb collect DESTINATION_ID --provider weather
python -m tripdb collect DESTINATION_ID --provider attractions
python -m tripdb status
```

Use the local `destination_id` returned by search. Completed collections are reused; add `--force` to refresh. Attraction requests search within 25 km in a broad-category pass and a separate entertainment pass. The entertainment pass uses at most 100 results per page. `--max-pages` and `--page-size` bound collection. A capped result remains partial rather than being treated as complete.

The parsed responses from provider sources are directly stored in MySQL. Stable source IDs prevent attractions from being duplicated, and they maintain the relationship attractions have with cities across multiple loads. Weather is available from 2021-2025, and missing weather data is stored as NULL. Before replacing weather data in a transaction, the weather data loader validates all 5 years. Write failure triggers transaction roll-backs. Trip generation and recommendations require complete collections.

## Demonstration

```sh
python scripts/present_demo.py overview
python scripts/present_demo.py pipeline
python scripts/present_demo.py schema
python scripts/present_demo.py queries
```

The `pipeline` command walks through the loaders and shows a normalized record already stored in the database. To demonstrate an actual data load, use the catalog and collect commands above while connected to the source services.

For `sql/presentation.sql`, connect MySQL Workbench to the same host, port, user, and database configured in your `.env`. With the setup above, use Standard TCP/IP, host `127.0.0.1`, port `3306`, user `tripdb`, and default schema `tripdb`. Run `USE tripdb;` and execute one labeled example at a time.

## Data and application limits

The database consists of 34,247 cities, 33,345 attractions, 33,345 destination-attraction links, six categories, 39,039 category memberships and 40,172 weather records. 22 destinations have complete weather data, and attraction collections have been completed for 21. There are many more cities listed in the catalog than the app has detailed planning data for.

The travel queries consider interest categories, approximate settings, visit duration, and distance from city center. Museum visits default to 120 minutes, parks to 90 minutes, and other sights to 60 minutes. Indoor/outdoor settings are left unknown if rules are conflicting or missing support. The travel planner schedules uncovered interests first, then indoor sights during historically rainy months, and finally shorter distances. Some activities might be left unfilled, if there are no more options left. Weather data describes past seasonal conditions, not future forecasts. Road-route optimization, verified opening hours, booking, and multiuser accounts are out of the project’s scope. NoSQL is optional for this solo project and was not implemented.

## Project files

| Location | Purpose |
|---|---|
| `app.py` | Streamlit interface |
| `tripdb/` | Provider parsing, loading, SQL queries, itinerary planner, and index experiments |
| `sql/schema.sql` | Nine-table schema, keys, and constraints |
| `sql/presentation.sql` | Workbench queries and before/after index demonstrations |
| `data/tripdb_snapshot.sql` | Current schema and imported data for restoration |
| `data/benchmark_destinations.json` | Definition of the original 20-city collection sample |
| `output/benchmarks/` | Saved measurements and execution plans |
| `scripts/collect_sample.py` | Collect the documented city sample |
| `scripts/present_demo.py` | Database overview, query examples, and experiments |
| `docs/ER_DIAGRAM.png` | ER diagram |

## Attribution

- [GeoNames](https://www.geonames.org/export/) and [download layout](https://download.geonames.org/export/dump/), CC BY.
- [Geoapify Places](https://apidocs.geoapify.com/docs/places/) and [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
- [Open-Meteo Historical Weather](https://open-meteo.com/en/docs/historical-weather-api) and [Copernicus ERA5](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels).
