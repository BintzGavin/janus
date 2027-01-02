"""Fixture application owns existing normalized SQLite tables; transport only."""
import os,sys,sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sdk'))
from janus_sqlite_table_projection import SQLiteTableProjectionStore
from janus_storage_handler import serve_executable_storage
from janus_resident_storage import serve_resident_storage
db=sqlite3.connect(sys.argv[1],isolation_level=None)
db.execute('PRAGMA synchronous=FULL')
db.execute('PRAGMA busy_timeout=5000')
with open(sys.argv[3],'a',encoding='utf-8') as audit:
    audit.write(str(os.getpid())+'\n')
s=SQLiteTableProjectionStore(db,resource='main',revision={'table':'scopes','keyColumn':'id','key':'main','column':'rev'},
 collections={'rows':{'table':'items','scopeColumn':'scope','scopeValue':'main','keyColumn':'id','fields':['id','qty','used'],'writable':['used']}})
def commit(prior,next):
    confirmed=s.commit(prior,next)
    if confirmed and len(sys.argv)>4 and sys.argv[4]=='lose' and next['state']['revision']==1 and prior['state']['revision']==0:
        os._exit(73)
    return confirmed
try:
    (serve_resident_storage if sys.argv[2]=='resident' else serve_executable_storage)(read=s.read,commit=commit)
finally:
    db.close()
