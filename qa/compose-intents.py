"""Actual independently invoked cross-runtime Compose decision intent handoff."""
import asyncio,copy,json,os,pathlib,sqlite3,subprocess,sys,tempfile
R=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_COMPOSE_INTENTS')=='1':
 from swirlcreative_janus_source.janus_intents import DecisionJournal
 from swirlcreative_janus_source.janus_sqlite_table_projection import AsyncSQLiteTableProjectionStore
 from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
else:
 sys.path.insert(0,str(R/'sdk'))
 from janus_intents import DecisionJournal
 from janus_sqlite_table_projection import AsyncSQLiteTableProjectionStore
 from compose_async_document_client import async_compose_document_client
RESOURCE='repair-dispatch-west'
def conn(path):
 d=sqlite3.connect(path,timeout=10,isolation_level='DEFERRED');d.execute('PRAGMA synchronous=FULL');return d
def config():
 return dict(resource=RESOURCE,revision=dict(table='depots',keyColumn='id',key='west',column='rev'),collections={'jobs':dict(table='jobs',scopeColumn='depot',scopeValue='west',keyColumn='id',fields=['id','minutes','assigned'],writable=['assigned'])})
def setup(path):
 with conn(path) as d:d.executescript("""PRAGMA journal_mode=WAL;
CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
CREATE TABLE depots(id TEXT PRIMARY KEY,rev INTEGER);
CREATE TABLE jobs(depot TEXT,id INTEGER,minutes INTEGER,assigned TEXT,PRIMARY KEY(depot,id));
INSERT INTO depots VALUES('west',0),('east',0);
INSERT INTO jobs VALUES('west',1,4,NULL),('west',2,9,NULL),('east',1,99,'untouched');""")
def node(db,journal,op,owner,*args):
 return ['node',os.environ.get('JANUS_COMPOSE_INTENTS_NODE_FIXTURE',str(R/'qa/compose-intents.mjs')),str(db),str(journal),op,owner,*map(json.dumps,args)]
def run(args,code=0):
 p=subprocess.run(args,capture_output=True,text=True,timeout=30);assert p.returncode==code,(args,p.returncode,p.stdout,p.stderr)
 return json.loads(p.stdout) if code==0 else None
async def child(db,journal,owner,intent,phase):
 d=conn(db);j=DecisionJournal(conn(journal));c=await async_compose_document_client(AsyncSQLiteTableProjectionStore(d,**config()),owner=owner)
 if phase=='lose':
  class Lost:
   def __getattr__(self,name):return getattr(c,name)
   async def approve(self,*args):
    await c.approve(*args);os._exit(91)
   async def undo(self,*args):
    await c.undo(*args);os._exit(91)
  await j.dispatch_compose(intent,RESOURCE,Lost());assert False
 else:
  try:await j.dispatch_compose(intent,RESOURCE,c)
  except ValueError as e:
   assert 'already claimed' in str(e),e;sys.exit(3)
async def main():
 with tempfile.TemporaryDirectory() as td:
  db=pathlib.Path(td)/'repairs.db';jp=pathlib.Path(td)/'intents.db';setup(db)
  def n(op,owner,*a,code=0):return run(node(db,jp,op,owner,*a),code)
  owner=n('init','')['owner'];d=conn(db);j=DecisionJournal(conn(jp))
  async def session():return await async_compose_document_client(AsyncSQLiteTableProjectionStore(d,**config()),owner=owner)
  c=await session()
  def business(rev,assigned):
   assert d.execute("SELECT id,assigned FROM jobs WHERE depot='west' ORDER BY id").fetchall()==[(1,'A' if assigned else None),(2,None)]
   assert d.execute("SELECT minutes,assigned FROM jobs WHERE depot='east'").fetchone()==(99,'untouched')
   assert d.execute("SELECT rev FROM depots WHERE id='west'").fetchone()==(rev,)
  async def refuses(fn,word):
   try:await fn()
   except ValueError as e:assert word in str(e),(word,e)
   else:raise AssertionError('accepted '+word)
  h=n('review',owner);assert h['winner']==2
  # Python UI records confirmed nonwinner, Node worker dies after exact provider commit.
  a=j.record_compose_adoption(RESOURCE,h,1,key='node-lost')
  for resource,co in [('wrong',c),(RESOURCE,type('Wrong',(),{'owner':'wrong'})())]:
   await refuses(lambda:j.dispatch_compose(a['id'],resource,co),'different original')
  try:j.dispatch(a['id'])
  except ValueError as e:assert 'wrong intent dispatch API' in str(e)
  else:raise AssertionError('legacy dispatcher accepted compose')
  assert j.get(a['id'])['phase']=='staged'
  n('lose',owner,a['id'],code=92);business(1,True)
  assert j.get(a['id'])['phase']=='uncertain'
  await refuses(lambda:j.dispatch_compose(a['id'],RESOURCE,c),'already claimed')
  confirmed=await j.reconcile_compose(a['id'],RESOURCE,c)
  assert confirmed==n('reconcile',owner,a['id']) and confirmed['receipt']==await c.recover(h['id'],'adopt','node-lost')
  u=n('undo',owner,a['id'],'py-reverse')
  run([sys.executable,'-IB' if os.environ.get('JANUS_INSTALLED_COMPOSE_INTENTS')=='1' else '-BS',__file__,'--child',str(db),str(jp),owner,u['id'],'lose'],91)
  assert j.get(u['id'])['phase']=='uncertain';u=n('reconcile',owner,u['id'])
  assert u['receipt']['parent']==confirmed['receipt']['id'];business(2,False)
  # Node UI stages; Python worker dies; Node reconciles and reverses.
  h=n('review',owner);a=n('stage',owner,h['id'],1,'py-lost')
  run([sys.executable,'-IB' if os.environ.get('JANUS_INSTALLED_COMPOSE_INTENTS')=='1' else '-BS',__file__,'--child',str(db),str(jp),owner,a['id'],'lose'],91)
  business(3,True);a=n('reconcile',owner,a['id']);assert a==await j.reconcile_compose(a['id'],RESOURCE,c)
  u=j.record_undo(a['id'],key='node-reverse');n('lose',owner,u['id'],code=92);assert j.get(u['id'])['phase']=='uncertain';u=await j.reconcile_compose(u['id'],RESOURCE,c);assert u['receipt']['parent']==a['receipt']['id'];business(4,False)
  # Competing independent workers: only one local claim.
  h=n('review',owner);a=j.record_compose_adoption(RESOURCE,h,1,key='race')
  p=subprocess.Popen([sys.executable,'-IB' if os.environ.get('JANUS_INSTALLED_COMPOSE_INTENTS')=='1' else '-BS',__file__,'--child',str(db),str(jp),owner,a['id'],'dispatch'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
  q=subprocess.Popen(node(db,jp,'dispatch',owner,a['id']),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
  po,pe=p.communicate(timeout=30);qo,qe=q.communicate(timeout=30)
  assert (p.returncode,q.returncode) in [(0,1),(3,0)],(p.returncode,q.returncode,pe,qe)
  business(5,True);assert j.get(a['id'])['phase']=='confirmed'
  u=j.record_undo(a['id'],key='race-reverse');await j.dispatch_compose(u['id'],RESOURCE,c);business(6,False)
  # A different display cannot be staged, or accepted after durable claim.
  h=n('review',owner);bad=copy.deepcopy(h);bad['quotes'][1]['scheduled']=999
  try:j.record_compose_adoption(RESOURCE,bad,1,key='bad-display')
  except ValueError as e:assert 'different Compose review display' in str(e)
  else:raise AssertionError('corrupt display staged')
  a=j.record_compose_adoption(RESOURCE,h,1,key='prewrite')
  class Corrupt:
   def __getattr__(self,name):return getattr(c,name)
   async def inspect(self,rid):
    v=await c.inspect(rid);v['quotes'][1]['scheduled']=999;return v
   async def approve(self,*args):raise AssertionError('unsafe dispatch')
  await refuses(lambda:j.dispatch_compose(a['id'],RESOURCE,Corrupt()),'different Compose review display')
  business(6,False);assert j.get(a['id'])['phase']=='uncertain'
  await refuses(lambda:j.reconcile_compose(a['id'],RESOURCE,c),'no matching confirmed receipt')
  h=n('review',owner);control=n('controls',owner,h['id']);assert control['refused']==5
  business(6,False);await refuses(lambda:j.reconcile_compose(control['id'],RESOURCE,c),'no matching confirmed receipt')
  h=n('review',owner);bad=copy.deepcopy(h);bad['inputs'][1]['index']=2
  try:j.record_compose_adoption(RESOURCE,bad,1,key='bad-input-stage')
  except ValueError as e:assert 'different Compose input alternatives' in str(e),e
  else:raise AssertionError('corrupt input staged')
  a=j.record_compose_adoption(RESOURCE,h,1,key='bad-input-live')
  class CorruptInput:
   def __getattr__(self,name):return getattr(c,name)
   async def inspect(self,rid):
    v=await c.inspect(rid);v['inputs'][1]['index']=2;return v
   async def approve(self,*args):raise AssertionError('unsafe dispatch')
  await refuses(lambda:j.dispatch_compose(a['id'],RESOURCE,CorruptInput()),'different Compose input alternatives')
  assert j.get(a['id'])['phase']=='uncertain';business(6,False)
  h=n('review',owner);control=n('input-controls',owner,h['id']);assert control['refused']==3;business(6,False)
  h=n('review',owner);a=j.record_compose_adoption(RESOURCE,h,1,key='wrong-ack')
  assert n('wrong-ack',owner,a['id'])['phase']=='uncertain';business(7,True)
  a=await j.reconcile_compose(a['id'],RESOURCE,c);assert a['receipt']==await c.recover(h['id'],'adopt','wrong-ack')
  u=j.record_undo(a['id'],key='ack-back');await j.dispatch_compose(u['id'],RESOURCE,c);business(8,False)
  h=n('review',owner);a=j.record_compose_adoption(RESOURCE,h,1,key='wrong-receipt-input')
  assert n('wrong-receipt-input',owner,a['id'])['phase']=='uncertain';business(9,True)
  a=await j.reconcile_compose(a['id'],RESOURCE,c);assert a['receipt']['input']==h['inputs'][1]
  u=j.record_undo(a['id'],key='input-back');await j.dispatch_compose(u['id'],RESOURCE,c);business(10,False)
  h=n('review',owner);a=j.record_compose_adoption(RESOURCE,h,1,key='stale')
  with conn(db) as peer:peer.execute("UPDATE jobs SET minutes=5 WHERE depot='west' AND id=1")
  await refuses(lambda:j.dispatch_compose(a['id'],RESOURCE,c),'changed')
  assert j.get(a['id'])['phase']=='uncertain' and d.execute("SELECT minutes,assigned FROM jobs WHERE depot='west' AND id=1").fetchone()==(5,None)
  h=n('review',owner);a=j.record_compose_adoption(RESOURCE,h,1,key='parent-adopt')
  a=await j.dispatch_compose(a['id'],RESOURCE,c);u=j.record_undo(a['id'],key='bad-parent')
  class CorruptParent:
   def __getattr__(self,name):return getattr(c,name)
   async def inspect(self,rid):
    v=await c.inspect(rid);v['adopt']['state']['revision']+=1;return v
   async def undo(self,*args):raise AssertionError('unsafe reverse')
  await refuses(lambda:j.dispatch_compose(u['id'],RESOURCE,CorruptParent()),'different original Compose adoption')
  assert j.get(u['id'])['phase']=='uncertain' and d.execute("SELECT rev FROM depots WHERE id='west'").fetchone()==(11,)
  assert await c.recover(h['id'],'adopt','parent-adopt')==a['receipt']
  c.close()
  print('Actual mapped repair app: both runtime UI/worker handoffs, four process exits after actual adoption/reversal commits, original-key cross-runtime recovery, one winner across independent processes, unrelated tenant unchanged PASS')
  print('Wrong owner/resource/API staged unchanged in both runtimes, corrupt displays and canonical input alternatives blocked before mutation, wrong postcommit acknowledgement and correlated forged receipt input refused and later recovered/reversed, missing receipt stays uncertain, same-revision stale refusal and corrupted original reversal evidence blocked PASS')
if __name__=='__main__':
 if '--child' in sys.argv:asyncio.run(child(*sys.argv[2:]))
 else:asyncio.run(main())
