"""Direct JSON proposals, actual cross-process normalized SQLite and old CLI replay."""
import asyncio,json,pathlib,sqlite3,subprocess,sys,tempfile,os
R=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R/'sdk'))
from janus_sqlite_table_projection import AsyncSQLiteTableProjectionStore
from compose_async_document_client import async_compose_document_client
def cfg():
 return dict(resource='inventory-north',revision=dict(table='warehouses',keyColumn='id',key='north',column='rev'),collections={'inventory':dict(table='stock',scopeColumn='warehouse',scopeValue='north',keyColumn='sku',fields=['sku','qty','price'],writable=['qty'],membership='owned')})
def conn(f):
 d=sqlite3.connect(f,isolation_level=None);d.execute('PRAGMA foreign_keys=ON');d.execute('PRAGMA synchronous=FULL');return d
def run(args,code=0,**kw):
 p=subprocess.run(list(map(str,args)),capture_output=True,text=True,timeout=40,**kw);assert p.returncode==code,(args,p.returncode,p.stdout,p.stderr)
 return json.loads(p.stdout) if code==0 else p
async def lose(f,owner,rid):
 d=conn(f);s=await async_compose_document_client(AsyncSQLiteTableProjectionStore(d,**cfg()),owner=owner)
 await s.approve(rid,1,'crash-key');os._exit(91)
def main(prior):
 with tempfile.TemporaryDirectory(prefix='janus-drafts-')as td:
  w=pathlib.Path(td);f=w/'inventory.db';d=conn(f)
  d.executescript("""CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT,WITHOUT ROWID;
CREATE TABLE warehouses(id TEXT PRIMARY KEY,rev INTEGER);
CREATE TABLE stock(warehouse TEXT,sku TEXT,qty INTEGER,price INTEGER,PRIMARY KEY(warehouse,sku)) STRICT,WITHOUT ROWID;
INSERT INTO warehouses VALUES('north',0),('south',0);
INSERT INTO stock VALUES('north','A',1,2),('north','B',3,2),('south','A',99,10);""")
  node=lambda mode,*args:run(['node',R/'qa/compose-drafts.mjs',mode,f,*args])
  assert node('data-controls')['dataControls']
  h=node('init');assert d.execute("SELECT sku,qty FROM stock WHERE warehouse='north' ORDER BY sku").fetchall()==[('A',1),('B',3)]
  p=run([sys.executable,'-BS',__file__,'--lose',f,h['owner'],h['id']],91);assert not p.stdout
  assert d.execute("SELECT sku,qty,price FROM stock WHERE warehouse='north' ORDER BY sku").fetchall()==[('B',4,2),('C',3,3)]
  a=node('recover',h['owner'],h['id']);assert a['undo']['state']['revision']==2
  assert d.execute("SELECT sku,qty,price FROM stock WHERE warehouse='north' ORDER BY sku").fetchall()==[('A',1,2),('B',3,2)]
  assert d.execute("SELECT qty,price FROM stock WHERE warehouse='south'").fetchone()==(99,10)
  h2=node('review',h['owner']);d.execute("UPDATE stock SET qty=2 WHERE warehouse='north' AND sku='A'");assert node('stale',h['owner'],h2['id'])['stale']
  assert d.execute("SELECT qty FROM stock WHERE warehouse='north' AND sku='A'").fetchone()==(2,)
  print('Actual JSON alternatives, exact independent quotes; no compare mutation; async caller edit ignored; cross-process Python COMMIT+exit91, Node original-key recovery and reversal, insert/delete restoration, stale same-revision refusal, unrelated tenant exact')
  print('Agent input bytes',h['dataPlanBytes'],'equivalent trusted source plan bytes',h['equivalentSourcePlanBytes'],'data-only named alternatives 3, one app score, no agent policy source; data controls and archive pin parity PASS')
  J=R/'sdk/janus';old=pathlib.Path(prior).resolve();project=w/'project';r=run([J,'compose','start','json',project,'--full']);path=r['project']
  before=run([J,'compose','state',path,'--full']);options={'schema':'compose.json/1','write':'starts','metric':'total','order':'min','score':'export default s=>({total:Object.values(s.starts).reduce((a,b)=>a+b,0)})','drafts':{'first':{**before['starts'],'car':4},'second':{**before['starts'],'car':3}}}
  q=run([J,'compose','compare',path,'--stdin','--full'],input=json.dumps(options));assert len(q['quotes'])==3 and q['winner']==2
  assert run([J,'compose','state',path,'--full'])==before
  assert run([old,'compose','replay',path,q['id'],'--full'])['matches']
  a=run([old,'compose','approve',path,q['id'],1,'old-key','--full']);assert a['state']['starts']==options['drafts']['first']
  assert run([J,'compose','recover',path,q['id'],'adopt','old-key','--full'])==a
  b=run([old,'compose','undo',path,q['id'],'back','old-key','--full']);assert b['parent']==a['id'] and b['state']['starts']==before['starts']
  print('Actual CLI stdin direct data, old public launcher replay/explicit adoption/undo, exact current recovery PASS')
if __name__=='__main__':
 if sys.argv[1]=='--lose':asyncio.run(lose(*sys.argv[2:]))
 else:main(sys.argv[1])
