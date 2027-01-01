"""Real native Portal consumer of existing Node Compose decisions, no JS policy execution in the bridge."""
import argparse,copy,json,os,pathlib,shutil,sqlite3,subprocess,sys,tempfile
R=pathlib.Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--portal',required=True,type=pathlib.Path);a=p.parse_args()
P=a.portal.resolve()
SDK=pathlib.Path(os.environ.get('JANUS_DECISION_SDK',R/'sdk')).resolve()
APP=pathlib.Path(os.environ.get('JANUS_DECISION_APP',R/'qa/library.mjs')).resolve()
ORACLE=pathlib.Path(os.environ.get('JANUS_DECISION_ORACLE',R/'qa/library-oracle.json'))
CLIENT=pathlib.Path(os.environ.get('JANUS_DECISION_CLIENT',R/'examples/native-compose-decision/client.portal'))
NODE=shutil.which('node')
LAUNCHER=pathlib.Path(os.environ.get('JANUS_DECISION_LAUNCHER',SDK/'janus')).resolve()
def setup(file):
 with sqlite3.connect(file)as d:
  d.executescript("""PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;
CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
CREATE TABLE branches(id TEXT PRIMARY KEY,revision INTEGER);
CREATE TABLE requests(branch TEXT,id INTEGER,copies INTEGER,priority INTEGER,allocated TEXT,label TEXT,PRIMARY KEY(branch,id));
CREATE TABLE shelf(branch TEXT,id TEXT,capacity INTEGER,PRIMARY KEY(branch,id));
CREATE TABLE audit(v TEXT);
INSERT INTO branches VALUES('east',0),('west',0);
INSERT INTO requests VALUES('east',1,3,9,NULL,'research café'),('east',2,2,4,NULL,'short loan'),('west',1,3,9,'other','tenant');
INSERT INTO shelf VALUES('east','S1',8),('west','S2',8);""")
def run(args,code=0,input=None):
 r=subprocess.run(list(map(str,args)),capture_output=True,timeout=45,input=input)
 assert r.returncode==code,(args,r.returncode,r.stderr[-2000:],r.stdout[-2000:]);return r
def node(file,op,owner,*args):
 r=run([NODE,APP,file,op,owner,*[json.dumps(x)for x in args]])
 return json.loads(r.stdout)
with tempfile.TemporaryDirectory()as td:
 w=pathlib.Path(td);file=w/'library.db';setup(file);db=sqlite3.connect(file,isolation_level=None)
 for n in ('janus.portal','janus_compose_decision.portal'):shutil.copyfile(SDK/n,w/n)
 shutil.copyfile(CLIENT,w/'client.portal');exe=w/'client'
 run([P,'compiler','--edition','graph-v1','build',w/'client.portal','-o',exe])
 config=w/'config.json'
 def set_mode(mode='normal'):
  config.write_text(json.dumps({'schema':'janus.compose-decision/1','transport':'executable','executable':NODE,'args':[str(APP),str(file),mode],'timeoutMs':1500}))
 set_mode()
 expected=json.loads(ORACLE.read_text());owner=node(file,'init','')['owner']
 def native(op,*args,code=0,who=owner):
  r=run([exe,LAUNCHER,config,who,op,*args],code)
  if code:assert not r.stdout;return
  return json.loads(r.stdout)
 def journal():return db.execute("SELECT body FROM janus_projection_journal WHERE resource='library-east'").fetchone()[0]
 def rows():return db.execute("SELECT id,copies,priority,allocated,label FROM requests WHERE branch='east' ORDER BY id").fetchall()
 def vals(s):return [tuple(x[k]for k in ('id','copies','priority','allocated','label'))for x in s['requests']]
 assert native('state')==expected['base'];native('state',code=2,who='wrong-owner')
 r=node(file,'compare',owner);card=native('inspect',r['id']);assert card['winner']==expected['winner'] and card['pin']==r['pin'] and card['owner']==owner
 evidence=native('evidence',r['id']);assert len(evidence['variants'])==3
 a0=native('approve',r['id'],str(expected['index']),'native-choice');assert a0['state']==expected['adopted'] and rows()==vals(expected['adopted'])
 assert a0==node(file,'recover',owner,r['id'],'adopt','native-choice')==native('recover',r['id'],'adopt','native-choice')
 before=journal();native('undo',r['id'],'wrong-parent','native-choice','0'*32,code=2);assert journal()==before and rows()==vals(expected['adopted'])
 u=native('undo',r['id'],'reverse-native','native-choice',a0['id']);assert u['parent']==a0['id'] and u['state']['revision']==expected['undoRevision'] and u==node(file,'recover',owner,r['id'],'undo','reverse-native')
 assert rows()==vals(expected['base'])
 # Stale approval after same-revision ordinary edit.
 r=node(file,'compare',owner);db.execute("UPDATE requests SET copies=4 WHERE branch='east' AND id=1");before=journal();native('approve',r['id'],'2','stale',code=2);assert journal()==before
 r=node(file,'compare',owner);set_mode('before');before=journal();native('approve',r['id'],'2','rollback',code=2);assert journal()==before and db.execute('SELECT count(*) FROM audit').fetchone()[0]==0
 set_mode('after');native('approve',r['id'],'2','lost',code=2)
 set_mode();a1=native('recover',r['id'],'adopt','lost');assert a1==node(file,'recover',owner,r['id'],'adopt','lost')
 native('recover',r['id'],'adopt','wrong-key',code=2)
 # Separate explicit reversal and original receipt parent.
 u1=native('undo',r['id'],'reverse-lost','lost',a1['id']);assert u1['parent']==a1['id'] and u1==node(file,'recover',owner,r['id'],'undo','reverse-lost')
 assert db.execute("SELECT id,allocated FROM requests WHERE branch='west'").fetchall()==[(expected['otherTenant']['id'],expected['otherTenant']['allocated'])]
 # Direct bridge refuses unkeyed/unknown/malformed requests without any receipt update.
 before=journal()
 for req in [b'{"op":"compare","args":[]}\n',b'{"op":"approve","args":["x",1,"key"]}\n',b'{"op":"state","op":"approve","args":[]}\n',b'{"op":"state","args":[]}\n\n']:
  r0=run([LAUNCHER,'compose-decision',config,owner],2,req);assert not r0.stdout and journal()==before
 db.close()
 print('Native Portal library allocation: pinned owner, stored evidence/quotes, explicit nonwinner, exact Node receipts, native reversal, stale/real precommit rollback/real postcommit exit, original recovery and unrelated tenant PASS')

 # Same native bridge/config API on existing actual Node workshop HTTP source.
 import runpy
 http_fixture=pathlib.Path(os.environ.get('JANUS_DECISION_HTTP_FIXTURE',R/'qa/workshop.mjs'))
 http_file=w/'workshop.db';runpy.run_path(str(R/'qa/python-http-storage.py'))['setup'](http_file)
 server=subprocess.Popen([NODE,str(http_fixture),'serve',str(http_file)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 try:
  endpoint=server.stdout.readline().strip()+'/normal'
  def hnode(op,owner,*args):
   return json.loads(run([NODE,http_fixture,op,endpoint,owner,*[json.dumps(x)for x in args]]).stdout)
  howner=hnode('init','')['owner'];config.write_text(json.dumps({'schema':'janus.compose-decision/1','transport':'http','endpoint':endpoint,'headers':{'authorization':'Bearer fixture-workshop-only'},'timeoutMs':1500}))
  h=hnode('compare',howner);card=native('inspect',h['id'],who=howner);assert card['winner']==1
  ha=native('approve',h['id'],'2','native-http',who=howner);assert ha==hnode('recover',howner,h['id'],'adopt','native-http')
  hu=native('undo',h['id'],'undo-http','native-http',ha['id'],who=howner);assert hu==hnode('recover',howner,h['id'],'undo','undo-http')
  print('Same native Portal saved-decision client via trusted loopback HTTP config: exact Node approval/reversal receipts PASS')
 finally:
  server.terminate();server.communicate(timeout=5)
