"""Partitioned same-table stock transfer across actual Node/Python owners."""
import asyncio,json,os,pathlib,sqlite3,subprocess,sys,tempfile
R=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R/'sdk'))
from janus_sqlite_table_projection import SQLiteTableProjectionStore,AsyncSQLiteTableProjectionStore
from compose_async_document_client import async_compose_document_client
def cfg():
 def col(site):return dict(table='inventory',scopeColumn='site',scopeValue=site,keyColumn='sku',fields=['sku','qty','kind'],writable=['qty'])
 return dict(resource='transfer',revision=dict(table='revisions',keyColumn='id',key='transfer',column='rev'),collections={'west':col('west'),'east':col('east')},groups={'transfer':['west','east']},partitioned_tables=['inventory'])
def conn(f):
 d=sqlite3.connect(f,isolation_level=None);d.execute('PRAGMA foreign_keys=ON');d.execute('PRAGMA synchronous=FULL');return d
def run(args,code=0):
 p=subprocess.run(list(map(str,args)),capture_output=True,text=True,timeout=40);assert p.returncode==code,(args,p.returncode,p.stdout,p.stderr)
 return json.loads(p.stdout) if code==0 else p
async def lose(file,owner,rid):
 d=conn(file);c=await async_compose_document_client(AsyncSQLiteTableProjectionStore(d,**cfg()),owner=owner)
 await c.approve(rid,1,'lost');os._exit(91)
def main():
 with tempfile.TemporaryDirectory(prefix='janus-partitioned-') as td:
  f=pathlib.Path(td)/'warehouse.db';d=conn(f)
  d.executescript("""CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;
CREATE TABLE revisions(id TEXT PRIMARY KEY,rev INTEGER NOT NULL) STRICT;
CREATE TABLE inventory(site TEXT NOT NULL,sku TEXT NOT NULL,qty INTEGER NOT NULL CHECK(qty>=0),kind TEXT NOT NULL,PRIMARY KEY(site,sku)) STRICT, WITHOUT ROWID;
INSERT INTO revisions VALUES('transfer',0);
INSERT INTO inventory VALUES('west','A',20,'stock'),('east','A',5,'stock'),('other','A',30,'stock');""")
  node=lambda mode,*a:run(['node',str(R/'qa/sqlite-partitioned-cross.mjs'),f,mode,*a])
  s=SQLiteTableProjectionStore(d,**cfg());assert s.read()==node('snapshot');original=s.read()['state'];h=node('init');assert s.read()==node('snapshot');assert s.read()['state']==original
  p=run([sys.executable,'-BS',__file__,'--lose',f,h['owner'],h['id']],91);assert not p.stdout
  assert d.execute('SELECT site,qty FROM inventory ORDER BY site').fetchall()==[('east',12),('other',30),('west',13)]
  a=node('recover',h['owner'],h['id']);assert a['undo']['parent']==a['adopt']['id'];assert s.read()['state']=={**original,'revision':2}
  assert d.execute('SELECT site,qty FROM inventory ORDER BY site').fetchall()==[('east',5),('other',30),('west',20)]
  h=node('review',h['owner']);d.execute("UPDATE inventory SET qty=6 WHERE site='east' AND sku='A'");assert node('stale',h['owner'],h['id'])['stale'];assert s.read()['state']['revision']==2
  assert d.execute("SELECT qty FROM inventory WHERE site='other'").fetchone()==(30,)
  print('Partitioned scoped transfer: Node review, Python lost-confirmation adopt, Node original-key recover and reverse; same-revision stale refusal pass')
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='--lose':asyncio.run(lose(*sys.argv[2:]))
 else:main()

