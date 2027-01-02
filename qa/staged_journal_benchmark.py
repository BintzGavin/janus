"""Native staged journal performance and semantic identity, no external inputs."""
import asyncio,copy,hashlib,json,os,pathlib,resource,sqlite3,sys,time,uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sdk'))
import janus_document as document
from janus_sqlite_table_projection import SQLiteTableProjectionStore,AsyncSQLiteTableProjectionStore
from compose_document_client import ComposeDocumentClient
from compose_async_document_client import async_compose_document_client
from janus_async_document import CommitUncertain,_Stage
from janus_codec import _raw
DEPTHS=(1,5,15)
# Test-only deterministic owner/nonce; not part of SDK approximation.
counter=0
def token():
 global counter
 counter+=1
 return f'{counter:032x}'
def owner():
 return uuid.UUID(hex=token())
document.token=token
document.uuid.uuid4=owner
def hash_(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def setup(name,count,mode):
 db=sqlite3.connect(':memory:',isolation_level=None)
 db.executescript("""CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
 CREATE TABLE scope(id TEXT PRIMARY KEY,rev INTEGER NOT NULL);
 CREATE TABLE items(scope TEXT,id INTEGER,units INTEGER NOT NULL,priority INTEGER NOT NULL,chosen INTEGER NOT NULL CHECK(chosen>=0 AND chosen<=units),label TEXT NOT NULL,PRIMARY KEY(scope,id));
 INSERT INTO scope VALUES('main',0),('other',9);
 INSERT INTO items VALUES('other',1,99,99,9,'other tenant');
 INSERT INTO janus_projection_journal VALUES('other','{"unrelated":true}');""")
 for i in range(count):
  db.execute('INSERT INTO items VALUES(?,?,?,?,?,?)',('main',i,4+(i*13)%23,1+(i*7)%19,0,('loan'if name=='library'else'job')+'-'+str(i)))
 cls=AsyncSQLiteTableProjectionStore if mode=='async'else SQLiteTableProjectionStore
 storage=cls(db,resource='main',revision={'table':'scope','keyColumn':'id','key':'main','column':'rev'},collections={'rows':{'table':'items','scopeColumn':'scope','scopeValue':'main','keyColumn':'id','fields':['id','units','priority','chosen','label'],'writable':['chosen']}})
 if name=='library':
  def propose(s):return {k:[{**r,'chosen':min(r['units'],n)}for r in s['rows']]for k,n in [('hold',1),('balance',3),('allocate',5)]}
  def score(s):return {'score':sum(r['chosen']for r in s['rows']),'cost':sum(r['chosen']*r['priority']for r in s['rows'])}
  expected=lambda rows:[{**r,'chosen':min(r['units'],3)}for r in rows]
 else:
  def propose(s):return {k:[{**r,'chosen':min(r['units'],max(0,(r['priority']+n)//4))}for r in s['rows']]for k,n in [('urgent',1),('balanced',5),('coverage',9)]}
  def score(s):return {'score':sum(r['chosen']*r['priority']for r in s['rows']),'cost':sum(r['chosen']for r in s['rows'])}
  expected=lambda rows:[{**r,'chosen':min(r['units'],max(0,(r['priority']+5)//4))}for r in rows]
 return db,storage,propose,score,expected

async def exercise(name,count,mode):
 db,storage,propose,score,expected=setup(name,count,mode)
 async def awaitable(x):
  return await x if hasattr(x,'__await__')else x
 def open_(**kw):return async_compose_document_client(storage,**kw) if mode=='async'else ComposeDocumentClient(storage,**kw)
 client=await awaitable(open_(create=True));original=await awaitable(client.state())
 def compare():return client.compare_drafts('rows',propose,score,metric='score',policy_id=name+'/fixed-v1')
 timings={};proofs=[]
 async def timed(fn):
  start=time.perf_counter_ns();cpu=time.process_time_ns();v=await awaitable(fn())
  return v,[(time.perf_counter_ns()-start)/1e6,(time.process_time_ns()-cpu)/1e6]
 try:
  r=await awaitable(compare());assert r['winner']==3;proofs.append(r['id'])
  for depth in DEPTHS:
   while len(proofs)<depth:
    r=await awaitable(compare());proofs.append(r['id'])
   batch={}
   for label,fn in [('state',lambda:client.state()),('inspect',lambda:client.inspect(r['id']))]:
    samples=[]
    for _ in range(5):
     v,t=await timed(fn);samples.append(t)
     if label=='state':assert v==original
     else:assert v['pin']==(await awaitable(client.inspect(r['id'])))['pin']
    batch[label]=samples
   r,t=await timed(compare);proofs.append(r['id']);batch['compare']=[t];assert r['winner']==3
   timings[str(depth)]=batch
  # Real stale same-revision write and independent expected state, exact receipt.
  db.execute("UPDATE items SET units=units+1 WHERE scope='main' AND id=1")
  changed=await awaitable(client.state())
  try:await awaitable(client.approve(r['id'],2,'stale'))
  except (ValueError,RuntimeError):pass
  else:raise AssertionError('stale decision adopted')
  r=await awaitable(compare());owner_id=client.owner
  a=await awaitable(client.approve(r['id'],2,'chosen'));assert a['state']=={'revision':1,'rows':expected(changed['rows'])}
  assert a==await awaitable(client.recover(r['id'],'adopt','chosen'))
  u=await awaitable(client.undo(r['id'],'reverse','chosen'));assert u['parent']==a['id'] and u['state']=={**changed,'revision':2}
  assert u==await awaitable(client.recover(r['id'],'undo','reverse'))
  assert db.execute("SELECT units,chosen FROM items WHERE scope='other'").fetchone()==(99,9)
  assert db.execute("SELECT body FROM janus_projection_journal WHERE resource='other'").fetchone()[0]=='{"unrelated":true}'
  journal=db.execute("SELECT body FROM janus_projection_journal WHERE resource='main'").fetchone()[0]
  return dict(name=name,rows=count,mode=mode,owner=owner_id,timings=timings,journalBytes=len(journal.encode()),journalHash=hashlib.sha256(journal.encode()).hexdigest(),receiptHash=hash_([a,u]),proofIds=proofs)
 finally:client.close();db.close()

async def main():
 started=time.perf_counter_ns();cpu=time.process_time_ns();out=[]
 for name,count in [('library',120),('work-orders',220)]:
  for mode in ['async','sync']:
   out.append(await exercise(name,count,mode))
 print(json.dumps({'flag':os.environ.get('JANUS_EXPERIMENTAL_STAGED_JOURNAL_COW'),'rssKiB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'elapsedMs':(time.perf_counter_ns()-started)/1e6,'cpuMs':(time.process_time_ns()-cpu)/1e6,'cases':out}))

if __name__=='__main__':asyncio.run(main())
