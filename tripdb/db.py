import os
from pathlib import Path

import pymysql

from pymysql.cursors import DictCursor

ROOT = Path(__file__).resolve().parents[1]


def load_env():
    p = ROOT / '.env'
    if p.exists():
        for s in p.read_text().splitlines():
            if s.strip() and not s.lstrip().startswith('#') and '=' in s:
                k, v = s.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))




def connect(database=True):
    load_env()
    options = dict(host=os.getenv('MYSQL_HOST', '127.0.0.1'),
                  port=int(os.getenv('MYSQL_PORT', '3307')),
                  user=os.getenv('MYSQL_USER', 'tripdb'),
                  password=os.getenv('MYSQL_PASSWORD', ''),
                  charset='utf8mb4', cursorclass=DictCursor, autocommit=False,
                  connect_timeout=10, init_command="SET time_zone = '+00:00'")
    if database:
        options['database'] = os.getenv('MYSQL_DATABASE', 'tripdb')
    if os.getenv('MYSQL_UNIX_SOCKET'):
        options['unix_socket'] = os.environ['MYSQL_UNIX_SOCKET']
    return pymysql.connect(**options)


def rows(sql, params=()):

    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())




def initialize():
    # The database itself is provisioned by a database administrator.
    with connect() as conn, conn.cursor() as cur:
        for statement in (ROOT / 'sql/schema.sql').read_text().split(';'):
            if statement.strip():
                cur.execute(statement)
        # CREATE TABLE IF NOT EXISTS does not upgrade an already populated schema.
        cur.execute("SHOW INDEX FROM destinations WHERE Key_name='idx_destinations_country_name'")
        if not cur.fetchone():
            cur.execute('CREATE INDEX idx_destinations_country_name ON destinations(country_code,name)')
        conn.commit()
