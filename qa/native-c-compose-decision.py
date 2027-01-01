"""Actual C and C++ consumers of normalized Node maintenance backlog."""
import argparse,json,os,pathlib,shutil,sqlite3,subprocess,tempfile,sys,time,runpy
R=pathlib.Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--source',type=pathlib.Path,default=R);p.add_argument('--launcher',type=pathlib.Path);p.add_argument('--app',type=pathlib.Path);a=p.parse_args()
S=a.source.resolve();LAUNCHER=(a.launcher or S/'sdk/janus').resolve();NODE=shutil.which('node');APP=(a.app or R/'qa/backlog.mjs').resolve()
O=json.loads((R/'qa/backlog-oracle.json').read_text())
def run(args,code=0,input=None):
 r=subprocess.run(list(map(str,args)),capture_output=True,timeout=15,input=input)
 assert r.returncode==code,(args,r.returncode,r.stderr[-2000:],r.stdout[-2000:]);return r
def node(file,op,owner,*args):
 return json.loads(run([NODE,APP,file,op,owner,*[json.dumps(x)for x in args]]).stdout)
def setup(file):
 with sqlite3.connect(file) as d:
  d.executescript("""PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;
CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
CREATE TABLE floors(id TEXT PRIMARY KEY,revision INTEGER);
CREATE TABLE backlog(floor TEXT,id INTEGER,hours INTEGER,urgency INTEGER,technician TEXT,description TEXT,PRIMARY KEY(floor,id));
CREATE TABLE shift(floor TEXT,id TEXT,hours INTEGER,PRIMARY KEY(floor,id));
CREATE TABLE audit(v TEXT);
INSERT INTO floors VALUES('A',0),('B',0);
INSERT INTO backlog VALUES('A',101,4,90,NULL,'lift motor'),('A',102,1,15,NULL,'café door'),('B',101,4,90,'other-crew','tenant');
INSERT INTO shift VALUES('A','crew-7',5),('B','other-crew',5);""")
with tempfile.TemporaryDirectory()as td:
 w=pathlib.Path(td);lib=w/'client'
 run(['sh',S/'native/build.sh',lib])
 for suffix,compiler,standard in [('c','gcc','c11'),('cpp','g++','c++17')]:
  exe=w/suffix
  run([compiler,'-std='+standard,'-I'+str(lib),S/'examples/c-compose-decision'/('client.'+suffix),'-L'+str(lib),'-l:libjanus_local.so.1','-Wl,-rpath,'+str(lib),'-o',exe])
  file=w/(suffix+'.db');setup(file);db=sqlite3.connect(file,isolation_level=None);config=w/(suffix+'.json')
  def mode(m='normal'):
   config.write_text(json.dumps({'schema':'janus.compose-decision/1','transport':'executable','executable':NODE,'args':[str(APP),str(file),m],'timeoutMs':1500}))
  mode();owner=node(file,'init','')['owner']
  def native(op,*args,code=0,who=owner,launcher=LAUNCHER):
   r=run([exe,launcher,config,who,op,*args],code)
   if code:assert not r.stdout;return
   return json.loads(r.stdout)
  def journal():return db.execute("SELECT body FROM janus_projection_journal WHERE resource='maintenance-floor-a'").fetchone()[0]
  def rows():return [list(r)for r in db.execute("SELECT id,hours,urgency,technician,description FROM backlog WHERE floor='A' ORDER BY id")]
  assert native('state')['revision']==0 and rows()==O['base']
  before=journal();native('state',who='wrong-owner',code=4);assert journal()==before
  r=node(file,'compare',owner);h=native('inspect',r['id']);assert h['winner']==O['winner'] and h['pin']==r['pin']
  e=native('evidence',r['id']);assert len(e['variants'])==3
  receipt=native('approve',r['id'],str(O['index']),'chosen');assert rows()==O['adopted']
  assert receipt==node(file,'recover',owner,r['id'],'adopt','chosen')==native('recover',r['id'],'adopt','chosen')
  before=journal();native('undo',r['id'],'wrong-parent','chosen','0'*32,code=4);assert journal()==before and rows()==O['adopted']
  u=native('undo',r['id'],'reversal','chosen',receipt['id']);assert u['parent']==receipt['id'] and u['state']['revision']==O['undoRevision'] and rows()==O['base']
  assert u==node(file,'recover',owner,r['id'],'undo','reversal')==native('recover',r['id'],'undo','reversal')
  r=node(file,'compare',owner);db.execute("UPDATE backlog SET hours=3 WHERE floor='A' AND id=101");before=journal()
  native('approve',r['id'],'2','stale',code=4);assert journal()==before
  r=node(file,'compare',owner);mode('before');before=journal();native('approve',r['id'],'2','before',code=4)
  assert journal()==before and db.execute("SELECT count(*) FROM audit").fetchone()[0]==0
  mode('after');native('approve',r['id'],'2','lost',code=4);assert rows()[1][3]=='crew-7'
  mode();lost=native('recover',r['id'],'adopt','lost');assert lost==node(file,'recover',owner,r['id'],'adopt','lost')
  native('recover',r['id'],'adopt','wrong-key',code=4)
  u=native('undo',r['id'],'undo-lost','lost',lost['id']);assert u['parent']==lost['id']
  assert u==node(file,'recover',owner,r['id'],'undo','undo-lost')
  # Trusted launcher runs real bridge, then corrupts the returned receipt.
  faulty=w/(suffix+'-corrupt.py');faulty.write_text('#!'+sys.executable+'\n'+
   'import sys,json,subprocess\nq=sys.stdin.buffer.read();r=subprocess.run('+repr([str(LAUNCHER)])+
   '+sys.argv[1:],input=q,capture_output=True)\nif r.returncode:sys.exit(r.returncode)\nx=json.loads(r.stdout);x["result"]["input"]["index"]=99;print(json.dumps(x))\n')
  faulty.chmod(0o700)
  r=node(file,'compare',owner);native('approve',r['id'],'2','corrupt',code=4,launcher=faulty)
  assert rows()[1][3]=='crew-7'
  c=native('recover',r['id'],'adopt','corrupt');assert c==node(file,'recover',owner,r['id'],'adopt','corrupt')
  native('undo',r['id'],'undo-corrupt','corrupt',c['id'])
  assert [list(x)for x in db.execute("SELECT id,technician FROM backlog WHERE floor='B'")]==O['other']
  if suffix=='c':
   runpy.run_path(str(R/'qa/native-c-compose-environment.py'))['exercise'](w,lib,LAUNCHER,config,owner,native('state'),journal,run)
   def fake(body):
    f=w/'fake.py';f.write_text('#!'+sys.executable+'\nimport sys,json,time,os\n'+body+'\n');f.chmod(0o700);return f
   # One valid bounded frame after early diagnostic output; no partial ACKs.
   for code,body in [(0,'sys.stderr.write("x"*65536);sys.stderr.flush();sys.stdin.buffer.read();print(json.dumps({"owner":sys.argv[3],"op":"state","result":{"revision":0}}))'),
      (4,'sys.stderr.write("x"*65537);sys.stderr.flush();sys.stdin.buffer.read()'),
      (4,'sys.stdin.buffer.read();print(json.dumps({"owner":"wrong","op":"state","result":{"revision":0}}))'),
      (4,'sys.stdin.buffer.read();print(json.dumps({"owner":sys.argv[3],"op":"state","result":{"revision":0}}));print("{}")'),
      (4,'sys.stdin.buffer.read();sys.stdout.write("{");sys.stdout.flush()'),
      (4,'sys.stdin.buffer.read();print(json.dumps({"owner":sys.argv[3],"op":"state","result":{"revision":0}}));sys.exit(3)'),
      (4,'sys.stdin.buffer.read();sys.stdout.write("x"*1048577);sys.stdout.flush()')]:
    native('state',code=code,launcher=fake(body))
   start=time.monotonic();native('state',code=4,launcher=fake('sys.stdin.buffer.read();print(json.dumps({"owner":sys.argv[3],"op":"state","result":{"revision":0}}),flush=True);time.sleep(60)'))
   elapsed=time.monotonic()-start;assert 4.5<=elapsed<8,elapsed
   print('real bounded child controls: concurrent diagnostics, cap, owner, frame, partial, nonzero exit and deadline',round(elapsed,3))
  db.close();print(suffix,'real backlog: explicit nonwinner, owner, exact quote/receipt, wrong parent, stale, real trigger rollback, commit then exit91, exact recovery and undo, unrelated owner PASS')
