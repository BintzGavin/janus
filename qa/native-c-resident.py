#!/usr/bin/env python3
import json,pathlib,sqlite3,subprocess,sys,tempfile,shutil
R=pathlib.Path(__file__).resolve().parents[1];PY=str(pathlib.Path(sys.executable).resolve());LAUNCH=R/'sdk/janus';RUN=[PY,'-BS',str(R/'sdk/janus_resident_run.py')]
JS="""export function view(s){return {revision:s.revision,free:s.free,scheduled:s.scheduled}}
export function quote(s,{hours}){return {ok:Number.isSafeInteger(hours)&&hours>0&&hours<=s.free,scheduled:hours}}
export function apply(s,{hours}){if(!quote(s,{hours}).ok)throw Error('ineligible');s.previous=hours;s.free-=hours;s.scheduled+=hours;s.revision++}
export function undo(s){s.free+=s.previous;s.scheduled-=s.previous;delete s.previous;s.revision++}"""
PS="""def view(db):
 r,f,s=db.execute("SELECT revision,free,scheduled FROM repairs WHERE tenant='A'").fetchone()
 return dict(revision=r,free=f,scheduled=s)
def quote(db,x):
 s=view(db);h=x['hours'];return dict(ok=type(h)is int and 0<h<=s['free'],scheduled=h)
def apply(db,x):
 if not quote(db,x)['ok']:raise ValueError('ineligible')
 h=x['hours'];db.execute("UPDATE repairs SET free=free-?,scheduled=scheduled+?,previous=?,revision=revision+1 WHERE tenant='A'",(h,h,h))
def undo(db):
 db.execute("UPDATE repairs SET free=free+previous,scheduled=scheduled-previous,previous=NULL,revision=revision+1 WHERE tenant='A'")"""
with tempfile.TemporaryDirectory(prefix='janus-c-resident-') as td:
 w=pathlib.Path(td);client=w/'client';subprocess.run(['sh',str(R/'native/build.sh'),str(client)],check=True,timeout=45)
 # The resident supervisor starts trusted launchers with a minimal PATH.
 # Pin the actual test Node installation explicitly without changing that supervisor.
 system_launch=LAUNCH; node=shutil.which('node');assert node
 LAUNCH=w/'pinned-launcher.py'
 LAUNCH.write_text('#!'+PY+'\nimport os,sys\nos.environ["PATH"]='+repr(str(pathlib.Path(node).parent)+':/usr/bin:/bin')+'\nos.execv('+repr(str(system_launch))+',['+repr(str(system_launch))+',*sys.argv[1:]])\n')
 LAUNCH.chmod(0o700)

 src=(R/'examples/native-resident/repair.c').read_text()
 def compile(name,code):
  p=w/(name+'.c');p.write_text(code);out=w/name;subprocess.run(['cc','-std=c11','-O2','-I'+str(client),str(p),'-L'+str(client),'-l:libjanus_local.so.1','-Wl,-rpath,'+str(client),'-o',str(out)],check=True,timeout=30);return out
 normal=compile('normal',src)
 needle='r=janus_approve(s,id,0,"adopt-test");REQUIRE(!r.code);'
 checkfault='if(r.code){int c=r.code;if(c!=JANUS_UNCONFIRMED||janus_state(s).code!=JANUS_CLOSED)goto fail;janus_close(s);return 7;}REQUIRE(!r.code);'
 assert src.count(needle)==1
 wrongindex=compile('wrong-index',src.replace(needle,needle.replace('REQUIRE(!r.code);',checkfault)))
 needle2='r=janus_recover(s,id,"adopt","adopt-test");REQUIRE(!r.code&&!strcmp(r.receipt,ad));'
 assert src.count(needle2)==1
 wrongreceipt=compile('wrong-receipt',src.replace(needle2,needle2.replace('REQUIRE(!r.code&&!strcmp(r.receipt,ad));',checkfault+'REQUIRE(!strcmp(r.receipt,ad));')))
 def register(name,store):
  d=w/name;d.mkdir();spec=d/'spec.json';project=d/'project'
  if store=='json':
   app=d/'app.mjs';app.write_text(JS);seed=d/'seed.json';seed.write_text(json.dumps(dict(revision=0,free=12,scheduled=0,other='keep')))
  else:
   app=d/'app.py';app.write_text(PS);seed=d/'seed.db'
   with sqlite3.connect(seed)as db:db.executescript("CREATE TABLE repairs(tenant TEXT PRIMARY KEY,revision INTEGER,free INTEGER,scheduled INTEGER,previous INTEGER);INSERT INTO repairs VALUES('A',0,12,0,NULL),('B',0,50,0,NULL);CREATE TABLE notes(v TEXT);INSERT INTO notes VALUES('keep');")
  spec.write_text(json.dumps(dict(app=app.name,store=store,clock='revision',gate='ok',fields={'hours':[1,100]})))
  r=subprocess.check_output([str(LAUNCH),'register',str(project),str(spec),str(seed)],cwd=d,text=True,timeout=30);owner=json.loads(r)['owner'];target=d/'target.json';target.write_text(json.dumps(dict(schema='janus.target/1',owner=owner,project=str(project))));return d,project,target,owner
 def call(target,owner,op,args):
  p=subprocess.run([str(LAUNCH),'stream',str(target),owner],input=json.dumps(dict(op=op,args=args))+'\n',capture_output=True,text=True,timeout=15);assert p.returncode==0,p.stderr;ready,reply=p.stdout.splitlines();assert json.loads(ready)=={'ready':True};return json.loads(reply)['result']
 def launch(d,t,o,app,l=LAUNCH):return subprocess.run([*RUN,str(l),str(t),o,str(app)],cwd=d,capture_output=True,text=True,timeout=45)
 def verify(d,project,t,o,store,output):
  r=dict(x.split('=',1)for x in output.strip().split());rid=r['review'];a=call(t,o,'recover',[rid,'adopt','adopt-test']);u=call(t,o,'recover',[rid,'undo','undo-test']);assert a['id']==r['adoption'] and u['id']==r['reversal'] and u['parent']==a['id'];assert a['state']==dict(revision=1,free=9,scheduled=3) and u['state']==dict(revision=2,free=12,scheduled=0);assert call(t,o,'state',[])==u['state'];assert (d/'repair-intent').read_text().split()==[o,rid,'0','adopt-test','undo-test']
  if store=='sqlite':
   with sqlite3.connect(project/'app.db')as db:assert db.execute("SELECT revision,free,scheduled,previous FROM repairs WHERE tenant='B'").fetchone()==(0,50,0,None) and db.execute('SELECT v FROM notes').fetchone()==('keep',)
  else:
   body=json.loads((project/'app.json').read_text())['data'];assert body==dict(revision=2,free=12,scheduled=0,other='keep')
 for store in ('sqlite','json'):
  d,p,t,o=register(store,store);q=launch(d,t,o,normal);assert q.returncode==0,(store,q.returncode,q.stdout,q.stderr);verify(d,p,t,o,store,q.stderr);print(store,'C resident actual lifecycle PASS',flush=True)
  d,p,t,o=register(store+'-wrong-owner',store);q=launch(d,t,'wrong-owner',normal);assert q.returncode==2 and not(d/'repair-intent').exists()
 for name,app in [('index',wrongindex),('receipt',wrongreceipt)]:
  d,p,t,o=register(name,'sqlite');requests=d/'requests';confirmed=d/'confirmed';proxy=d/'proxy.py'
  proxy.write_text('#!'+PY+'\n'+f'''import sys,subprocess,json
p=subprocess.Popen([{str(LAUNCH)!r},*sys.argv[1:]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
 print(p.stdout.readline().rstrip('\\n'),flush=True)
 for line in sys.stdin:
  q=json.loads(line);open({str(requests)!r},'a').write(line);p.stdin.write(line);p.stdin.flush();reply=p.stdout.readline();r=json.loads(reply)
  if {name!r}=='index' and q['op']=='approveKeyed':
   open({str(confirmed)!r},'w').write(reply);assert r['result']['index']==0;r['result']['index']=1
  if {name!r}=='receipt' and q['op']=='inspect' and r.get('result',{{}}).get('adopt'):
   open({str(confirmed)!r},'w').write(reply);r['result']['adopt']['key']='ha'+'0'*30
  print(json.dumps(r,separators=(',',':')),flush=True)
finally:
 p.stdin.close();p.wait(timeout=5)
''');proxy.chmod(0o700)
  q=launch(d,t,o,app,proxy);assert q.returncode==7,(name,q.returncode,q.stdout,q.stderr)
  lines=[json.loads(x)for x in requests.read_text().splitlines()];expected=['state','review','inspect','resume','approveKeyed']+(['inspect']if name=='receipt'else []);assert [x['op']for x in lines]==expected;rid=lines[4]['args'][0];a=call(t,o,'recover',[rid,'adopt','adopt-test']);assert a['state']==dict(revision=1,free=9,scheduled=3) and call(t,o,'state',[])==a['state'];assert (d/'repair-intent').exists();print(name,'actual committed malformed response refused; exactly one mutation, separate recovery PASS',flush=True)
