import asyncio,concurrent.futures,copy,json,os,sqlite3,sys,tempfile,threading
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_PYTHON_PACKAGE'):
    from swirlcreative_janus_source.janus_async_document import async_document_provider,CommitUncertain
    from swirlcreative_janus_source.janus_document import DocumentProvider
else:
    sys.path.insert(0,str(ROOT/'sdk'))
    from janus_async_document import async_document_provider,CommitUncertain
    from janus_document import DocumentProvider

app=SimpleNamespace(view=lambda s:s,quote=lambda s,x:{'ok':0<x['hours']<=s['free'],'scheduled':x['hours']},
    apply=lambda s,x:s.update(free=s['free']-x['hours'],scheduled=s['scheduled']+x['hours'],previous=x['hours'],revision=s['revision']+1),
    undo=lambda s:s.update(free=s['free']+s['previous'],scheduled=s['scheduled']-s['previous'],previous=None,revision=s['revision']+1))
opts={'contract':'repairs/1'}
initial={'revision':0,'free':12,'scheduled':0,'previous':None}
choices=[{'hours':3},{'hours':7},{'hours':13}]
class SyncOracle:
    def __init__(self):self.p={'state':copy.deepcopy(initial)}
    def read(self):return copy.deepcopy(self.p)
    def commit(self,prior,next):
        if prior!=self.p:return False
        self.p=copy.deepcopy(next);return True

class Store:
    # Application-owned storage, not SDK code. Connection lives on dedicated thread.
    def __init__(self,path):
        self.path=path;self.worker=concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.mode=None;self.commits=0;self.db=None
        self.read_gate=None;self.after_commit=None;self.reads=0
    async def call(self,fn,*args):
        return await asyncio.get_running_loop().run_in_executor(self.worker,fn,*args)
    def open(self):self.db=sqlite3.connect(self.path)
    def snapshot(self):
        r=self.db.execute('SELECT revision,free,scheduled,previous FROM repairs WHERE tenant=?',('A',)).fetchone()
        m=self.db.execute('SELECT body FROM decision_journal WHERE tenant=?',('A',)).fetchone()
        return {'state':dict(zip(initial,r)),**({'meta':json.loads(m[0])} if m else {})}
    def read_sync(self):
        self.db.execute('BEGIN')
        try:return self.snapshot()
        finally:self.db.rollback()
    async def read(self):
        self.reads+=1;gate=self.read_gate;self.read_gate=None
        if gate:
            loop=asyncio.get_running_loop();started,release=gate
            def paused():
                loop.call_soon_threadsafe(started.set)
                if not release.wait(5):raise RuntimeError('test gate deadline')
                return self.read_sync()
            return await self.call(paused)
        return await self.call(self.read_sync)
    def write_sync(self,prior,n,mode):
        # Real independent writer wins before compare-and-swap.
        if mode=='race':
            with sqlite3.connect(self.path) as other:
                other.execute('UPDATE repairs SET free=free+1 WHERE tenant=?',('A',))
        self.db.execute('BEGIN IMMEDIATE')
        try:
            if self.snapshot()!=prior:
                self.db.rollback();return False
            a=n['state']
            self.db.execute('UPDATE repairs SET revision=?, free=?, scheduled=?, previous=? WHERE tenant=?',(*[a[k] for k in initial],'A'))
            self.db.execute('INSERT INTO decision_journal VALUES(?,?) ON CONFLICT(tenant) DO UPDATE SET body=excluded.body',('A',json.dumps(n['meta'])))
            self.db.commit();return True
        except BaseException:
            self.db.rollback();raise
    async def commit(self,prior,next):
        self.commits+=1;mode=self.mode;self.mode=None
        result=await self.call(self.write_sync,prior,next,mode)
        if result and mode=='lost':raise OSError('injected lost reply after actual SQL COMMIT')
        if result and mode=='cancel':
            self.after_commit.set()
            await asyncio.Future()
        return result
    async def close(self):
        if self.db is not None:await self.call(self.db.close)
        self.worker.shutdown(wait=True)

async def rejects(coro,fragment):
    try:await coro
    except Exception as e:assert fragment in str(e),(fragment,e)
    else:raise AssertionError('expected refusal: '+fragment)

def sqlstate(path,tenant='A'):
    with sqlite3.connect(path) as db:
        return dict(zip(initial,db.execute('SELECT revision,free,scheduled,previous FROM repairs WHERE tenant=?',(tenant,)).fetchone()))

async def test(path):
    with sqlite3.connect(path) as db:
        db.executescript("CREATE TABLE repairs(tenant TEXT PRIMARY KEY,revision INTEGER,free INTEGER,scheduled INTEGER,previous INTEGER); CREATE TABLE decision_journal(tenant TEXT PRIMARY KEY,body TEXT NOT NULL); CREATE TABLE notes(text TEXT); INSERT INTO repairs VALUES ('A',0,12,0,NULL),('B',0,50,0,NULL); INSERT INTO notes VALUES ('untouched');")
    oracle=SyncOracle();o=DocumentProvider(oracle,app,create=True,**opts)
    expected=o.review(choices,'scheduled');expected_receipt=o._request('approveKeyed',expected['id'],0,'oracle',_receipt=True)
    expected_undo=o._request('undoKeyed',expected['id'],'oracle-undo','oracle',_receipt=True)
    storage=Store(path);await storage.call(storage.open)
    try:
        s=await async_document_provider(storage,app,create=True,**opts);owner=s.owner
        assert await s.state()==initial
        await rejects(async_document_provider(storage,app,owner='wrong-owner',**opts),'different document owner')
        begun,release=asyncio.Event(),threading.Event();storage.read_gate=(begun,release)
        read=asyncio.create_task(s.state());await asyncio.wait_for(begun.wait(),3)
        try:
            assert not read.done()
            await rejects(s.history(),'busy')
            await asyncio.sleep(0);assert not read.done()
        finally:release.set()
        assert await asyncio.wait_for(read,3)==initial
        r=await s.review(choices,'scheduled')
        assert r['winner']==expected['winner']==1 and r['quotes']==expected['quotes']
        assert sqlstate(path)==initial
        storage.mode='race';count=storage.commits
        await rejects(s.approve_receipt_keyed(r['id'],0,'stale'),'document changed')
        assert storage.commits==count+1 and sqlstate(path)=={**initial,'free':13}
        assert (await s.inspect(r['id']))['status']=='prepared'
        await rejects(s.recover(r['id'],'adopt','stale'),'no matching confirmed receipt')
        await s.update(lambda a:a.update(free=12,revision=1))
        r=await s.review(choices,'scheduled');key='worker-adoption';assert r['winner']==1
        storage.mode='lost';count=storage.commits
        await rejects(s.approve_receipt_keyed(r['id'],0,key),'outcome uncertain')
        persisted=sqlstate(path);assert persisted=={**expected_receipt['state'],'revision':2}
        assert storage.commits==count+1
        await rejects(s.update(lambda a:a.update(revision=3)),'outcome uncertain')
        await rejects(s.approve_receipt_keyed(r['id'],0,key),'outcome uncertain')
        assert storage.commits==count+1
        recovered=await s.recover(r['id'],'adopt',key)
        assert recovered['state']==persisted and recovered['input']==expected_receipt['input'] and recovered['quote']==expected_receipt['quote']
        s.close()
        s=await async_document_provider(storage,app,owner=owner,**opts)
        assert await s.recover(r['id'],'adopt',key)==recovered
        storage.after_commit=asyncio.Event();storage.mode='cancel';count=storage.commits
        undo=asyncio.create_task(s.undo_receipt_keyed(r['id'],'worker-undo',key))
        await asyncio.wait_for(storage.after_commit.wait(),3);undo.cancel()
        try:await undo
        except asyncio.CancelledError:pass
        else:raise AssertionError('expected real cancellation')
        assert storage.commits==count+1 and sqlstate(path)=={**expected_undo['state'],'revision':3}
        await rejects(s.review(choices,'scheduled'),'outcome uncertain')
        assert storage.commits==count+1
        rev=await s.recover(r['id'],'undo','worker-undo');assert rev['parent']==recovered['id']
        s.close()
        s=await async_document_provider(storage,app,owner=owner,**opts)
        assert await s.recover(r['id'],'undo','worker-undo')==rev
        r2=await s.review(choices,'scheduled');reads=storage.reads;commits=storage.commits
        rec2=await s.approve_receipt_keyed(r2['id'],0,'normal')
        assert storage.reads==reads+1 and storage.commits==commits+1
        assert rec2==await s.recover(r2['id'],'adopt','normal')
        reads=storage.reads;commits=storage.commits
        rev2=await s.undo_receipt_keyed(r2['id'],'normal-undo','normal')
        assert storage.reads==reads+1 and storage.commits==commits+1
        assert rev2==await s.recover(r2['id'],'undo','normal-undo')
        s.close()
        final=await storage.read()
        independent=SyncOracle();independent.p=final
        with DocumentProvider(independent,app,**opts) as same:
            assert same.owner==owner and same.recover(r['id'],'adopt',key)==recovered
            assert same.recover(r['id'],'undo','worker-undo')==rev
            assert same.recover(r2['id'],'undo','normal-undo')==rev2
        assert sqlstate(path)=={**initial,'revision':5}
        assert sqlstate(path,'B')=={**initial,'free':50}
        with sqlite3.connect(path) as db:
            assert db.execute('SELECT text FROM notes').fetchall()==[('untouched',)]
            assert db.execute('SELECT tenant FROM decision_journal').fetchall()==[('A',)]
    finally:await storage.close()
    print('PASS async Python native scheduling: responsive loop, exact sync engine outcomes, real SQLite CAS false, lost ACK/cancel after COMMIT, pinned recovery, normal exact receipts, isolated tenant')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:asyncio.run(test(Path(tmp)/'repairs.db'))
