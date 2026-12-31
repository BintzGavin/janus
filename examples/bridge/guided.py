"""Disposable private tutorial. A Python owner, C operator, independent lookup."""
import asyncio,hashlib,json,sys,sqlite3,subprocess as sp,tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[2]
clients=Path(sys.argv[1]).resolve()
program=Path(sys.argv[2]).resolve()
wheel=clients/'swirlcreative_janus_local-0.2.0rc10+bridge.1-py3-none-any.whl'
if hashlib.sha256(wheel.read_bytes()).hexdigest()!='01d6ba77aafb82c2ace52f6d3f76d7ee48f9c5cd7fe8b1a4149ed9d8f911923d':
    raise ValueError('unexpected wheel')
sys.path[:0]=[str(wheel),str(root/'examples/bridge')]
import swirlcreative_janus_local as sdk
import pantry

def operate(d,t,owner):
    with sdk.client(t,expected_owner=owner)as s:
        r=s.review([dict(boxes=6,bags=0),dict(boxes=4,bags=8),dict(boxes=0,bags=18)],'meals','max')
        for i,q in enumerate(r['quotes']):print(i,q)
        print('Review',r['id'],'recommended',r['winner'])
    index=input('Select 0, 1 or 2 to stage a slip in this temporary demo. Enter stops. ')
    if index not in ['0','1','2']:return
    cmd=[program,t,owner,'choice']
    answer=sp.run([*cmd,'approve',r['id'],index,'meal-1'],cwd=d,capture_output=True)
    if answer.returncode:print('Approval unconfirmed, reading only.',answer.stderr.decode())
    event=json.loads(sp.check_output([*cmd,'recover'],cwd=d))
    with sdk.client(t,expected_owner=owner)as s:
        if s.recover(r['id'],'adopt','meal-1')!=event:raise ValueError('different receipt')
        print('C and Python agree',event['id'],event['state']['slips'])
        if input('Type undo to withdraw the new slip. ')=='undo':
            s.undo_keyed(r['id'],'withdraw-1','meal-1')
            u=s.recover(r['id'],'undo','withdraw-1')
            if u['parent']!=event['id']:raise ValueError('different parent')
            print('Reversed',u['id'],'remaining',u['state']['slips'])

async def play(d):
    pantry.seed(d/'stock.db')
    db=sqlite3.connect(d/'stock.db')
    app=sdk.bind_sqlite(db,pantry,contract='pantry/1',create=True)
    addr=d/'demo.sock'
    listener=await sdk.listen(addr,app)
    try:
        t=d/'target.json'
        t.write_text(json.dumps(dict(schema='janus.target/1',owner=app.owner,socket=str(addr))))
        await asyncio.to_thread(operate,d,t,app.owner)
    finally:
        await listener.close()
        app.close()
        db.close()
with tempfile.TemporaryDirectory()as folder:asyncio.run(play(Path(folder)))
