#!/usr/bin/env python3
"""Actual native typed Rust warehouse lifecycle and committed-reply recovery."""
import argparse,json,os,pathlib,shlex,shutil,signal,sqlite3,statistics,subprocess,sys,tempfile,time
R=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'sdk'));import janus
p=argparse.ArgumentParser();p.add_argument('--cargo',required=True,type=pathlib.Path);p.add_argument('--cargo-home',type=pathlib.Path);a=p.parse_args();cargo=a.cargo.resolve();node=pathlib.Path(shutil.which('node')).resolve();PY=str(pathlib.Path(sys.executable).resolve());SDK=R/'sdk/janus'
with tempfile.TemporaryDirectory(prefix='janus-rust-typed-')as td:
 w=pathlib.Path(td);build=w/'build';env=dict(os.environ,RUSTC=str(cargo.parent/'rustc'),RUSTFLAGS='-D warnings');manifest=R/'sdk/rust/typed/Cargo.toml'
 if a.cargo_home:env['CARGO_HOME']=str(a.cargo_home.resolve())
 for cmd in ('test','build'):
  args=[str(cargo),cmd,'--offline','--locked','--manifest-path',str(manifest),'--target-dir',str(build)]
  if cmd=='build':args+=['--release','--example','warehouse']
  subprocess.run(args,env=env,check=True,timeout=180)
 exe=build/'release/examples/warehouse';log=w/'launch.log';launcher=w/'launcher'
 launcher.write_text('#!/bin/sh\nprintf "launch\\n" >> '+shlex.quote(str(log))+'\nPATH='+shlex.quote(str(node.parent)+':/usr/bin:/bin')+'\nexport PATH\nexec '+shlex.quote(str(SDK))+' "$@"\n');launcher.chmod(0o700)
 RUN=[PY,'-BS',str(R/'sdk/janus_resident_run.py')]
 def register(name,kind):
  d=w/name;d.mkdir();proj=d/'project';spec=R/'examples/native-warehouse'/('spec-json.json'if kind=='json'else'spec-sqlite.json')
  if kind=='json':seed=d/'seed.json';seed.write_text(json.dumps({'revision':0,'stock':12,'shipped':0,'unrelated':'keep'}))
  else:
   seed=d/'seed.db'
   with sqlite3.connect(seed)as db:db.executescript('CREATE TABLE inventory(revision INTEGER NOT NULL,stock INTEGER NOT NULL,shipped INTEGER NOT NULL);INSERT INTO inventory VALUES(0,12,0);CREATE TABLE prior(stock INTEGER NOT NULL,shipped INTEGER NOT NULL);CREATE TABLE unrelated(v TEXT NOT NULL);INSERT INTO unrelated VALUES("keep");')
  owner=janus.register(proj,spec,seed)['owner'];target=d/'target.json';target.write_text(json.dumps({'schema':'janus.target/1','owner':owner,'project':str(proj)}));return target,owner,proj
 def execute(t,o,mode,l=launcher):
  cmd=[*RUN,str(l),str(t),o,str(exe)]if mode=='resident'else[str(exe),str(t),o,str(l)];start=time.monotonic();child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
  try:out,err=child.communicate(timeout=30)
  except subprocess.TimeoutExpired:
   child.terminate()
   try:child.communicate(timeout=8)
   except subprocess.TimeoutExpired:
    os.killpg(child.pid,signal.SIGKILL);child.communicate(timeout=2)
   raise
  return child.returncode,out,err,(time.monotonic()-start)*1000
 def stored(proj,kind,revision,stock,shipped):
  if kind=='json':assert json.loads((proj/'app.json').read_text())['data']=={'revision':revision,'stock':stock,'shipped':shipped,'unrelated':'keep'}
  else:
   with sqlite3.connect(proj/'app.db')as db:assert db.execute('SELECT * FROM inventory').fetchone()==(revision,stock,shipped) and db.execute('SELECT v FROM unrelated').fetchone()==('keep',)
 def lifecycle(kind,mode,i):
  t,o,proj=register(f'{kind}-{mode}-{i}',kind);log.write_text('');code,out,err,elapsed=execute(t,o,mode);assert code==0 and not out,(code,out,err);assert len(log.read_text().splitlines())==(1 if mode=='resident'else 10)
  result=json.loads(err);rid=result['review'];ad=json.loads(result['adoption']);un=json.loads(result['reversal']);assert un['parent']==ad['id']and result['final']=={'revision':2,'stock':12,'shipped':0}
  with janus.client(t)as c:assert c.owner==o and c.recover(rid,'adopt','approved')==ad and c.recover(rid,'undo','reversed')==un and c.state()==result['final']
  stored(proj,kind,2,12,0);print(kind,mode,round(elapsed,1),'ms exact typed receipts',flush=True);return elapsed
 for kind in ('json','sqlite'):
  samples={'resident':[],'oneshot':[]}
  for i in range(3):
   for mode in (('resident','oneshot')if i%2==0 else('oneshot','resident')):samples[mode].append(lifecycle(kind,mode,i))
  print(kind,'median ms',{k:round(statistics.median(v),1)for k,v in samples.items()},flush=True)
 # Wrong selected, wrong internal receipt key, duplicate selected field: all after real commit.
 for mode in ('resident','oneshot'):
  for fault in ('index','receipt','duplicate'):
   t,o,proj=register(f'fault-{mode}-{fault}','sqlite');requests=w/f'requests-{mode}-{fault}';confirmed=w/f'confirmed-{mode}-{fault}';bad=w/f'bad-{mode}-{fault}.py'
   bad.write_text('#!'+PY+'\n'+f'''import sys,subprocess,json
p=subprocess.Popen([{str(launcher)!r},*sys.argv[1:]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
 print(p.stdout.readline().rstrip('\\n'),flush=True)
 for line in sys.stdin:
  q=json.loads(line)
  with open({str(requests)!r},'a')as f:f.write(line)
  p.stdin.write(line);p.stdin.flush();reply=p.stdout.readline()
  if ({fault!r} in ('index','duplicate') and q['op']=='approveKeyed')or({fault!r}=='receipt' and q['op']=='recover' and q['args'][1]=='adopt'):
   open({str(confirmed)!r},'w').write(reply);r=json.loads(reply)
   if {fault!r}=='index':assert r['result']['index']==0;r['result']['index']=1;reply=json.dumps(r,separators=(',',':'))+'\\n'
   elif {fault!r}=='receipt':r['result']['key']='wrong-but-nonempty';reply=json.dumps(r,separators=(',',':'))+'\\n'
   else:
    body=json.dumps(r['result'],separators=(',',':'));assert r['result']['index']==0;reply=chr(123)+'"result":'+body[:-1]+',"index":1'+chr(125)*2+'\\n'
  print(reply.rstrip('\\n'),flush=True)
finally:
 p.stdin.close();p.wait(timeout=5)
''');bad.chmod(0o700)
   code,out,err,_=execute(t,o,mode,bad);assert code==2 and not out,(mode,fault,code,out,err)
   expected='mismatched decision response'if fault=='index'else 'receipt identity mismatch'if fault=='receipt'else 'malformed typed response'if mode=='oneshot'else 'No retry.'
   assert expected in err,(fault,err)
   rows=[json.loads(x)for x in requests.read_text().splitlines()];ops=['state','review','inspect','resume','state','approveKeyed']+(['recover']if fault=='receipt'else[]);assert [q['op']for q in rows]==ops
   rid=rows[5]['args'][0]
   with janus.client(t)as c:
    recovered=c.recover(rid,'adopt','approved');actual=json.loads(confirmed.read_text())['result'];assert (recovered==actual if fault=='receipt'else recovered['id']==actual['receipt'])and recovered['state']=={'revision':1,'stock':9,'shipped':3};assert c.state()==recovered['state']
   stored(proj,'sqlite',1,9,3);print(mode,fault,'refused after actual commit; original keyed receipt recovered, no retry',flush=True)
