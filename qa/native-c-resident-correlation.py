"""Exercise native C resident receipt action correlation and bounded failure recovery. """
import json,pathlib,sqlite3,subprocess,sys,tempfile,shutil,time
R=pathlib.Path(__file__).resolve().parents[1];PY=str(pathlib.Path(sys.executable).resolve())
RUN=[PY,'-BS',str(R/'sdk/janus_resident_run.py')]
PS="""def view(db):
 r,f,s=db.execute("SELECT revision,free,scheduled FROM repairs WHERE tenant='A'").fetchone()
 return dict(revision=r,free=f,scheduled=s)
def quote(db,x):
 s=view(db);h=x['hours'];return dict(ok=type(h)is int and 0<h<=s['free'],scheduled=h)
def apply(db,x):
 if not quote(db,x)['ok']:raise ValueError('ineligible')
 h=x['hours'];db.execute("UPDATE repairs SET free=free-?,scheduled=scheduled+?,previous=?,revision=revision+1 WHERE tenant='A'",(h,h,h))
def undo(db):db.execute("UPDATE repairs SET free=free+previous,scheduled=scheduled-previous,previous=NULL,revision=revision+1 WHERE tenant='A'")
"""
with tempfile.TemporaryDirectory(prefix='janus-c-resident-') as td:
 w=pathlib.Path(td);client=w/'client'
 subprocess.run(['sh',str(R/'native/build.sh'),str(client)],check=True,timeout=45)
 launch=w/'pinned-launcher.py'
 node=shutil.which('node');path=(str(pathlib.Path(node).parent)+':' if node else '')+'/usr/bin:/bin'
 system_launch=R/'sdk/janus'
 launch.write_text('#!'+PY+'\nimport os,sys\nos.environ["PATH"]='+repr(path)+'\nos.execv('+repr(str(system_launch))+',['+repr(str(system_launch))+',*sys.argv[1:]])\n')
 launch.chmod(0o700)
 def compile(name,code):
  f=w/(name+'.c');f.write_text(code);out=w/name
  subprocess.run(['cc','-std=c11','-O2','-I'+str(client),str(f),'-L'+str(client),'-l:libjanus_local.so.1','-Wl,-rpath,'+str(client),'-o',str(out)],check=True,timeout=30)
  return out
 def register(name):
  d=w/name;d.mkdir();project=d/'project';(d/'app.py').write_text(PS)
  seed=d/'seed.db'
  with sqlite3.connect(seed)as db:
   db.executescript("CREATE TABLE repairs(tenant TEXT PRIMARY KEY,revision INTEGER,free INTEGER,scheduled INTEGER,previous INTEGER);INSERT INTO repairs VALUES('A',0,12,0,NULL),('B',0,50,0,NULL);CREATE TABLE notes(v TEXT);INSERT INTO notes VALUES('keep');")
  spec=d/'spec.json';spec.write_text(json.dumps(dict(app='app.py',store='sqlite',clock='revision',gate='ok',fields={'hours':[1,100]})))
  owner=json.loads(subprocess.check_output([str(launch),'register',str(project),str(spec),str(seed)],cwd=d,text=True,timeout=30))['owner']
  target=d/'target.json';target.write_text(json.dumps(dict(schema='janus.target/1',owner=owner,project=str(project))))
  return d,project,target,owner
 def call(t,o,op,args):
  p=subprocess.run([str(launch),'stream',str(t),o],input=json.dumps(dict(op=op,args=args))+'\n',capture_output=True,text=True,timeout=15)
  assert p.returncode==0,p.stderr
  ready,reply=p.stdout.splitlines();assert json.loads(ready)=={'ready':True}
  return json.loads(reply)['result']
 def run(d,t,o,app,l=launch):
  return subprocess.run([*RUN,str(l),str(t),o,str(app)],cwd=d,capture_output=True,text=True,timeout=45)
 src=(R/'examples/native-resident/repair.c').read_text()
 # Actual explicit approval, reversal, then identical keyed approval replay.
 # Keep example's prior durable intent and state checks.
 needle='fprintf(stderr,"review=%s adoption=%s reversal=%s\\n",id,ad,un);'
 assert needle in src
 replay_src=src.replace(needle,'r=janus_approve(s,id,0,"adopt-test");fprintf(stderr,"review=%s adoption=%s reversal=%s replay_code=%d replay_receipt=%s\\n",id,ad,un,r.code,r.receipt);')
 replay=compile('replay',replay_src)
 d,p,t,o=register('replay-case');q=run(d,t,o,replay)
 print('REPLAY',q.returncode,q.stderr.strip(),flush=True);assert q.returncode==0
 f=dict(x.split('=',1)for x in q.stderr.strip().split())
 assert call(t,o,'recover',[f['review'],'adopt','adopt-test'])['id']==f['adoption']
 assert call(t,o,'recover',[f['review'],'undo','undo-test'])['id']==f['reversal']
 assert call(t,o,'state',[])==dict(revision=2,free=12,scheduled=0)
 wrong_action=f['replay_code']=='0' and f['replay_receipt']==f['reversal'] and f['adoption']!=f['reversal']
 print('REPLAY_WRONG_ACTION',wrong_action,flush=True)
 assert f['replay_code']=='4' and not f['replay_receipt']
 # Prepared review -> no matching confirmed receipt; require close and unchanged state.
 no_receipt=compile('no-receipt',r'''#include "janus.h"
#include <stdio.h>
#include <string.h>
int main(int argc,char**argv){janus_session*s=0;int c=janus_open_resident(&s,argv[1],argv[2]);if(c)return c;janus_reply r=janus_review(s,"[{\"hours\":3},{\"hours\":7}]","scheduled","max");if(r.code)return 20;char id[65];strcpy(id,r.review);r=janus_recover(s,id,"adopt","never-dispatched");int next=janus_state(s).code;fprintf(stderr,"NO_RECEIPT code=%d subsequent=%d\n",r.code,next);janus_close(s);return 0;}''')
 d,p,t,o=register('missing');q=run(d,t,o,no_receipt)
 print(q.returncode,q.stderr.strip(),flush=True);assert q.returncode==0 and 'code=5 subsequent=6' in q.stderr and call(t,o,'state',[])==dict(revision=0,free=12,scheduled=0)
 # Real keyed commit, then only nested receipt ID tamper on subsequent inspection.
 head=src[:src.index('r=janus_recover(s,id,"adopt","adopt-test");')]
 tamper=compile('id-tamper',head+r'''r=janus_recover(s,id,"adopt","adopt-test");int next=janus_state(s).code;fprintf(stderr,"receipt_code=%d true=%s returned=%s review=%s subsequent=%d\n",r.code,ad,r.receipt,id,next);janus_close(s);return 0;fail:janus_close(s);return 1;}''')
 d,p,t,o=register('tamper');proxy=d/'proxy.py'
 proxy.write_text('#!'+PY+'\n'+f"""import sys,subprocess,json
p=subprocess.Popen([{str(launch)!r},*sys.argv[1:]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
 print(p.stdout.readline().rstrip(),flush=True)
 for line in sys.stdin:
  q=json.loads(line);p.stdin.write(line);p.stdin.flush();r=json.loads(p.stdout.readline())
  if q['op']=='inspect' and r.get('result',{{}}).get('adopt'):
   r['result']['adopt']['id']='a'*32
  print(json.dumps(r,separators=(',',':')),flush=True)
finally:
 p.stdin.close();p.wait(timeout=5)
""");proxy.chmod(0o700)
 q=run(d,t,o,tamper,proxy);print('TAMPER',q.returncode,q.stderr.strip(),flush=True)
 assert q.returncode==0
 f=dict(x.split('=',1)for x in q.stderr.strip().split())
 true=call(t,o,'recover',[f['review'],'adopt','adopt-test'])
 assert true['id']==f['true'] and call(t,o,'state',[])==dict(revision=1,free=9,scheduled=3)
 wrong_id=f['receipt_code']=='0' and f['returned']=='a'*32 and true['id']!=f['returned']
 print('TAMPER_WRONG_ID_ACCEPTED',wrong_id,flush=True)
 assert f['receipt_code']=='4' and not f['returned'] and f['subsequent']=='6'
 # Silent-open read pipe, no mutation. Monotonic client deadline.
 timeout=compile('timeout',r'''#include "janus.h"
#include <stdio.h>
int main(int argc,char**argv){janus_session*s=0;int c=janus_open_resident(&s,"/trusted","owner");if(c)return c;janus_reply r=janus_state(s);fprintf(stderr,"TIMEOUT code=%d subsequent=%d\n",r.code,janus_state(s).code);janus_close(s);return 0;}''')
 proc=subprocess.Popen([str(timeout)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 proc.stdin.write('{"ready":true}\n');proc.stdin.flush()
 assert json.loads(proc.stdout.readline())==dict(op='state',args=[])
 start=time.monotonic();rc=proc.wait(timeout=8);elapsed=time.monotonic()-start;err=proc.stderr.read()
 print(err.strip(),'elapsed',round(elapsed,3),flush=True)
 assert rc==0 and 'code=4 subsequent=6' in err and 4<elapsed<7
 proc.stdin.close();proc.stdout.close();proc.stderr.close()
 if wrong_action or wrong_id:raise SystemExit(1)
