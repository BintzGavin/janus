#!/usr/bin/env python3
"""Exercise real native typed clients, exact receipt correlation and package imports."""
import argparse,json,pathlib,shutil,sqlite3,subprocess,sys,tempfile,time,statistics
R=pathlib.Path(__file__).resolve().parents[1];PY=str(pathlib.Path(sys.executable).resolve())
p=argparse.ArgumentParser();p.add_argument('--portal',required=True,type=pathlib.Path);p.add_argument('--mode',choices=['source','npm','wheel'],default='source');p.add_argument('--package-root',type=pathlib.Path);p.add_argument('--benchmark',action='store_true');p.add_argument('--negative',action='store_true');a=p.parse_args()
if a.mode=='source':
 sdk=R/'sdk';launch=sdk/'janus';run=[PY,'-BS',str(sdk/'janus_resident_run.py')];reg=[str(launch)]
elif a.mode=='npm':
 pkg=a.package_root.resolve();sdk=pkg/'sdk';launch=sdk/'janus';run=[PY,'-BS',str(sdk/'janus_resident_run.py')];reg=[str(launch)]
else:
 v=a.package_root.resolve();sdk=next((v/'lib').glob('python*/site-packages/swirlcreative_janus_source'));launch=v/'bin/janus-source-stream';run=[str(v/'bin/janus-source-resident')];reg=[str(v/'bin/python'),'-B','-m','swirlcreative_janus_source.janus']
with tempfile.TemporaryDirectory(prefix='janus-typed-resident-') as td:
 w=pathlib.Path(td);(w/'sdk').mkdir();(w/'examples/native-resident').mkdir(parents=True);log=w/'launch.log'
 for name in ('janus.portal','janus_resident.portal','janus_resident_typed.portal'):shutil.copy(sdk/name,w/'sdk'/name)
 src=w/'examples/native-resident/typed.portal';shutil.copy(R/'examples/native-resident/typed.portal',src)
 def compile(f,out):subprocess.run([str(a.portal.resolve()),'compiler','--edition','graph-v1','build',str(f),'--source-root',str(w),'-o',str(out)],cwd=w,timeout=90,check=True)
 native=w/'native';compile(src,native)
 def script(name,text):
  q=w/name;q.write_text('#!'+PY+'\n'+text);q.chmod(0o700);return q
 wrapper=script('launcher.py',f'import os,sys\nwith open({str(log)!r},"a")as f:f.write("launch\\n")\nos.execv({str(launch)!r},[{str(launch)!r},*sys.argv[1:]])\n')
 def register(name):
  root=w/name;root.mkdir();seed=root/'seed.db'
  with sqlite3.connect(seed)as db:db.executescript('CREATE TABLE inventory(revision INTEGER NOT NULL,stock INTEGER NOT NULL,shipped INTEGER NOT NULL);INSERT INTO inventory VALUES(0,12,0);CREATE TABLE prior(stock INTEGER NOT NULL,shipped INTEGER NOT NULL);CREATE TABLE unrelated(v TEXT NOT NULL);INSERT INTO unrelated VALUES("keep");')
  proj=root/'project';owner=json.loads(subprocess.check_output([*reg,'register',str(proj),str(R/'examples/native-warehouse/spec-sqlite.json'),str(seed)],text=True,timeout=30,cwd=w))['owner'];t=root/'target.json';t.write_text(json.dumps({'schema':'janus.target/1','owner':owner,'project':str(proj)}));return t,owner,proj
 def call(t,o,op,args):
  q=subprocess.run([str(launch),'stream',str(t),o],input=json.dumps({'op':op,'args':args})+'\n',capture_output=True,text=True,cwd=w,timeout=10);assert q.returncode==0,q.stderr;ready,reply=q.stdout.splitlines();assert json.loads(ready)=={'ready':True};return json.loads(reply)['result']
 def runner(t,o,l=wrapper):return [*run,str(l),str(t),o,str(native)]
 def check(t,o,proj,stderr):
  f=dict(x.split('=',1)for x in stderr.strip().split());ad=call(t,o,'recover',[f['review'],'adopt','approved']);un=call(t,o,'recover',[f['review'],'undo','reversed']);assert ad['id']==f['adoption'] and un['id']==f['reversal'] and un['parent']==ad['id'];assert ad['state']=={'revision':1,'stock':9,'shipped':3} and un['state']=={'revision':2,'stock':12,'shipped':0}
  with sqlite3.connect(proj/'app.db') as db:assert db.execute('SELECT * FROM inventory').fetchone()==(2,12,0) and db.execute('SELECT v FROM unrelated').fetchone()==('keep',)
 def lifecycle(mode,i):
  t,o,proj=register(mode+str(i));log.write_text('');start=time.monotonic();cmd=runner(t,o)if mode=='resident'else[str(one),str(t),o,str(wrapper)];r=subprocess.run(cmd,capture_output=True,text=True,cwd=w,timeout=45);elapsed=(time.monotonic()-start)*1000;assert r.returncode==0,(r.returncode,r.stdout,r.stderr);assert len(log.read_text().splitlines())==(1 if mode=='resident' else 10);check(t,o,proj,r.stderr);print(a.mode,mode,round(elapsed,1),'ms exact typed receipts',flush=True);return elapsed
 if a.benchmark:
  one_src=src.with_name('oneshot.portal');s=src.read_text().replace('use "../../sdk/janus_resident_typed.portal" as resident;','').replace('workflow(input:stdin_reader)','workflow(input:janus::Client)').replace('resident::','janus::');start=s.index(' if argc()!=3');end=s.index('\n}',start);s=s[:start]+''' if argc()!=4{return err<i64>("expected target, owner and launcher");}
 let c:janus::Client=janus::client(arg(3),arg(1),arg(2))?;
 return workflow(c);'''+s[end:];one_src.write_text(s);one=w/'one';compile(one_src,one);measure={'resident':[],'oneshot':[]}
  for i in range(3):
   for mode in (('resident','oneshot')if i%2==0 else('oneshot','resident')):measure[mode].append(lifecycle(mode,i))
  print('medians',{k:round(statistics.median(v),1)for k,v in measure.items()})
 else:lifecycle('resident',0)
 if a.negative:
  for test,operation,key,message in [('wrong-selection','approveKeyed','index','unconfirmed mismatched decision response'),('wrong-receipt','recover','key','unconfirmed receipt identity mismatch')]:
   t,o,proj=register(test);requests=w/(test+'-requests');committed=w/(test+'-confirmed')
   fault=script(test+'.py',f'''import sys,subprocess,json
p=subprocess.Popen([{str(launch)!r},*sys.argv[1:]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
 print(p.stdout.readline().rstrip('\\n'),flush=True)
 for line in sys.stdin:
  q=json.loads(line)
  with open({str(requests)!r},'a')as f:f.write(line)
  p.stdin.write(line);p.stdin.flush();reply=p.stdout.readline()
  if q['op']=={operation!r}:
   open({str(committed)!r},'w').write(reply);r=json.loads(reply)
   if {key!r}=='index':
    assert r['result']['index']==0;r['result']['index']=1
   else:
    r['result']['key']='ha000000000000000000000000000000'
   reply=json.dumps(r,separators=(',',':'))+'\\n'
  print(reply.rstrip('\\n'),flush=True)
finally:
 p.stdin.close();p.wait(timeout=5)
''');r=subprocess.run(runner(t,o,fault),capture_output=True,text=True,cwd=w,timeout=30);assert r.returncode==1 and message in r.stderr,(r.returncode,r.stderr)
   calls=[json.loads(x)for x in requests.read_text().splitlines()];expected=['state','review','inspect','resume','state','approveKeyed']+(['recover']if key=='key' else [])
   assert [q['op']for q in calls]==expected;rid=calls[5]['args'][0];rec=call(t,o,'recover',[rid,'adopt','approved']);actual=json.loads(committed.read_text())['result']
   assert (rec==actual if key=='key' else rec['id']==actual['receipt']) and rec['state']=={'revision':1,'stock':9,'shipped':3};assert call(t,o,'state',[])==rec['state']
   print(test,'valid-shaped wrong response refused; exactly one real mutation, original keyed recovery',flush=True)
