"""Создание отдельной учебной БД. Непустую БД не изменяет."""
import argparse
from pathlib import Path
import psycopg
from psycopg import sql
p=argparse.ArgumentParser();p.add_argument('--database',default='pc_shop_lab4');args=p.parse_args()
if args.database not in ('pc_shop_lab4','pc_shop_lab4_test'):p.error('Разрешены только pc_shop_lab4 и pc_shop_lab4_test')
with psycopg.connect(dbname='postgres',autocommit=True) as db:
    if not db.execute('SELECT 1 FROM pg_database WHERE datname=%s',(args.database,)).fetchone():
        db.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(args.database)))
with psycopg.connect(dbname=args.database,autocommit=True) as db:
    if db.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' LIMIT 1").fetchone():
        raise SystemExit('В БД уже есть таблицы. Данные не изменены.')
    db.execute((Path(__file__).parent/'sql/01_schema_seed.sql').read_text())
print('Готово:',args.database)
