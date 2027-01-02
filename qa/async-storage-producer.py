import sys,asyncio,json,sqlite3
sys.path.insert(0,'sdk')
from janus_document import SQLiteDocumentStore
from janus_storage_handler import async_handle_storage_frame as handle, handle_storage_frame as sync
db=sqlite3.connect(':memory:')
db.execute('CREATE TABLE app (id TEXT PRIMARY KEY, body TEXT NOT NULL)')
db.execute('INSERT INTO app VALUES (?,?)',('work',json.dumps({'revision':3,'slots':[2,4],'limit':10,'audit':{'tags':['original']},'nullable':None})))
db.execute('INSERT INTO app VALUES (?,?)',('other','{"immutable":true}'));db.commit()
store=SQLiteDocumentStore(db,'app','work')
counts={'read':0,'commit':0}; lost=False
async def read():
    counts['read']+=1
    await asyncio.sleep(0)
    return store.read()
async def commit(prior,next):
    global lost
    counts['commit']+=1
    await asyncio.sleep(0)
    ok=store.commit(prior,next)
    if ok and next['state']['revision']==4 and not lost:
        lost=True
        # Explicit test-only fault after real SQLite commit. No success ACK.
        raise asyncio.CancelledError()
    return ok
async def main():
    before=dict(counts)
    for raw in [b'',b'{"op":"read","args":[]}\r\n',b'{"op":"read","op":"read","args":[]}\n',b'{"op":"read","args":[1]}\n',b'{"op":"commit","args":[{"state":{}},{"state":{}}]}\n',b'{"op":"commit","args":[{"state":{"x":9007199254740992}},{"state":{},"meta":{}}]}\n']:
        try:await handle(raw,read=read,commit=commit)
        except (ValueError,UnicodeError):pass
        else:raise AssertionError('bad frame accepted')
        assert counts==before
    # sync unchanged on exact valid read frame, no mutation.
    frame=b'{"op":"read","args":[]}\n'
    a=sync(frame,read=store.read,commit=store.commit)
    b=await handle(frame,read=read,commit=commit);assert a==b
    for line in sys.stdin.buffer:
        if line==b'!stats\n':
            assert db.execute('SELECT body FROM app WHERE id=?',('other',)).fetchone()[0]=='{"immutable":true}'
            print(json.dumps({'counts':counts,'lost':lost,'state':store.read()['state']}),flush=True)
            continue
        try:
            out=await handle(line,read=read,commit=commit)
            sys.stdout.buffer.write(out);sys.stdout.buffer.flush()
        except asyncio.CancelledError:
            # Test harness reports loss, never part of public wire.
            print('!lost',flush=True)
asyncio.run(main())
