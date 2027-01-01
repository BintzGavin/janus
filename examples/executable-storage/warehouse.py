"""Trusted warehouse projection storage process. One request, one reply."""
import json, os, sqlite3, sys, time
LIMIT = 8 * 1024 * 1024
file, mode = sys.argv[1:3]
def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs): raise ValueError('duplicate key')
    return obj
row = sys.stdin.buffer.readline(LIMIT + 1)
if len(row) > LIMIT or not row.endswith(b'\n') or sys.stdin.buffer.read(1):
    raise ValueError('invalid request frame')
request = json.loads(row.decode('utf8'), object_pairs_hook=unique)
if set(request) != {'op','args'} or type(request['args']) is not list:
    raise ValueError('invalid request envelope')
if mode == 'sleep':
    with open(file + '.pid', 'w') as f: f.write(str(os.getpid()))
    time.sleep(30)
if mode == 'bad':
    print('{"result":true}\n{"result":true}'); sys.exit(0)
if mode == 'oversize':
    sys.stdout.write('x' * (LIMIT + 1)); sys.exit(0)
if request['op'] == 'commit' and mode in ('duplicate-false-true','duplicate-true-false'):
    first, last = ('false','true') if mode == 'duplicate-false-true' else ('true','false')
    print('{"result":'+first+',"result":'+last+'}'); sys.exit(0)
if request['op'] == 'read' and mode == 'duplicate-read':
    print('{"result":{"state":{"revision":0}},"result":{"state":{"revision":1}}}'); sys.exit(0)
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
try:
    if request['op']=='read' and request['args']==[]:
        db.execute('BEGIN'); result=snapshot(); db.execute('ROLLBACK')
    elif request['op']=='commit' and len(request['args'])==2:
        result=publish(*request['args'])
    else: raise ValueError('invalid storage operation')
    out=json.dumps({'result':result},ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf8')+b'\n'
    if len(out)>LIMIT: raise ValueError('reply limit')
    sys.stdout.buffer.write(out); sys.stdout.buffer.flush()
finally: db.close()
