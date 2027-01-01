"""Native cross-runtime read-only joined context, same-state CAS and receipt recovery."""
import asyncio,copy,json,os,pathlib,sqlite3,subprocess,sys,tempfile
R=pathlib.Path(__file__).resolve().parent
if os.environ.get('JANUS_INSTALLED_VIEW')=='1':
 from swirlcreative_janus_source.janus_sqlite_table_projection import SQLiteTableProjectionStore,AsyncSQLiteTableProjectionStore
 from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
else:
 sys.path.insert(0,str(R.parent/'sdk'))
 from janus_sqlite_table_projection import SQLiteTableProjectionStore,AsyncSQLiteTableProjectionStore
 from compose_async_document_client import async_compose_document_client
F=R/'view-projection-fixtures'
def config():return json.loads((F/'view-config.json').read_text())
O=json.loads((F/'view-oracle.json').read_text())
def connect(path):
 d=sqlite3.connect(path,isolation_level=None,timeout=5);d.execute('PRAGMA synchronous=FULL');return d
def run(args,code=0):
 r=subprocess.run(list(map(str,args)),capture_output=True,timeout=20)
 assert r.returncode==code,(args,r.returncode,r.stderr,r.stdout)
 if code:assert not r.stdout;return
 return json.loads(r.stdout)
def node(file,op,owner,*args,code=0):
 return run(['node',os.environ.get('JANUS_VIEW_NODE_FIXTURE',R/'sqlite-view-projection.mjs'),file,op,owner,*[json.dumps(x)for x in args]],code)
def refuse(fn,match):
 try:fn()
 except (ValueError,sqlite3.DatabaseError) as e:assert match in str(e),(match,e)
 else:raise AssertionError('expected '+match)
async def child(file,owner,id):
 d=connect(file);base=AsyncSQLiteTableProjectionStore(d,**config())
 class Lost:
  read=base.read
  async def commit(self,p,n):
   ok=await base.commit(p,n)
   if ok:os._exit(91)
   return ok
 s=await async_compose_document_client(Lost(),owner=owner)
 await s.approve(id,2,'python-lost');raise AssertionError('no commit')
async def main():
 with tempfile.TemporaryDirectory() as td:
  f=pathlib.Path(td)/'service.db';d=connect(f);d.executescript((F/'view-schema.sql').read_text())
  st=SQLiteTableProjectionStore(d,**config());before=st.read()
  assert before==node(f,'snapshot','') and before['state']['available']==O['capacityBefore']
  assert before['mappingFingerprint']=='95ffa9aa4e57db06a66c560bfd9d983650756a8991404b2711c259124007919e'
  owner=node(f,'init','')['owner'];assert st.read()==node(f,'snapshot',owner)
  def rows():return [list(r)for r in d.execute("SELECT id,hours,urgency,bay FROM repairs WHERE workshop='north' ORDER BY id")]
  def open_():return async_compose_document_client(AsyncSQLiteTableProjectionStore(d,**config()),owner=owner)
  s=await open_();r=node(f,'compare',owner);assert r['winner']==O['winner']
  a=await s.approve(r['id'],O['index'],'manual');assert rows()==O['adopted'] and a==node(f,'recover',owner,r['id'],'adopt','manual')
  u=node(f,'undo',owner,r['id'],'reverse','manual');assert rows()==O['base'] and u==await s.recover(r['id'],'undo','reverse')
  r=node(f,'compare',owner)
  run([sys.executable,'-IBS' if os.environ.get('JANUS_INSTALLED_VIEW')!='1' else '-IB',__file__,'--child',f,owner,r['id']],91)
  a=node(f,'recover',owner,r['id'],'adopt','python-lost');assert a==await s.recover(r['id'],'adopt','python-lost');await s.undo(r['id'],'reverse-py','python-lost')
  r=node(f,'compare',owner);node(f,'lose',owner,r['id'],1,'node-lost',code=92)
  a=await s.recover(r['id'],'adopt','node-lost');assert a['state']['repairs'][0]['bay']=='Bay-A'
  await s.undo(r['id'],'reverse-node','node-lost');assert rows()==O['base']
  r=node(f,'compare',owner);old=st.read();d.execute("UPDATE bays SET capacity=4 WHERE workshop='north'")
  changed=st.read();assert changed['state']['revision']==old['state']['revision'] and changed['state']['available']==O['capacityAfter']
  assert not st.commit(old,{'state':old['state'],'meta':old['meta']})
  try:await s.approve(r['id'],1,'stale')
  except ValueError as e:assert 'changed' in str(e)
  else:raise AssertionError('accepted stale view')
  assert rows()==O['base'] and st.read()==changed
  s.close()
  # Direct readonly context edits refuse, not a view write. No mutation.
  p=st.read();next=copy.deepcopy(p['state']);next['revision']+=1;next['available'][0]['capacity']=999
  refuse(lambda:st.commit(p,{'state':next,'meta':p['meta']}),'read-only field')
  assert st.read()==p
  # Actual view definition drift, output unchanged. Old handle and new handle both refuse.
  sql=d.execute("SELECT sql FROM sqlite_schema WHERE name='available_bays'").fetchone()[0]
  d.execute('DROP VIEW available_bays');d.execute(sql+' WHERE 1=1')
  refuse(st.read,'view definition changed');refuse(SQLiteTableProjectionStore(d,**config()).read,'mapping identity')
  node(f,'snapshot',owner,code=1)
  d.execute('DROP VIEW available_bays');d.execute(sql);assert st.read()==p
  # Invalid mappings, revision view, table/view confusion, duplicates without any writes.
  for change,match in [('writable','read-only'),('table','ordinary main tables'),('both','invalid scoped collection'),('revision','ordinary main tables')]:
   c=config()
   if change=='writable':c['collections']['available']['writable']=['capacity']
   elif change=='table':c['collections']['available']['table']=c['collections']['available'].pop('view')
   elif change=='both':c['collections']['available']['table']='bays'
   else:c['revision']={'table':'available_bays','keyColumn':'id','key':'Bay-A','column':'capacity'}
   refuse(lambda:SQLiteTableProjectionStore(d,**c),match)
  assert st.read()==p and [list(x)for x in d.execute("SELECT id,bay FROM repairs WHERE workshop='south'")]==O['other'];d.close()
  # A trusted view may depend on a changed writable field. Exact snapshot
  # readback must rollback the ordinary table change and journal, not auto-adjust.
  f=pathlib.Path(td)/'dependent.db';d=connect(f);d.executescript((F/'view-schema.sql').read_text())
  d.execute('DROP VIEW available_bays')
  d.execute("""CREATE VIEW available_bays AS SELECT b.workshop,b.id,b.capacity-(SELECT count(*) FROM repairs r WHERE r.workshop=b.workshop AND r.bay=b.id) AS capacity,c.label AS cert FROM bays b JOIN certificates c ON c.id=b.certificate_id""")
  owner=node(f,'init','')['owner'];r=node(f,'compare',owner);st=SQLiteTableProjectionStore(d,**config());p=st.read()
  s=await open_()
  try:await s.approve(r['id'],2,'dependent')
  except RuntimeError as e:assert 'uncertain' in str(e)
  else:raise AssertionError('accepted changed read-only context')
  assert st.read()==p;s.close();d.close()
  print('Native Node/Python joined view: exact fingerprint and state, explicit nonwinner, real both-direction lost commit and recovery/undo, same-revision drift CAS false, view definition refusal, dependent-view rollback and untouched tenant PASS')
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='--child':asyncio.run(child(*sys.argv[2:]))
 else:asyncio.run(main())
