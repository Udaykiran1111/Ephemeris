import psycopg2

try:
    conn = psycopg2.connect('postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris')
    cur = conn.cursor()
    cur.execute('SELECT object_type, COUNT(*) FROM entities GROUP BY object_type;')
    rows = cur.fetchall()
    print('DB Entity Counts:')
    for row in rows:
        print(f'  {row[0]}: {row[1]}')
    cur.close()
    conn.close()
except Exception as e:
    print('DB Connection error:', e)
