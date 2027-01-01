#!/usr/bin/env python3
"""Actual dependency-free Rust resident/one-shot warehouse workflows; test-only command spool."""
import json,os,pathlib,shlex,shutil,signal,sqlite3,statistics,subprocess,sys,tempfile,time
R=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'sdk'));import janus
cargo=pathlib.Path(sys.argv[1]).resolve();node=pathlib.Path(shutil.which('node')).resolve();PY=str(pathlib.Path(sys.executable).resolve());SDK=R/'sdk/janus'
with tempfile.TemporaryDirectory(prefix='janus-rust-resident-')as td:
 w=pathlib.Path(td);build=w/'build';env=dict(os.environ,RUSTC=str(cargo.parent/'rustc'),CARGO_HOME=str(w/'cargo-home'),RUSTFLAGS='-D warnings');manifest=R/'sdk/rust/Cargo.toml'
 for cmd in ('test','build'):
  args=[str(cargo),cmd,'--offline','--locked','--manifest-path',str(manifest),'--target-dir',str(build)]
  if cmd=='build':args+=['--release','--example','resident']
  subprocess.run(args,env=env,check=True,timeout=90)
 exe=build/'release/examples/resident';log=w/'launch.log';launcher=w/'launcher'
 launcher.write_text('#!/bin/sh\nprintf "launch\\n" >> '+shlex.quote(str(log))+'\nPATH='+shlex.quote(str(node.parent)+':/usr/bin:/bin')+'\nexport PATH\nexec '+shlex.quote(str(SDK))+' "$@"\n');launcher.chmod(0o700)
 RUN=[PY,'-BS',str(R/'sdk/janus_resident_run.py')]
 def register(name,kind):
  d=w/name;d.mkdir();proj=d/'project';spec=R/'examples/native-warehouse'/('spec-json.json'if kind=='json'else'spec-sqlite.json')
  if kind=='json':seed=d/'seed.json';seed.write_text(json.dumps({'revision':0,'stock':12,'shipped':0,'unrelated':'keep'}))
  else:
   seed=d/'seed.db'
   with sqlite3.connect(seed)as db:db.executescript('CREATE TABLE inventory(revision INTEGER NOT NULL,stock INTEGER NOT NULL,shipped INTEGER NOT NULL);INSERT INTO inventory VALUES(0,12,0);CREATE TABLE prior(stock INTEGER NOT NULL,shipped INTEGER NOT NULL);CREATE TABLE unrelated(v TEXT NOT NULL);INSERT INTO unrelated VALUES("keep");')
  owner=janus.register(proj,spec,seed)['owner'];target=d/'target.json';target.write_text(json.dumps({'schema':'janus.target/1','owner':owner,'project':str(proj)}));spool=d/'spool';spool.mkdir();return target,owner,proj,spool
 def start(t,o,d,mode,l=launcher):
  cmd=[*RUN,str(l),str(t),o,str(exe),str(d)]if mode=='resident'else[str(exe),str(t),o,str(d),str(l)]
  return subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
 def put(d,i,*args):
  q=d/f'call-{i}.tmp';q.write_text('\t'.join(map(str,args))+'\n');q.replace(d/f'call-{i}')
 def step(p,d,i,*args):
  put(d,i,*args);reply=d/f'reply-{i}';until=time.monotonic()+10
  while not reply.exists():
   assert p.poll()is None and time.monotonic()<until,('missing reply',i,args,p.poll());time.sleep(.002)
  tag,raw=reply.read_text().rstrip('\n').split('\t',1);assert tag=='ok',(args,raw);return json.loads(raw)
 def stop(p):
  if p.poll()is None:
   p.terminate()
   try:p.wait(timeout=8)
   except subprocess.TimeoutExpired:
    os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=2)
 def oracle(t,o,proj,kind,rid,ad,un):
  with janus.client(t)as c:
   assert c.owner==o and c.recover(rid,'adopt','approved')==ad and c.recover(rid,'undo','reversed')==un and c.state()=={'revision':2,'stock':12,'shipped':0}
  if kind=='json':assert json.loads((proj/'app.json').read_text())['data']=={'revision':2,'stock':12,'shipped':0,'unrelated':'keep'}
  else:
   with sqlite3.connect(proj/'app.db')as db:assert db.execute('SELECT * FROM inventory').fetchone()==(2,12,0) and db.execute('SELECT v FROM unrelated').fetchone()==('keep',)
 choices=json.dumps([{'units':3},{'units':7},{'units':13}],separators=(',',':'));seed_state={'revision':0,'stock':12,'shipped':0}
 def lifecycle(kind,mode,i):
  t,o,proj,d=register(f'{kind}-{mode}-{i}',kind);log.write_text('');clock=time.monotonic();p=start(t,o,d,mode)
  try:
   assert step(p,d,0,'state')==seed_state;review=step(p,d,1,'review',choices,'fulfill','max');rid=review['id'];assert review['winner']==1 and review['quotes'][0]['ok']and not review['quotes'][2]['ok']
   assert step(p,d,2,'inspect',rid)['id']==step(p,d,3,'resume')['id']==rid;assert step(p,d,4,'state')==seed_state
   chosen=step(p,d,5,'approve',rid,0,'approved');ad=step(p,d,6,'recover',rid,'adopt','approved');assert chosen['index']==0 and ad['id']==builtins_receipt(chosen)and ad['state']=={'revision':1,'stock':9,'shipped':3}
   reversed=step(p,d,7,'undo',rid,'reversed','approved');un=step(p,d,8,'recover',rid,'undo','reversed');assert un['id']==builtins_receipt(reversed)and un['parent']==ad['id'];assert step(p,d,9,'state')==un['state']=={'revision':2,'stock':12,'shipped':0}
   put(d,10,'stop');out,err=p.communicate(timeout=10);assert p.returncode==0,(out,err);elapsed=(time.monotonic()-clock)*1000;assert len(log.read_text().splitlines())==(1 if mode=='resident'else 10);oracle(t,o,proj,kind,rid,ad,un);print(kind,mode,round(elapsed,1),'ms',flush=True);return elapsed
  finally:stop(p)
 def builtins_receipt(result):
  return result['receipt']
 for kind in ('json','sqlite'):
  timings={'resident':[],'oneshot':[]}
  for i in range(3):
   for mode in (('resident','oneshot')if i%2==0 else('oneshot','resident')):timings[mode].append(lifecycle(kind,mode,i))
  print(kind,'median ms',{k:round(statistics.median(v),1)for k,v in timings.items()})
 # Bad response after genuine mutation: supervisor must refuse envelope; exact keyed recovery from original owner.
 t,o,proj,d=register('fault','sqlite');record=w/'fault-requests';committed=w/'fault-committed';bad=w/'fault.py'
 bad.write_text('#!'+PY+'\n'+f'''import sys,subprocess,json
p=subprocess.Popen([{str(launcher)!r},*sys.argv[1:]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
 print(p.stdout.readline().rstrip('\\n'),flush=True)
 for line in sys.stdin:
  q=json.loads(line)
  with open({str(record)!r},'a')as f:f.write(line)
  p.stdin.write(line);p.stdin.flush();reply=p.stdout.readline()
  if q['op']=='approveKeyed':
   open({str(committed)!r},'w').write(reply);r=json.loads(reply);r['unexpected']=True;reply=json.dumps(r,separators=(',',':'))+'\\n'
  print(reply.rstrip('\\n'),flush=True)
finally:
 p.stdin.close();p.wait(timeout=5)
''');bad.chmod(0o700)
 p=start(t,o,d,'resident',bad)
 try:
  rid=step(p,d,0,'review',choices,'fulfill','max')['id'];put(d,1,'approve',rid,0,'lost-approval');out,err=p.communicate(timeout=12);assert p.returncode==2 and b'No retry.'in err and not(d/'reply-1').exists();assert [json.loads(x)['op']for x in record.read_text().splitlines()]==['review','approveKeyed']
 finally:stop(p)
 with janus.client(t)as c:
  recovered=c.recover(rid,'adopt','lost-approval');assert recovered['id']==json.loads(committed.read_text())['result']['receipt']and recovered['state']=={'revision':1,'stock':9,'shipped':3};assert c.state()==recovered['state']
 print('committed malformed envelope refused; original owner receipt recovered without resend',flush=True)
