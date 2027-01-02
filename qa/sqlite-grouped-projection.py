"""Actual grouped rota: assignment and reservation must change together."""
import asyncio,copy,json,os,pathlib,sqlite3,subprocess,sys,tempfile
R=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_GROUPS')=='1':
 from swirlcreative_janus_source.janus_sqlite_table_projection import SQLiteTableProjectionStore,AsyncSQLiteTableProjectionStore
 from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
else:
 sys.path.insert(0,str(R/'sdk'))
 from janus_sqlite_table_projection import SQLiteTableProjectionStore,AsyncSQLiteTableProjectionStore
 from compose_async_document_client import async_compose_document_client
def cfg():
 return dict(resource='rota-north',revision=dict(table='teams',keyColumn='id',key='north',column='rev'),collections={
  'shifts':dict(table='shifts',scopeColumn='team',scopeValue='north',keyColumn='id',fields=['id','minutes','worker'],writable=['worker']),
  'reservations':dict(table='reservations',scopeColumn='team',scopeValue='north',keyColumn='id',fields=['id','minutes'],writable=['minutes']),
  'staff':dict(table='staff',scopeColumn='team',scopeValue='north',keyColumn='id',fields=['id','capacity'],writable=[])
 },groups={'schedule':['shifts','reservations']})
def conn(f):
 d=sqlite3.connect(f,isolation_level=None);d.execute('PRAGMA foreign_keys=ON');d.execute('PRAGMA synchronous=FULL');return d
def run(args,code=0):
 p=subprocess.run(list(map(str,args)),capture_output=True,text=True,timeout=40);assert p.returncode==code,(args,p.returncode,p.stdout,p.stderr)
 return json.loads(p.stdout) if code==0 else p
async def lose(file,owner,rid):
 d=conn(file);c=await async_compose_document_client(AsyncSQLiteTableProjectionStore(d,**cfg()),owner=owner)
 await c.approve(rid,1,'lost');os._exit(91)
def main():
 with tempfile.TemporaryDirectory(prefix='janus-grouped-') as td:
  f=pathlib.Path(td)/'rota.db';d=conn(f)
  d.executescript("""CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL);
CREATE TABLE teams(id TEXT PRIMARY KEY,rev INTEGER);
CREATE TABLE shifts(team TEXT,id INTEGER,minutes INTEGER,worker TEXT,PRIMARY KEY(team,id));
CREATE TABLE reservations(team TEXT,id TEXT,minutes INTEGER CHECK(minutes>=0),PRIMARY KEY(team,id));
CREATE TABLE staff(team TEXT,id TEXT,capacity INTEGER,PRIMARY KEY(team,id));
INSERT INTO teams VALUES('north',0),('south',0);
INSERT INTO shifts VALUES('north',1,60,NULL),('north',2,90,NULL),('south',1,120,'X');
INSERT INTO reservations VALUES('north','A',0),('north','B',0),('south','X',120);
INSERT INTO staff VALUES('north','A',100),('north','B',100),('south','X',120);""")
  node=lambda mode,*a:run(['node',os.environ.get('JANUS_GROUPS_NODE_FIXTURE',str(R/'qa/sqlite-grouped-projection.mjs')),f,mode,*a])
  s=SQLiteTableProjectionStore(d,**cfg());assert s.read()==node('snapshot')
  original=s.read()['state'];h=node('init');assert s.read()['state']==original
  base=s.read();assert base==node('snapshot')
  for groups in [None,{}, {'schedule':['shifts']},{'schedule':['shifts','unknown']},{'schedule':['shifts','shifts']},{'staff':['shifts','reservations']},{'schedule':['shifts','reservations'],'overlap':['shifts','staff']}]:
   c=cfg();c['groups']=groups
   try:SQLiteTableProjectionStore(d,**c)
   except ValueError as e:assert 'invalid projection group' in str(e),e
   else:raise AssertionError('accepted invalid group')
  c=cfg();c['groups']['schedule'].reverse();assert SQLiteTableProjectionStore(d,**c).read()==base
  c=cfg();c.pop('groups')
  try:SQLiteTableProjectionStore(d,**c).read()
  except ValueError as e:assert 'mapping identity' in str(e)
  else:raise AssertionError('accepted flattened mapping')
  for kind in ('missing','extra','readonly','constraint'):
   n=copy.deepcopy(base['state']);n['revision']+=1
   if kind=='missing':del n['schedule']['reservations']
   elif kind=='extra':n['schedule']['extra']=[]
   elif kind=='readonly':n['schedule']['shifts'][0]['minutes']=75
   else:n['schedule']['shifts'][0]['worker']='A';n['schedule']['reservations'][0]['minutes']=-1
   try:s.commit(base,dict(state=n,meta=base['meta']))
   except (ValueError,sqlite3.DatabaseError):pass
   else:raise AssertionError('accepted invalid grouped write')
   assert s.read()==base
  assert node('controls',h['owner'])['controls']
  p=run([sys.executable,'-IB' if os.environ.get('JANUS_INSTALLED_GROUPS')=='1' else '-BS',__file__,'--lose',f,h['owner'],h['id']],91);assert not p.stdout
  assert d.execute("SELECT worker FROM shifts WHERE team='north' ORDER BY id").fetchall()==[('A',),(None,)]
  assert d.execute("SELECT minutes FROM reservations WHERE team='north' ORDER BY id").fetchall()==[(60,),(0,)]
  a=node('recover',h['owner'],h['id']);assert a['undo']['parent']==a['adopt']['id']
  restored=s.read()['state'];assert restored=={**original,'revision':2}
  assert d.execute("SELECT worker FROM shifts WHERE team='south'").fetchone()==('X',)
  assert d.execute("SELECT minutes FROM reservations WHERE team='south'").fetchone()==(120,)
  h=node('review',h['owner']);d.execute("UPDATE staff SET capacity=90 WHERE team='north' AND id='A'")
  assert node('stale',h['owner'],h['id'])['stale']
  assert s.read()['state']['revision']==2
  print('Grouped rota: exact Node/Python binding, direct compound comparison, deliberate nonwinner, actual Python COMMIT+exit91, Node original-key recovery/reversal, unchanged tenant, same-revision context drift, schema/group/readonly/constraint rollback PASS')
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='--lose':asyncio.run(lose(*sys.argv[2:]))
 else:main()
