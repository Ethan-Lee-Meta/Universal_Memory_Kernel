import sqlite3
import os

db_path = "db/umk.sqlite3"
if not os.path.exists(db_path):
    print(f"DB not found at {db_path}")
    exit(1)

con = sqlite3.connect(db_path)
cur = con.cursor()

def print_schema(table):
    print(f"--- Schema for {table} ---")
    rows = cur.execute(f"PRAGMA table_info({table})").fetchall()
    for r in rows:
        print(r)

print_schema("changeset")
print_schema("changeset_op")

con.close()
