"""Actual Java21 consumer on the existing supervised registered JSON/SQLite owners."""
import ast,json,os,pathlib,shutil,sqlite3,subprocess,sys,tempfile
R=pathlib.Path(__file__).resolve().parents[2];PY=str(pathlib.Path(sys.executable).resolve())
providers={node.targets[0].id:ast.literal_eval(node.value) for node in ast.parse((R/'qa/native-c-resident.py').read_text()).body if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id in ('JS','PS')}
def run(args,**kw):return subprocess.run(list(map(str,args)),capture_output=True,text=True,timeout=45,**kw)
def ok(p,code=0):assert p.returncode==code,(p.args,p.returncode,p.stdout,p.stderr);return p
def fields(p):return dict(x.split('=',1)for x in p.stderr.strip().split())
with tempfile.TemporaryDirectory(prefix='janus-java-resident-') as td:
 w=pathlib.Path(td);classes=w/'classes';classes.mkdir()
 java=shutil.which('java');node=shutil.which('node');assert java and node
 ok(run([java,R/'qa/java-owner/Compile.java','-d',classes,*sorted((R/'sdk/java/src/janus/storage').glob('*.java')),*sorted((R/'sdk/java/src/janus/client').glob('*.java')),R/'examples/java-resident/ResidentApp.java',R/'qa/java-resident/FrameChecks.java']))
 print(ok(run([java,'-cp',classes,'FrameChecks'])).stdout.strip(),flush=True)
 program=w/'java-client';program.write_text('#!'+PY+'\nimport os,sys\nos.execv('+repr(java)+',['+repr(java)+',"-cp",'+repr(str(classes))+',"ResidentApp",*sys.argv[1:]])\n');program.chmod(0o700)
 launch=w/'janus-launcher';orig=str(R/'sdk/janus');launch.write_text('#!'+PY+'\nimport os,sys\nos.environ["PATH"]='+repr(str(pathlib.Path(node).parent)+':/usr/bin:/bin')+'\nos.execv('+repr(orig)+',['+repr(orig)+',*sys.argv[1:]])\n');launch.chmod(0o700)
 def register(name,store):
  d=w/name;d.mkdir();project=d/'project'
  if store=='json':
   (d/'app.mjs').write_text(providers['JS']);seed=d/'seed.json';seed.write_text(json.dumps(dict(revision=0,free=12,scheduled=0,other='keep')));app='app.mjs'
  else:
   (d/'app.py').write_text(providers['PS']);seed=d/'seed.db';app='app.py'
   with sqlite3.connect(seed) as db:db.executescript("CREATE TABLE repairs(tenant TEXT PRIMARY KEY,revision INTEGER,free INTEGER,scheduled INTEGER,previous INTEGER);INSERT INTO repairs VALUES('A',0,12,0,NULL),('B',0,50,0,NULL);CREATE TABLE notes(v TEXT);INSERT INTO notes VALUES('keep');")
  spec=d/'spec.json';spec.write_text(json.dumps(dict(app=app,store=store,clock='revision',gate='ok',fields={'hours':[1,100]})))
  owner=json.loads(ok(run([launch,'register',project,spec,seed],cwd=d)).stdout)['owner']
  target=d/'target.json';target.write_text(json.dumps(dict(schema='janus.target/1',owner=owner,project=str(project))))
  return d,project,target,owner
 def call(t,o,op,args):
  q=ok(run([launch,'stream',t,o],input=json.dumps(dict(op=op,args=args))+'\n'));ready,reply=q.stdout.splitlines();assert json.loads(ready)=={'ready':True};return json.loads(reply)['result']
 def app(d,t,o,phase,launcher=launch):
  p=run([PY,'-BS',R/'sdk/janus_resident_run.py',launcher,t,o,program,phase],cwd=d)
  assert not p.stdout,(p.args,p.stdout)
  return p
 def verify(d,p,t,o,store,result):
  rid=result['review'];a=call(t,o,'recover',[rid,'adopt','java-approve']);u=call(t,o,'recover',[rid,'undo','java-reverse'])
  assert a['id']==result['adoption'] and u['id']==result['reversal'] and u['parent']==a['id']
  assert a['state']==dict(revision=1,free=9,scheduled=3) and u['state']==dict(revision=2,free=12,scheduled=0)
  assert call(t,o,'state',[])==u['state']
  saved=json.loads((d/'java-resident-intent.json').read_text());assert saved.pop('evidence')['id']==rid;assert saved==dict(target=str(t),owner=o,review=rid,selected=0,adopt='java-approve',undo='java-reverse')
  if store=='sqlite':
   with sqlite3.connect(p/'app.db')as db:
    assert db.execute("SELECT revision,free,scheduled,previous FROM repairs WHERE tenant='B'").fetchone()==(0,50,0,None)
    assert db.execute("SELECT v FROM notes").fetchone()==('keep',)
  else:assert json.loads((p/'app.json').read_text())['data']==dict(revision=2,free=12,scheduled=0,other='keep')
 for store in ('json','sqlite'):
  d,p,t,o=register(store,store)
  ok(app(d,t,'wrong-original-owner','plan'),2);assert not(d/'java-resident-intent.json').exists()
  ok(app(d,t,o,'read'));plan=fields(ok(app(d,t,o,'plan')))
  assert call(t,o,'state',[])==dict(revision=1,free=9,scheduled=3)
  ok(app(d,t,o,'missing'));result=fields(ok(app(d,t,o,'reverse')))
  assert plan=={k:result[k] for k in plan};verify(d,p,t,o,store,result)
  ok(app(d,t,o,'replay'));assert call(t,o,'state',[])==dict(revision=2,free=12,scheduled=0)
  print(store,'real Java supervised explicit nonwinner and original-key separate recovery/reversal; wrong owner, missing receipt, reversed approval rejected PASS',flush=True)
 d,p,t,o=register('reopened','sqlite')
 ok(app(d,t,o,'prepare'));ok(app(d,t,o,'adopt'))
 assert call(t,o,'state',[])==dict(revision=1,free=9,scheduled=3)
 result=fields(ok(app(d,t,o,'reverse')));verify(d,p,t,o,'sqlite',result)
 print('separate process confirmed evidence restored; explicit adoption/recovery/reversal PASS',flush=True)
 d,p,t,o=register('corrupt-saved','sqlite')
 ok(app(d,t,o,'prepare'))
 ip=d/'java-resident-intent.json';saved=json.loads(ip.read_text());saved['evidence']['quotes'][0]['scheduled']=99;ip.write_text(json.dumps(saved))
 ok(app(d,t,o,'adopt'),7)
 assert call(t,o,'state',[])==dict(revision=0,free=12,scheduled=0)
 ok(app(d,t,o,'missing'))
 print('changed persisted display refused on reopen; zero business mutations or receipts PASS',flush=True)
 d,p,t,o=register('stale','sqlite')
 ok(app(d,t,o,'prepare'))
 with sqlite3.connect(p/'app.db')as db:db.execute("UPDATE repairs SET free=11 WHERE tenant='A'")
 ok(app(d,t,o,'adopt'),7)
 assert call(t,o,'state',[])==dict(revision=0,free=11,scheduled=0)
 ok(app(d,t,o,'missing'))
 print('stale independent same-revision SQLite edit: real approval refused, no business mutation or receipt PASS',flush=True)
 for fault in ('review','inputs','resume','resumeInputs','preapprove','index','receipt'):
  d,p,t,o=register(fault,'sqlite');requests=d/'requests.jsonl';proxy=d/'proxy'
  proxy.write_text('#!'+PY+'\n'+f'''import sys,subprocess,json
p=subprocess.Popen([{str(launch)!r},*sys.argv[1:]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
 print(p.stdout.readline().rstrip('\\n'),flush=True)
 for line in sys.stdin:
  q=json.loads(line);open({str(requests)!r},'a').write(line)
  p.stdin.write(line);p.stdin.flush();r=json.loads(p.stdout.readline())
  if {fault!r}=='review' and q['op']=='review':
   v=r['result'];v['quotes'][0],v['quotes'][1]=v['quotes'][1],v['quotes'][0];v['winner']=0
  if {fault!r}=='inputs' and q['op']=='inspect':
   r['result']['inputs'][0]['hours']=7
  if {fault!r}=='resume' and q['op']=='resume':
   r['result']['winner']=0
  if {fault!r}=='resumeInputs' and q['op']=='inspect' and sum(json.loads(x)['op']=='inspect' for x in open({str(requests)!r}))==4:
   r['result']['inputs'][0]['hours']=7
  if {fault!r}=='preapprove' and q['op']=='inspect' and sum(json.loads(x)['op']=='inspect' for x in open({str(requests)!r}))==6:
   r['result']['quotes'][0]['scheduled']=99
  if {fault!r}=='index'  and q['op']=='approveKeyed':
   assert r['result']['index']==0;r['result']['index']=1
  if {fault!r}=='receipt' and q['op']=='inspect' and r.get('result',{{}}).get('adopt'):
   r['result']['adopt']['id']='a'*32
  print(json.dumps(r,separators=(',',':')),flush=True)
finally:
 p.stdin.close();p.wait(timeout=5)
''');proxy.chmod(0o700)
  failed=ok(app(d,t,o,'plan',launcher=proxy),7);assert 'unconfirmed' in failed.stderr
  ops=[json.loads(x)['op']for x in requests.read_text().splitlines()]
  if fault in ('review','inputs','resume','resumeInputs','preapprove'):
   assert 'approveKeyed' not in ops and call(t,o,'state',[])==dict(revision=0,free=12,scheduled=0),ops
   print(fault,'corrupt choice/display rejected predispatch; zero business mutations PASS',flush=True);continue
  assert ops==['state','review','inspect','inspect','inspect','resume','inspect','inspect','inspect','approveKeyed']+(['inspect']if fault=='receipt'else []),ops
  assert call(t,o,'state',[])==dict(revision=1,free=9,scheduled=3)
  result=fields(ok(app(d,t,o,'reverse')));verify(d,p,t,o,'sqlite',result)
  print(fault,'actual committed corrupt response refused; exactly one mutation dispatch, later keyed recovery and reversal PASS',flush=True)
