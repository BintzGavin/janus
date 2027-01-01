"""Actual native Python/Node owners share one SQLite document/receipt row."""
import json,os,pathlib,sqlite3,subprocess,sys,tempfile,types
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sdk'))
from janus import bind_sqlite_document,document_provider
from janus_document import SQLiteDocumentStore
app=types.SimpleNamespace(
 view=lambda s:dict(revision=s['revision'],stock=s['stock'],notes=s['notes']),
 quote=lambda s,x:dict(ok=type(x['units'])is int and 0<x['units']<=s['stock'],ship=x['units'],remaining=s['stock']-x['units']),
 apply=lambda s,x:s.update(previous=s['stock'],stock=s['stock']-x['units'],revision=s['revision']+1),
 undo=lambda s:s.update(stock=s.pop('previous'),revision=s['revision']+1)
)
def node(file,id,op,*args,exit=0):
 r=subprocess.run(['node',str(ROOT/'qa/sqlite-document-cross.mjs'),str(file),id,op,*map(json.dumps,args)],capture_output=True,text=True,timeout=15)
 assert r.returncode==exit,(op,r.stderr,r.stdout)
 if exit:assert not r.stdout;return
 return json.loads(r.stdout)
def fail(fn,match):
 try:fn()
 except ValueError as e:assert match in str(e),e
 else:raise AssertionError('expected rejection: '+match)
def main():
 with tempfile.TemporaryDirectory()as tmp:
  file=pathlib.Path(tmp)/'app.db'
  with sqlite3.connect(file)as db:
   db.executescript('PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;CREATE TABLE documents(id TEXT PRIMARY KEY,body TEXT NOT NULL);CREATE TABLE orders(id INTEGER PRIMARY KEY,status TEXT);INSERT INTO orders VALUES(1,"pending")')
   for id in ('node-first','python-first','null-meta','drift'):
    state=dict(revision=0,stock=10,notes='café 😀')
    if id=='null-meta':state['_janus']=None
    db.execute('INSERT INTO documents VALUES(?,?)',(id,json.dumps(state)))
  def bind(db,id,create=False,contract='inventory/1'):
   return bind_sqlite_document(db,app,table='documents',id=id,contract=contract,create=create)
  def text(db,id):return db.execute('SELECT body FROM documents WHERE id=?',(id,)).fetchone()[0]
  with sqlite3.connect(file)as a,sqlite3.connect(file)as b:
   key='node-first';owner=node(file,key,'init')['owner']
   s=bind(a,key);assert s.owner==owner
   # Python creates real review and Node adopts. Exact canonical hash crosses runtimes.
   review=s.review([dict(units=2),dict(units=7),dict(units=14)],'ship')
   assert review['winner']==1 and s.state()['stock']==10
   adopted=node(file,key,'approveKeyed',review['id'],1,'node-apply')
   assert adopted['status']=='adopted'
   receipt=s.recover(review['id'],'adopt','node-apply');assert receipt['state']['stock']==3
   assert node(file,key,'inspect',review['id'])==s.inspect(review['id'])
   undo=s.undo_keyed(review['id'],'py-undo','node-apply')
   assert undo['status']=='reversed' and s.state()['revision']==2
   assert node(file,key,'inspect',review['id'])['undo']==s.recover(review['id'],'undo','py-undo')
   s.close()
   key='python-first';s=bind(a,key,True)
   # Node creates; Python applies; Node reads exact cross-language evidence.
   review=node(file,key,'review',[dict(units=3),dict(units=5)],'ship','max')
   assert s.inspect(review['id'])['owner']==s.owner
   s.approve_keyed(review['id'],1,'py-apply')
   assert node(file,key,'inspect',review['id'])['adopt']==s.recover(review['id'],'adopt','py-apply')
   node(file,key,'undoKeyed',review['id'],'node-undo','py-apply')
   assert s.state()==dict(revision=2,stock=10,notes='café 😀')
   # Actual committed child exits without reply, Python recovers same key.
   review=s.review([dict(units=2),dict(units=3)],'ship')
   node(file,key,'approveKeyed',review['id'],1,'lost-child',exit=17)
   receipt=s.recover(review['id'],'adopt','lost-child')
   assert receipt['state']['revision']==3 and receipt['state']['stock']==7
   assert s.approve_keyed(review['id'],1,'lost-child')['receipt']==receipt['id']
   assert s.state()['revision']==3
   fail(lambda:s.approve_keyed(review['id'],1,'different'),'already decided')
   s.undo_keyed(review['id'],'reversed-child','lost-child')
   assert s.state()['stock']==10 and s.state()['revision']==4
   review=node(file,key,'review',[dict(units=4),dict(units=6)],'ship','max')
   child=subprocess.run([sys.executable,'-BS',__file__,'child',str(file),key,review['id']],capture_output=True,text=True,timeout=15)
   assert child.returncode==17 and not child.stdout,(child.stdout,child.stderr)
   inspected=node(file,key,'inspect',review['id'])
   assert inspected['requests']['adopt']=='lost-python' and inspected['adopt']['state']['stock']==4
   assert inspected['adopt']['state']['revision']==5
   assert node(file,key,'approveKeyed',review['id'],1,'lost-python')['receipt']==inspected['adopt']['id']
   assert s.recover(review['id'],'adopt','lost-python')==inspected['adopt']
   s.undo_keyed(review['id'],'reverse-python','lost-python')
   assert s.state()['stock']==10 and s.state()['revision']==6
   s.close()
   # App-owned separate rows; ordinary other table unchanged.
   assert a.execute('SELECT * FROM orders').fetchall()==[(1,'pending')]
   assert json.loads(text(a,'node-first'))['stock']==10
   fail(lambda:bind(a,'null-meta',True),'already enabled')
   fail(lambda:bind(a,'python-first',True),'already enabled')
   fail(lambda:bind(a,'python-first',contract='wrong'),'wrong document owner')
   # Real two-connection same-revision compare-and-swap conflict and failed provider review.
   s=bind(a,'drift',True);s.close()
   store=SQLiteDocumentStore(a,'documents','drift')
   before=store.read()
   doc=json.loads(text(b,'drift'));doc['notes']='changed by application'
   with b:b.execute('UPDATE documents SET body=? WHERE id=?',(json.dumps(doc),'drift'))
   assert not store.commit(before,dict(state={**before['state'],'stock':0},meta=before['meta']))
   assert json.loads(text(a,'drift'))['stock']==10
   calls=[]
   class Racing:
    read=store.read
    def commit(self,prior,next):
     calls.append(1)
     doc=json.loads(text(b,'drift'));doc['notes']='changed another time'
     with b:b.execute('UPDATE documents SET body=? WHERE id=?',(json.dumps(doc),'drift'))
     return store.commit(prior,next)
   with document_provider(Racing(),app,contract='inventory/1')as s:
    history=s.history()
    fail(lambda:s.review([dict(units=1)],'ship'),'document changed')
    assert calls==[1]and s.history()==history and s.state()['notes']=='changed another time'
   a.execute('BEGIN')
   fail(store.read,'idle');assert a.in_transaction;a.execute('ROLLBACK')
   # A genuine application SQL trigger must not silently publish a second row.
   a.execute("CREATE TRIGGER side_effect AFTER UPDATE OF body ON documents WHEN NEW.id='drift' BEGIN UPDATE orders SET status='changed' WHERE id=1; END")
   before=text(a,'drift');prior=store.read()
   fail(lambda:store.commit(prior,dict(state={**prior['state'],'stock':2},meta=prior['meta'])),'changed other SQLite rows')
   with bind(a,'drift')as s:fail(lambda:s.review([dict(units=1)],'ship'),'changed other SQLite rows')
   node(file,'drift','review',[dict(units=1)],'ship','max',exit=1)
   assert text(a,'drift')==before and a.execute('SELECT * FROM orders').fetchall()==[(1,'pending')] and not a.in_transaction
   # Explicit OR ABORT must override an ordinary table's default REPLACE
   # policy; its auxiliary deletes are excluded from total_changes().
   a.execute('CREATE TABLE collision(id TEXT PRIMARY KEY,body TEXT UNIQUE ON CONFLICT REPLACE)')
   with a:a.execute('INSERT INTO collision VALUES(?,?)',('a',json.dumps(dict(revision=0,stock=10,notes='café 😀'))))
   with bind_sqlite_document(a,app,table='collision',id='a',contract='inventory/1',create=True)as s:
    original=a.execute("SELECT body FROM collision WHERE id='a'").fetchone()[0]
    target=json.loads(original);target['revision']+=1;target['_janus']['serial']+=1
    other=json.dumps(target,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    with a:a.execute('INSERT INTO collision VALUES(?,?)',('b',other))
    try:s.update(lambda state:state.update(revision=state['revision']+1))
    except sqlite3.IntegrityError:pass
    else:raise AssertionError('unexpected REPLACE deletion')
    assert a.execute('SELECT id,body FROM collision ORDER BY id').fetchall()==[('a',original),('b',other)]
    assert not a.in_transaction
   print('Native Node ↔ Python bidirectional review/adopt/recovery/undo, real lost reply child, shared Unicode state, independent rows, two-connection CAS and enrollment/transaction controls PASS')
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='child':
  db=sqlite3.connect(sys.argv[2])
  s=bind_sqlite_document(db,app,table='documents',id=sys.argv[3],contract='inventory/1')
  s.approve_keyed(sys.argv[4],1,'lost-python')
  os._exit(17)
 main()
