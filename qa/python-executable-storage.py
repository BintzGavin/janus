"""Ordinary cross-runtime clinic allocation via existing executable storage wire."""
import asyncio,json,os,pathlib,shutil,sqlite3,subprocess,sys,tempfile,time
R=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_EXECUTABLE')=='1':
 from swirlcreative_janus_source.janus_executable_store import ExecutableDocumentStore
 from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
 from swirlcreative_janus_source.janus_async_document import CommitUncertain
else:
 sys.path.insert(0,str(R/'sdk'))
 from janus_executable_store import ExecutableDocumentStore
 from compose_async_document_client import async_compose_document_client
 from janus_async_document import CommitUncertain
NODE=shutil.which('node')
APP=pathlib.Path(os.environ.get('JANUS_EXECUTABLE_FIXTURE',R/'examples/executable-storage/appointments/app.mjs'))
def setup(file):
 with sqlite3.connect(file)as db:
  db.executescript("""PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;
CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
CREATE TABLE clinics(id TEXT PRIMARY KEY,revision INTEGER);
CREATE TABLE visits(clinic TEXT,id TEXT,minutes INTEGER,priority INTEGER,slot TEXT,label TEXT,PRIMARY KEY(clinic,id));
CREATE TABLE slots(clinic TEXT,id TEXT,minutes INTEGER,PRIMARY KEY(clinic,id));
CREATE TABLE audit(v TEXT);
INSERT INTO clinics VALUES('north',0),('south',0);
INSERT INTO visits VALUES('north','A',20,9,NULL,'urgent café'),('north','B',10,3,NULL,'short'),('south','A',20,9,'untouched','tenant');
INSERT INTO slots VALUES('north','09:00',30),('south','10:00',30);""")
async def reject(awaitable,match,cls=Exception):
 try:await awaitable
 except cls as e:assert match in str(e),(match,e)
 else:raise AssertionError('expected '+match)
def node(file,op,owner,*args):
 r=subprocess.run([NODE,str(APP),str(file),op,owner,*[json.dumps(x)for x in args]],capture_output=True,text=True,timeout=20)
 assert r.returncode==0,(op,r.returncode,r.stderr)
 return json.loads(r.stdout)
async def lifecycle(file):
 setup(file);db=sqlite3.connect(file,isolation_level=None)
 def provider(mode='normal'):return ExecutableDocumentStore(NODE,[str(APP),str(file),mode])
 def ordinary():return db.execute("SELECT id,minutes,priority,slot,label FROM visits WHERE clinic='north' ORDER BY id").fetchall()
 def foreign():return db.execute("SELECT * FROM visits WHERE clinic='south'").fetchall()
 def journal():return db.execute("SELECT body FROM janus_projection_journal WHERE resource='clinic-north'").fetchone()[0]
 expected=[('A',20,9,None,'urgent café'),('B',10,3,None,'short')];untouched=foreign()
 owner=node(file,'init','')['owner'];store=provider()
 async def open_(mode='normal'):return await async_compose_document_client(provider(mode),owner=owner)
 await reject(async_compose_document_client(store,owner='wrong'),'different document owner')
 s=await open_();r=node(file,'compare',owner);assert r['winner']==1 and ordinary()==expected
 # Independent ordinary edit without revision; saved card stale, review remains.
 db.execute("UPDATE visits SET minutes=21 WHERE clinic='north' AND id='A'")
 await reject(s.approve(r['id'],2,'stale'),'changed')
 expected[0]=('A',21,9,None,'urgent café')
 r=node(file,'compare',owner);s.close()
 # A separate native writer changes exact projection between read and commit.
 class Race:
  read=store.read
  async def commit(self,p,n):
   db.execute("UPDATE visits SET minutes=22 WHERE clinic='north' AND id='A'")
   return await store.commit(p,n)
 s=await async_compose_document_client(Race(),owner=owner)
 before=journal();await reject(s.approve(r['id'],2,'race'),'document changed');assert journal()==before
 expected[0]=('A',22,9,None,'urgent café');s.close();r=node(file,'compare',owner)
 # Real trigger failure after attempted row update, no publication.
 s=await open_('before');before=journal();await reject(s.approve(r['id'],2,'before'),'uncertain',CommitUncertain)
 assert journal()==before and ordinary()==expected and db.execute('SELECT count(*) FROM audit').fetchone()[0]==0
 await reject(s.recover(r['id'],'adopt','before'),'no matching');await reject(s.approve(r['id'],2,'retry'),'uncertain');s.close()
 # Native child exits after actual COMMIT and before ACK.
 s=await open_('after');await reject(s.approve(r['id'],2,'py-choice'),'uncertain',CommitUncertain)
 receipt=await s.recover(r['id'],'adopt','py-choice');assert receipt['input']['index']==2 and receipt==node(file,'recover',owner,r['id'],'adopt','py-choice')
 assert ordinary()==[expected[0],('B',10,3,'09:00','short')]
 await reject(s.undo(r['id'],'forbidden','py-choice'),'uncertain');s.close()
 s=await open_();assert await s.recover(r['id'],'adopt','py-choice')==receipt
 u=await s.undo(r['id'],'reverse','py-choice');assert u['parent']==receipt['id'] and u==node(file,'recover',owner,r['id'],'undo','reverse') and ordinary()==expected;s.close()
 # Real committed partial response is also unknown, not false.
 r=node(file,'compare',owner);s=await open_('partial');await reject(s.approve(r['id'],1,'partial'),'uncertain',CommitUncertain)
 a=await s.recover(r['id'],'adopt','partial');assert ordinary()==[('A',22,9,'09:00','urgent café'),expected[1]]
 s.close();s=await open_();await s.undo(r['id'],'reverse-partial','partial');assert ordinary()==expected and foreign()==untouched
 s.close()
 # Cancellation after the real business mutation, while the producer is delaying ACK.
 r=node(file,'compare',owner);s=await open_('pause-after');task=asyncio.create_task(s.approve(r['id'],2,'cancel-committed'))
 for _ in range(300):
  if ordinary()[1][3]=='09:00':break
  await asyncio.sleep(.01)
 assert ordinary()[1][3]=='09:00'
 task.cancel()
 try:await task
 except asyncio.CancelledError as e:assert e.owner==owner
 else:raise AssertionError('expected postcommit cancellation')
 await reject(s.undo(r['id'],'blocked','cancel-committed'),'uncertain')
 recovered=await s.recover(r['id'],'adopt','cancel-committed');assert recovered==node(file,'recover',owner,r['id'],'adopt','cancel-committed')
 s.close();s=await open_();await s.undo(r['id'],'reverse-cancel','cancel-committed');assert ordinary()==expected and foreign()==untouched
 s.close();db.close()
 print('Native clinic: independent Node compare and Python explicit nonwinner, stale and CAS, rollback, actual after-COMMIT exit/partial/cancelled ACK, quarantine, exact original-key recovery/undo, distinct tenant PASS')
async def controls(root):
 def store(source,timeout=5000):return ExecutableDocumentStore(sys.executable,['-c',source],timeout_ms=timeout)
 for bad in [b'{"result":false,"result":true}\n',b'{"result":{"state":{"revision":0,"revision":1}}}\n',b'{"result":{"state":{"revision":0},"token":-0}}\n',b'{"result":{"state":{"revision":0},"token":-1e-999}}\n',b'{"result":{"state":{}}}\r\n',b'{"result":{"state":{}}}\n\n',b'{"result":true}',b'\xff\n']:
  await reject(store(f'import sys;sys.stdin.buffer.read();sys.stdout.buffer.write({bad!r})').read(),'') 
 await reject(store('import sys;sys.stdin.buffer.read();sys.stdout.buffer.write(b"x"*(8*1024*1024+1))').read(),'exceeds')
 await reject(store('import sys;sys.stdin.buffer.read();sys.stderr.buffer.write(b"x"*(64*1024+1))').read(),'exceed')
 # Child pid recorded solely to verify cleanup; no external effects.
 pidfile=root/'pid';source=f'import sys,os,time;sys.stdin.buffer.read();open({str(pidfile)!r},"w").write(str(os.getpid()));time.sleep(10)'
 t=time.monotonic();await reject(store(source,200).read(),'deadline',TimeoutError);assert time.monotonic()-t<2
 pid=int(pidfile.read_text())
 try:os.kill(pid,0)
 except ProcessLookupError:pass
 else:raise AssertionError('deadline child still exists')
 pidfile.unlink();task=asyncio.create_task(store(source).read())
 for _ in range(100):
  if pidfile.exists():break
  await asyncio.sleep(.01)
 assert pidfile.exists();pid=int(pidfile.read_text());task.cancel()
 try:await task
 except asyncio.CancelledError:pass
 else:raise AssertionError('cancellation not propagated')
 try:os.kill(pid,0)
 except ProcessLookupError:pass
 else:raise AssertionError('cancelled child still exists')
 # Valid false is definite, nonboolean reply is not. Opaque token preserved.
 good=store('import sys;sys.stdin.buffer.read();print(\'{"result":false}\')')
 assert await good.commit({'state':{}},{'state':{},'meta':{}})is False
 await reject(store('import sys;sys.stdin.buffer.read();print(\'{"result":1}\')').commit({'state':{}},{'state':{},'meta':{}}),'did not confirm')
 # A substantial request while the child fills both pipes, then waits for EOF.
 source='import sys,json;sys.stderr.buffer.write(b"x"*65536);sys.stderr.flush();sys.stdout.write(" "*262144);sys.stdout.flush();r=json.loads(sys.stdin.buffer.read());assert len(r["args"][0]["token"])==262144;print(\'{"result":true}\')'
 assert await store(source).commit({'state':{},'token':'x'*262144},{'state':{},'meta':{}}) is True
 marker=root/'unexpected-process'
 source=f'import pathlib;pathlib.Path({str(marker)!r}).touch()'
 await reject(store(source).commit({'state':{},'token':'x'*(8*1024*1024)},{'state':{},'meta':{}}),'request exceeds')
 assert not marker.exists()
 print('Native transport bad frames, duplicate nested/outer, signed-zero identity, caps, deadline/direct reap, cancellation/direct reap and boolean ACK, concurrent pipes/request cap PASS')
async def main():
 with tempfile.TemporaryDirectory()as td:
  root=pathlib.Path(td);await lifecycle(root/'clinic.db');await controls(root)
if __name__=='__main__':asyncio.run(main())
