#!/usr/bin/env python3
import argparse,json,os,pathlib,shutil,signal,sqlite3,subprocess,sys,tempfile,time,statistics
R=pathlib.Path(__file__).resolve().parents[1];PY=str(pathlib.Path(sys.executable).resolve())
p=argparse.ArgumentParser();p.add_argument('--portal',required=True,type=pathlib.Path);p.add_argument('--mode',choices=['source','npm','wheel'],default='source');p.add_argument('--package-root',type=pathlib.Path);p.add_argument('--faults',action='store_true');p.add_argument('--benchmark',action='store_true');a=p.parse_args()
if a.mode=='source':
 sdk=R/'sdk';launch=sdk/'janus';run=[PY,'-BS',str(sdk/'janus_resident_run.py')];reg=[str(launch)]
elif a.mode=='npm':
 pkg=a.package_root.resolve();sdk=pkg/'sdk';launch=sdk/'janus';run=[PY,'-BS',str(sdk/'janus_resident_run.py')];reg=[str(launch)];assert (pkg/'RESIDENT-STDIO.md').is_file()
else:
 v=a.package_root.resolve();sdk=next((v/'lib').glob('python*/site-packages/swirlcreative_janus_source'));launch=v/'bin/janus-source-stream';run=[str(v/'bin/janus-source-resident')];reg=[str(v/'bin/python'),'-B','-m','swirlcreative_janus_source.janus'];assert (v/'share/doc/swirlcreative-janus-source/RESIDENT-STDIO.md').is_file()
assert (sdk/'janus_resident.portal').is_file()
with tempfile.TemporaryDirectory(prefix='janus-resident-') as td:
 w=pathlib.Path(td);log=w/'launch.log';(w/'sdk').mkdir();(w/'examples/native-resident').mkdir(parents=True)
 shutil.copy(sdk/'janus_resident.portal',w/'sdk/janus_resident.portal');src=w/'examples/native-resident/main.portal';shutil.copy(R/'examples/native-resident/main.portal',src)
 def compile(f,output):subprocess.run([str(a.portal.resolve()),'compiler','--edition','graph-v1','build',str(f),'--source-root',str(w),'-o',str(output)],check=True,timeout=90,cwd=w)
 native=w/'native';compile(src,native)
 def script(name,text):
  path=w/name;path.write_text('#!'+PY+'\n'+text);path.chmod(0o700);return path
 wrapper=script('launcher.py',f'import os,sys\nwith open({str(log)!r},"a")as f:f.write("launch\\n")\nos.execv({str(launch)!r},[{str(launch)!r},*sys.argv[1:]])\n')
 def register(name):
  root=w/name;root.mkdir();seed=root/'seed.db'
  with sqlite3.connect(seed) as db:db.executescript('CREATE TABLE inventory(revision INTEGER NOT NULL, stock INTEGER NOT NULL, shipped INTEGER NOT NULL); INSERT INTO inventory VALUES(0,12,0);CREATE TABLE prior(stock INTEGER NOT NULL,shipped INTEGER NOT NULL);CREATE TABLE unrelated(v TEXT NOT NULL);INSERT INTO unrelated VALUES("keep");')
  project=root/'project';owner=json.loads(subprocess.check_output([*reg,'register',str(project),str(R/'examples/native-warehouse/spec-sqlite.json'),str(seed)],text=True,cwd=w,timeout=30))['owner']
  target=root/'target.json';target.write_text(json.dumps({'schema':'janus.target/1','owner':owner,'project':str(project)}));return target,owner,project
 def call(t,o,op,args):
  line=json.dumps({'op':op,'args':args},separators=(',',':'))+'\n';q=subprocess.run([str(launch),'stream',str(t),o],input=line,capture_output=True,text=True,cwd=w,timeout=30);assert q.returncode==0,q.stderr;ready,reply=q.stdout.splitlines();assert json.loads(ready)=={'ready':True};return json.loads(reply)['result']
 def runner(t,o,app,l=wrapper):return [*run,str(l),str(t),o,str(app)]
 def verify(t,o,project,reply):
  fields=dict(x.split('=',1)for x in reply.strip().split(' ',3));rid=fields['review'];ad=call(t,o,'recover',[rid,'adopt','approved']);un=call(t,o,'recover',[rid,'undo','reversed'])
  assert ad['id']==fields['adoption'] and un['id']==fields['reversal'] and un['parent']==ad['id'] and ad['state']=={'revision':1,'stock':9,'shipped':3} and un['state']=={'revision':2,'stock':12,'shipped':0}
  with sqlite3.connect(project/'app.db')as db:assert db.execute('SELECT * FROM inventory').fetchone()==(2,12,0) and db.execute('SELECT v FROM unrelated').fetchone()==('keep',)
 def lifecycle(mode,i):
  t,o,project=register(mode+str(i));log.write_text('');start=time.monotonic();cmd=runner(t,o,native)if mode=='resident'else[str(one),str(t),o,str(wrapper)];result=subprocess.run(cmd,capture_output=True,text=True,timeout=45,cwd=w);elapsed=(time.monotonic()-start)*1000
  assert result.returncode==0,(result.returncode,result.stdout,result.stderr);assert len(log.read_text().splitlines())==(1 if mode=='resident' else 10);verify(t,o,project,result.stderr);print(a.mode,mode,round(elapsed,1),'ms exact receipts',flush=True);return elapsed
 if a.benchmark:
  assert a.mode=='source';shutil.copy(sdk/'janus.portal',w/'sdk/janus.portal');one_src=src.with_name('oneshot.portal');s=src.read_text().replace('use "../../sdk/janus_resident.portal" as resident;','use "../../sdk/janus.portal" as janus;').replace('argc()!=3','argc()!=4').replace('let input:stdin_reader=resident::open_stream()?;','').replace('resident::exchange(input,','janus::call(arg(3),arg(1),arg(2),').replace('let done:i64=resident::close_stream(input)?;','');one_src.write_text(s);one=w/'one';compile(one_src,one)
  samples={'resident':[],'oneshot':[]}
  for i in range(3):
   for mode in (('resident','oneshot')if i%2==0 else('oneshot','resident')):samples[mode].append(lifecycle(mode,i))
  print('median ms',{k:round(statistics.median(v),1)for k,v in samples.items()})
 else:lifecycle('resident',0)
 if a.faults:
  assert a.mode=='source';t,o,project=register('faults');mark=w/'started';never=script('never.py',f'open({str(mark)!r},"w").write("bad")');bad=subprocess.run(runner(t,'wrong-owner',never),capture_output=True,timeout=10,cwd=w);assert bad.returncode==2 and not mark.exists()
  for kind,line in [('dupe',b'{"op":"state","op":"state","args":[]}\n'),('oversize',b'x'*1048577+b'\n'),('unkeyed',b'{"op":"approve","args":[]}\n')]:
   app=script(kind+'.py',f'import os,sys\nsys.stdin.readline()\nos.write(1,{line!r})\nsys.stdin.readline()');q=subprocess.run(runner(t,o,app),capture_output=True,timeout=15,cwd=w);assert q.returncode==2,(kind,q.stderr)
  assert call(t,o,'state',[])=={'revision':0,'stock':12,'shipped':0}
  read=script('read.py','import sys\nsys.stdin.readline()\nprint(\'{"op":"state","args":[]}\',flush=True)\nsys.stdin.readline()')
  for kind,code in [('malformed',"print('bad',flush=True)"),('oversize',"print('x'*1048577,flush=True)"),('exit','sys.exit(11)'),('timeout','time.sleep(20)')]:
   launch_fault=script('fault-'+kind+'.py',f'import sys,time\nprint(\'{{"ready":true}}\',flush=True)\nsys.stdin.readline()\n{code}');start=time.monotonic();q=subprocess.run(runner(t,o,read,launch_fault),capture_output=True,timeout=15,cwd=w);assert q.returncode==2 and time.monotonic()-start<8,(kind,q.stderr);print(kind,'refused',flush=True)
  def wait_file(path):
   end=time.monotonic()+5
   while not path.exists() and time.monotonic()<end:time.sleep(.02)
   assert path.exists(),path
  def cancel(mode,launcher,app,marker):
   child=subprocess.Popen(runner(t,o,app,launcher),stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=w);pids=[]
   try:
    wait_file(marker);pids=[int((w/f'{mode}-{k}.pid').read_text()) for k in ('stream','app')];child.terminate();out,err=child.communicate(timeout=8);assert child.returncode==2 and b'No retry.' in err
    for pid in pids:
     try:os.kill(pid,0)
     except ProcessLookupError:continue
     raise AssertionError(('leaked direct child',pid))
   finally:
    # Kill only known still-running groups recorded by this disposable test.
    for pid in pids:
     try:os.killpg(pid,signal.SIGKILL)
     except ProcessLookupError:pass
    if child.poll()is None:child.kill();child.wait()
  idle=script('idle-launch.py',f'import os,sys\nopen({str(w/"idle-stream.pid")!r},"w").write(str(os.getpid()))\nos.execv({str(launch)!r},[{str(launch)!r},*sys.argv[1:]])'); idle_app=script('idle-app.py',f'import os,sys,time\nsys.stdin.readline()\nopen({str(w/"idle-app.pid")!r},"w").write(str(os.getpid()))\ntime.sleep(20)');cancel('idle',idle,idle_app,w/'idle-app.pid');assert call(t,o,'state',[])=={'revision':0,'stock':12,'shipped':0}
  rid=call(t,o,'review',[[{'units':3}],'fulfill','max'])['id'];req=json.dumps({'op':'approveKeyed','args':[rid,0,'term-ack']},separators=(',',':'));marker=w/'committed';count=w/'requests'
  drop=script('drop.py',f'''import os,sys,subprocess,time
open({str(w/'exchange-stream.pid')!r},'w').write(str(os.getpid()))
p=subprocess.Popen([{str(launch)!r},*sys.argv[1:]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
print(p.stdout.readline().rstrip('\\n'),flush=True)
line=sys.stdin.readline();open({str(count)!r},'a').write(line)
p.stdin.write(line);p.stdin.flush();reply=p.stdout.readline();p.stdin.close();p.wait(timeout=5)
open({str(marker)!r},'w').write(reply);time.sleep(20)
''');mutation=script('mutation.py',f'import os,sys\nsys.stdin.readline()\nopen({str(w/"exchange-app.pid")!r},"w").write(str(os.getpid()))\nprint({req!r},flush=True)\nsys.stdin.readline()');cancel('exchange',drop,mutation,marker);assert count.read_text().splitlines()==[req];rec=call(t,o,'recover',[rid,'adopt','term-ack']);assert rec['id']==json.loads(marker.read_text())['result']['receipt'] and rec['state']=={'revision':1,'stock':9,'shipped':3};print('SIGTERM idle and committed-but-unacknowledged: direct children reaped, original keyed receipt recovered, no resend',flush=True)
