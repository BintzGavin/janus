"""Trusted warehouse projection storage process. One request, one reply."""
import json, os, sqlite3, sys, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'sdk'))
from janus_storage_handler import serve_executable_storage, STORAGE_LIMIT as LIMIT
file, mode=sys.argv[1:3]
db=None
def fault(op):
    if mode == 'sleep':
        with open(file + '.pid', 'w') as f: f.write(str(os.getpid()))
        time.sleep(30)
    if mode == 'bad':
        print('{"result":true}\n{"result":true}'); sys.exit(0)
    if mode == 'oversize':
        sys.stdout.write('x' * (LIMIT + 1)); sys.exit(0)
    if op == 'commit' and mode in ('duplicate-false-true','duplicate-true-false'):
        first, last = ('false','true') if mode == 'duplicate-false-true' else ('true','false')
        print('{"result":'+first+',"result":'+last+'}'); sys.exit(0)
    if op == 'read' and mode == 'duplicate-read':
        print('{"result":{"state":{"revision":0}},"result":{"state":{"revision":1}}}'); sys.exit(0)
def open_db():
    global db
    db = sqlite3.connect(file, timeout=2, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA synchronous=FULL')
def snapshot():
    revision = db.execute("SELECT revision FROM warehouses WHERE id='west'").fetchone()[0]
    inventory = [dict(r) for r in db.execute("SELECT sku,available,reserved FROM bins WHERE warehouse='west' ORDER BY sku COLLATE BINARY")]
    old = db.execute("SELECT body FROM journal WHERE resource='west'").fetchone()
    body = old[0] if old else None
    result = {'state': {'revision':revision,'inventory':inventory}, 'journal':body}
    if body is not None: result['meta'] = json.loads(body)
    return result
def publish(prior, next):
    fault('commit'); open_db()
    db.execute('BEGIN IMMEDIATE')
    now = snapshot()
    if now != prior: db.execute('ROLLBACK'); return False
    old, state = now['state'], next['state']
    if old != state:
        if state['revision'] != old['revision']+1 or [x['sku'] for x in state['inventory']] != [x['sku'] for x in old['inventory']]:
            raise ValueError('unexpected projection mapping')
        for x in state['inventory']:
            n = db.execute("UPDATE bins SET available=?,reserved=? WHERE warehouse='west' AND sku=?", (x['available'],x['reserved'],x['sku'])).rowcount
            if n != 1: raise ValueError('missing SKU')
            if mode == 'before': os._exit(90) # SQLite rolls back partial uncommitted writes.
        if db.execute("UPDATE warehouses SET revision=? WHERE id='west'", (state['revision'],)).rowcount != 1: raise ValueError('missing warehouse')
    body = json.dumps(next['meta'], ensure_ascii=False, separators=(',',':'), allow_nan=False)
    db.execute("INSERT INTO journal(resource,body) VALUES('west',?) ON CONFLICT(resource) DO UPDATE SET body=excluded.body",(body,))
    if snapshot() != {'state':state,'meta':next['meta'],'journal':body}: raise ValueError('mapper changed state')
    db.execute('COMMIT')
    if mode == 'after': os._exit(91)
    return True
def read():
    fault('read'); open_db()
    db.execute('BEGIN')
    try: return snapshot()
    finally: db.execute('ROLLBACK')
try:
    serve_executable_storage(read=read,commit=publish)
finally:
    if db is not None: db.close()
