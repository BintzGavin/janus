#!/usr/bin/env python3
"""Actual Blood typed resident/one-shot comparison and committed response mismatch."""
import argparse,json,os,pathlib,shlex,shutil,sqlite3,subprocess,sys,tempfile,time
ROOT=pathlib.Path(__file__).resolve().parents[1]
PY=str(pathlib.Path(sys.executable).resolve())
p=argparse.ArgumentParser();p.add_argument('--blood',required=True,type=pathlib.Path);p.add_argument('--clang',required=True,type=pathlib.Path);a=p.parse_args()
blood=a.blood.resolve();clang=a.clang.resolve();launcher=ROOT/'sdk/janus';runner=[PY,'-BS',str(ROOT/'sdk/janus_resident_run.py')]
with tempfile.TemporaryDirectory(prefix='janus-blood-resident-') as td:
 w=pathlib.Path(td);workspace=w/'blood';shutil.copytree(ROOT/'sdk/blood',workspace)
 env={**os.environ,'XDG_CACHE_HOME':str(w/'cache'),'BLOOD_CC':str(clang),'BLOOD_CPU':'generic'}
 def build(entry,out):
  z=subprocess.run([str(blood),'--db',str(w/'db'),'build',entry,'--offline','--release','--opt','2','-o',str(out)],cwd=workspace,env=env,capture_output=True,text=True,timeout=100)
  assert z.returncode==0,(z.stdout,z.stderr)
 resident=w/'resident';build('janus_resident_warehouse.main',resident)
 src=workspace/'resident_warehouse/src/main.blood';original=src.read_text()
 text=original.replace('workflow(mut s:janus_resident_local.Resident) needs { std.sys.Stdio }','workflow(s:janus_local.Client) needs { std.sys.Stdio, std.sys.Process }')
 start=text.index('        expect(args.len()==2,');end=text.index('\n    }',start)
 text=text[:start]+'''        expect(args.len()==3,"expected target, owner and launcher")?;
        let s=janus_local.Client { target: args[0].clone(), owner: args[1].clone(), launcher: args[2].clone() };
        workflow(s)?;'''+text[end:]
 src.write_text(text);one=w/'one';build('janus_resident_warehouse.main',one);src.write_text(original)
 # Ensure old public package still compiles with original .Process grant.
 old=w/'old';build('janus_warehouse.main',old)
 paths=":".join(dict.fromkeys([str(pathlib.Path(shutil.which('node')).resolve().parent),str(pathlib.Path(sys.executable).resolve().parent),'/usr/bin','/bin']))
 log=w/'launch.log';wrapper=w/'launcher'
 wrapper.write_text('#!/bin/sh\nPATH='+shlex.quote(paths)+'\nexport PATH\nprintf "launch\\n" >> '+shlex.quote(str(log))+'\nexec '+shlex.quote(str(launcher))+' "$@"\n');wrapper.chmod(0o700)
 def register(name,store):
  folder=w/name;folder.mkdir();seed=folder/('seed.db' if store=='sqlite' else 'seed.json')
  if store=='sqlite':
   with sqlite3.connect(seed) as db:db.executescript('CREATE TABLE inventory(revision INTEGER NOT NULL,stock INTEGER NOT NULL,shipped INTEGER NOT NULL);INSERT INTO inventory VALUES(0,12,0);CREATE TABLE prior(stock INTEGER NOT NULL,shipped INTEGER NOT NULL);CREATE TABLE unrelated(v TEXT NOT NULL);INSERT INTO unrelated VALUES("keep");')
  else:seed.write_text(json.dumps(dict(revision=0,stock=12,shipped=0)))
  proj=folder/'project';spec=ROOT/'examples/native-warehouse'/('spec-sqlite.json' if store=='sqlite' else 'spec-json.json')
  z=subprocess.run([str(launcher),'register',str(proj),str(spec),str(seed)],capture_output=True,text=True,timeout=30)
  assert z.returncode==0,z.stderr
  owner=json.loads(z.stdout)['owner'];target=folder/'target.json';target.write_text(json.dumps(dict(schema='janus.target/1',owner=owner,project=str(proj))))
  return target,owner,proj
 def call(t,o,op,args):
  z=subprocess.run([str(launcher),'stream',str(t),o],input=json.dumps({'op':op,'args':args})+'\n',capture_output=True,text=True,timeout=10)
  assert z.returncode==0,z.stderr;ready,reply=z.stdout.splitlines();assert json.loads(ready)=={'ready':True};return json.loads(reply)['result']
 def check(t,o,proj,store,stderr):
  f=dict(x.split('=',1)for x in stderr.strip().split());ad=call(t,o,'recover',[f['review'],'adopt','approved']);un=call(t,o,'recover',[f['review'],'undo','reversed'])
  assert ad['id']==f['adoption'] and un['id']==f['reversal'] and un['parent']==ad['id']
  assert ad['state']==dict(revision=1,stock=9,shipped=3) and un['state']==dict(revision=2,stock=12,shipped=0)
  if store=='sqlite':
   with sqlite3.connect(proj/'app.db') as db:assert db.execute('SELECT * FROM inventory').fetchone()==(2,12,0) and db.execute('SELECT v FROM unrelated').fetchone()==('keep',)
  else:assert call(t,o,'state',[])==un['state']
 def lifecycle(store,mode):
  t,o,proj=register(store+'-'+mode,store);log.write_text('')
  cmd=[*runner,str(wrapper),str(t),o,str(resident)] if mode=='resident' else [str(one),str(t),o,str(wrapper)]
  start=time.monotonic();z=subprocess.run(cmd,capture_output=True,text=True,timeout=45);ms=(time.monotonic()-start)*1000
  assert z.returncode==0 and not z.stdout,(mode,store,z.returncode,z.stdout,z.stderr)
  launches=len(log.read_text().splitlines());assert launches==(1 if mode=='resident' else 10),launches
  check(t,o,proj,store,z.stderr);print(store,mode,round(ms,1),'ms',launches,'real stream launches; exact recovery PASS',flush=True)
 for store in ('sqlite','json'):
  for mode in (('resident','oneshot') if store=='sqlite' else ('oneshot','resident')):lifecycle(store,mode)
 # Real mutation followed by valid-shaped wrong selected index. Client must stop.
 t,o,proj=register('wrong-selection','sqlite')
 requests=w/'requests';committed=w/'committed';fault=w/'fault.py'
 fault.write_text('#!'+PY+'\n'+f'''import sys,subprocess,json
child=subprocess.Popen([{str(launcher)!r},*sys.argv[1:]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
 print(child.stdout.readline().rstrip("\\n"),flush=True)
 for line in sys.stdin:
  q=json.loads(line)
  with open({str(requests)!r},"a")as f:f.write(line)
  child.stdin.write(line);child.stdin.flush();reply=child.stdout.readline()
  if q["op"]=="approveKeyed":
   open({str(committed)!r},"w").write(reply);r=json.loads(reply);assert r["result"]["index"]==0;r["result"]["index"]=1
   reply=json.dumps(r,separators=(",",":"))+"\\n"
  print(reply.rstrip("\\n"),flush=True)
finally:
 child.stdin.close();child.wait(timeout=5)
''');fault.chmod(0o700)
 z=subprocess.run([*runner,str(fault),str(t),o,str(resident)],capture_output=True,text=True,timeout=30)
 assert z.returncode!=0 and 'unconfirmed mismatched decision response' in z.stderr and 'resident inactive; no further requests' in z.stderr,(z.returncode,z.stderr)
 calls=[json.loads(x)for x in requests.read_text().splitlines()]
 assert [q['op'] for q in calls]==['state','review','inspect','resume','state','approveKeyed']
 rid=calls[-1]['args'][0];actual=json.loads(committed.read_text())['result'];rec=call(t,o,'recover',[rid,'adopt','approved'])
 assert rec['id']==actual['receipt'] and rec['state']==dict(revision=1,stock=9,shipped=3)
 assert call(t,o,'state',[])==rec['state']
 print('committed wrong-selection response refused; no retry; exactly one real mutation; original keyed recovery PASS')
