import sqlite3
import json

conn = sqlite3.connect('hermes.db')
c = conn.cursor()
c.execute("SELECT name FROM sqlite_master WHERE type='table';")
tables = [r[0] for r in c.fetchall()]
print('Tables in hermes.db:', tables)

for t in ['users', 'trading_sessions', 'records', 'brokers']:
    if t in tables:
        c.execute(f'SELECT count(*) FROM {t}')
        cnt = c.fetchone()[0]
        print(f'{t}: {cnt} rows')
        if cnt > 0:
            c.execute(f'SELECT * FROM {t} LIMIT 1')
            row = c.fetchone()
            print(f'Sample {t}: {str(row)[:160]}')
