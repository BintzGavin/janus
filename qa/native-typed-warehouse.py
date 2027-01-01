"""Native Portal + Blood typed/raw workflows on the same ordinary stock app."""
import argparse,json,os,pathlib,shlex,shutil,sqlite3,subprocess,sys,tempfile,time
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sdk'))
import janus
DOMAIN=ROOT/'examples/native-warehouse'
SEED=dict(revision=0,stock=12,shipped=0)
def command(exe,mode,launcher,target,owner,op,*args,fail=None):
 p=subprocess.run([str(exe),mode,str(launcher),str(target),owner,op,*map(str,args)],capture_output=True,text=True,timeout=15)
 if fail is not None:
  assert p.returncode!=0,(mode,op,p.stdout)
  if fail:assert fail in p.stderr,(mode,op,fail,p.stderr)
  return p.stderr
 assert p.returncode==0,(mode,op,p.returncode,p.stdout,p.stderr)
 return json.loads(p.stdout)
def register(folder,store,stock=12):
 folder.mkdir()
 seed=folder/('seed.json'if store=='json'else 'seed.db')
 if store=='json':seed.write_text(json.dumps({**SEED,'stock':stock}))
 else:
  with sqlite3.connect(seed)as db:
   db.executescript('CREATE TABLE inventory(revision INTEGER NOT NULL,stock INTEGER NOT NULL,shipped INTEGER NOT NULL);CREATE TABLE prior(stock INTEGER NOT NULL,shipped INTEGER NOT NULL);CREATE TABLE unrelated(v TEXT NOT NULL);INSERT INTO unrelated VALUES("keep")')
   db.execute('INSERT INTO inventory VALUES(0,?,0)',(stock,))
 spec=DOMAIN/('spec-json.json'if store=='json'else 'spec-sqlite.json')
 project=folder/'project';owner=janus.register(project,spec,seed)['owner']
 target=folder/'target.json';target.write_text(json.dumps(dict(schema='janus.target/1',owner=owner,project=str(project))))
 return target,owner,project
def launcher_at(path,log,*,lost=False):
 # Native process environments are deliberately minimal. Select existing trusted
 # Python/Node runtimes explicitly, and count real child launches.
 paths=":".join(dict.fromkeys([str(pathlib.Path(shutil.which('node')).resolve().parent),str(pathlib.Path(sys.executable).resolve().parent),'/usr/bin','/bin']))
 invoke=shlex.quote(str(ROOT/'sdk/janus'))+' "$@"'
 path.write_text('#!/bin/sh\nPATH='+shlex.quote(paths)+'\nexport PATH\nprintf "%s\\n" stream >> '+shlex.quote(str(log))+'\n'+(invoke+' >/dev/null || exit $?\nexit 91\n'if lost else 'exec '+invoke+'\n'))
 path.chmod(0o700);return path
def count(log):return len(log.read_text().splitlines())if log.exists()else 0
def same_domain(exe,mode,launcher,log,folder,store):
 target,owner,project=register(folder,store)
 def c(op,*args,fail=None):return command(exe,mode,launcher,target,owner,op,*args,fail=fail)
 t=time.perf_counter();start=count(log)
 assert c('state')==SEED
 review=c('review');rid=review['review']
 assert review==dict(review=rid,winner=1,units=7,cost=21,eligible=True)
 assert c('inspect',rid)==review and c('resume')==review and c('state')==SEED
 with janus.client(target)as api:
  detail=api.inspect(rid)
  assert detail['winner']==1 and detail['quotes']==[
   dict(ok=True,fulfill=3,cost=9,remaining=9),dict(ok=True,fulfill=7,cost=21,remaining=5),
   dict(ok=False,fulfill=13,cost=39,remaining=-1)]
 adopted=c('approve',rid,1,'approved')
 assert adopted['review']==rid and adopted['status']=='adopted'and adopted['receipt']
 receipt=c('recover',rid,'adopt','approved')
 assert receipt==dict(receipt=adopted['receipt'],parent='',revision=1,stock=5,shipped=7)
 with janus.client(target)as api:
  a=api.recover(rid,'adopt','approved')
  assert a['id']==receipt['receipt']and a['state']==dict(revision=1,stock=5,shipped=7)
 undone=c('undo',rid,'reversed','approved')
 reverse=c('recover',rid,'undo','reversed')
 assert reverse==dict(receipt=undone['receipt'],parent=receipt['receipt'],revision=2,stock=12,shipped=0)
 assert c('state')=={**SEED,'revision':2}
 assert count(log)-start==10
 elapsed=time.perf_counter()-t
 # Existing exact keyed approval can return the current reversed review
 # after reversal; typed clients must not mistake that for a new mutation.
 repeat=c('approve',rid,1,'approved')
 assert repeat==dict(review=rid,receipt=undone['receipt'],status='reversed')
 assert c('recover',rid,'adopt','approved')==receipt
 assert c('state')=={**SEED,'revision':2}
 if store=='sqlite':
  with sqlite3.connect(project/'app.db')as db:
   assert db.execute('SELECT stock,shipped FROM inventory').fetchone()==(12,0)
   assert db.execute('SELECT v FROM unrelated').fetchone()==('keep',)
 # A wrong owner, wrong key, or ineligible index must not write business state.
 command(exe,mode,launcher,target,'different-owner','state',fail='')
 c('recover',rid,'adopt','incorrect',fail='')
 review2=c('review');r2=review2['review']
 c('approve',r2,2,'ineligible',fail='')
 assert c('state')=={**SEED,'revision':2}
 if mode=='typed':
  lost=launcher_at(folder/'lost',log,lost=True)
  command(exe,mode,lost,target,owner,'approve',r2,1,'lost-adopt',fail='unconfirmed')
  recovered=c('recover',r2,'adopt','lost-adopt')
  assert recovered['revision']==3 and recovered['stock']==5 and recovered['shipped']==7
  with janus.client(target)as api:assert api.recover(r2,'adopt','lost-adopt')['id']==recovered['receipt']
  command(exe,mode,lost,target,owner,'undo',r2,'undo-lost','lost-adopt',fail='unconfirmed')
  reversed=c('recover',r2,'undo','undo-lost')
  assert reversed['revision']==4 and reversed['stock']==12 and reversed['parent']==recovered['receipt']
  with janus.client(target)as api:assert api.recover(r2,'undo','undo-lost')['id']==reversed['receipt']
  launch_count=count(log)
  c('approve',r2,1,'',fail='')
  assert count(log)==launch_count
  # No eligible selection is represented explicitly rather than an index 0.
  empty,who,_=register(folder/'empty',store,stock=2)
  none=command(exe,mode,launcher,empty,who,'review')
  assert none['winner']==-1 and none['units']==0 and none['eligible']is False
 return dict(launches=10,elapsedMs=round(elapsed*1000,1),winner=review['winner'],quote=(review['units'],review['cost']),final=reverse|{'receipt':'random','parent':'random'})
def source_metrics(file,start,raw,end):
 s=file.read_text()
 def measure(t):return dict(bytes=len(t.strip().encode()),nonblankLines=sum(bool(x.strip())for x in t.splitlines()))
 return {'typedCaller':measure(s[s.index(start):s.index(raw)]),'rawCaller':measure(s[s.index(raw):s.index(end)])}
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('--portal',type=pathlib.Path,required=True)
 ap.add_argument('--blood',type=pathlib.Path,required=True)
 ap.add_argument('--clang-dir',type=pathlib.Path,required=True)
 a=ap.parse_args()
 with tempfile.TemporaryDirectory(prefix='janus-native-warehouse-')as temp:
  work=pathlib.Path(temp);portal=work/'portal-client';blood=work/'blood-client'
  # Qualify the exact source modules and local package manifest from a fresh
  # minimal source tree; no dependency on build outputs in the originating repo.
  source=work/'native-source';(source/'sdk').mkdir(parents=True)
  (source/'examples/native-warehouse').mkdir(parents=True)
  shutil.copyfile(ROOT/'sdk/janus.portal',source/'sdk/janus.portal')
  shutil.copyfile(DOMAIN/'client.portal',source/'examples/native-warehouse/client.portal')
  (source/'sdk/blood').mkdir()
  shutil.copyfile(ROOT/'sdk/blood/workspace.blood',source/'sdk/blood/workspace.blood')
  for member in ('lib','example','warehouse','resident','resident_warehouse'):
   target=source/'sdk/blood'/member;target.mkdir()
   shutil.copyfile(ROOT/'sdk/blood'/member/'package.blood',target/'package.blood')
   shutil.copytree(ROOT/'sdk/blood'/member/'src',target/'src')
  subprocess.run([a.portal.resolve(),'compiler','--edition','graph-v1','build',source/'examples/native-warehouse/client.portal','--source-root',source,'-o',portal],check=True)
  env={**os.environ,'PATH':str(a.clang_dir.resolve())+':'+os.environ['PATH']}
  subprocess.run([a.blood.resolve(),'build','-o',blood],cwd=source/'sdk/blood/warehouse',env=env,check=True)
  log=work/'launches.log';launcher=launcher_at(work/'launcher',log)
  results={}
  for language,exe in [('portal',portal),('blood',blood)]:
   for store in ('json','sqlite'):
    raw=same_domain(exe,'raw',launcher,log,work/(language+'-'+store+'-raw'),store)
    typed=same_domain(exe,'typed',launcher,log,work/(language+'-'+store+'-typed'),store)
    assert raw['winner']==typed['winner']and raw['quote']==typed['quote']and raw['final']==typed['final']
    results[language+'-'+store]=dict(raw=raw,typed=typed)
    print(language,store,'native typed/raw independent warehouse outcome, exact receipts, explicit selection, lost reply and no winner PASS')
   # Malformed typed result after a plausible trusted response should not
   # masquerade as confirmation, especially after a possible mutation.
   normal_review=dict(id='review',revision=0,status='prepared',winner=0,index=None,metric='fulfill',order='max',receipt=None,quotes=[dict(ok=True,fulfill=3,cost=9)])
   normal_receipt=dict(id='receipt',key='ha'+'b'*30,base=0,parent=None,state=SEED,input=dict(units=3),quote=dict(ok=True,fulfill=3))
   for op,args,result in [('review',(),{'id':'bad','winner':0}),('review',(),{**normal_review,'winner':3}),
                          ('review',(),{**normal_review,'index':0,'receipt':'unexpected'}),('review',(),{**normal_review,'receipt':''}),('review',(),{**normal_review,'metric':'different'}),('inspect',('other',),normal_review),
                          ('approve',('r',1,'k'),{'id':'bad','status':'adopted'}),
                          ('approve',('r',1,'k'),{**normal_review,'status':'adopted'}),('approve',('r',1,'k'),{**normal_review,'status':'adopted','index':0,'receipt':''}),('approve',('review',1,'k'),{**normal_review,'status':'adopted','index':0,'receipt':'valid'}),('approve',('wrong',0,'k'),{**normal_review,'status':'adopted','index':0,'receipt':'valid'}),('undo',('review','u','k'),{**normal_review,'status':'adopted','index':0,'receipt':'valid'}),
                          ('recover',('r','adopt','k'),{'id':'bad','state':{}}),
                          ('recover',('r','adopt','k'),{**normal_receipt,'input':None}),
                          ('recover',('r','undo','k'),{**normal_receipt,'parent':'old','quote':{},'input':None}),('recover',('r','undo','k'),{**normal_receipt,'parent':'','quote':None,'input':None}),('recover',('a'*64,'adopt','k'),normal_receipt)]:
    fake=work/(language+'-malformed-'+op)
    fake.write_text('#!/bin/sh\nprintf %s '+shlex.quote('{"ready":true}\n'+json.dumps(dict(result=result),separators=(',',':'))+'\n')+'\n');fake.chmod(0o700)
    command(exe,'typed',fake,work/'unused','owner',op,*args,fail='unconfirmed')
   fake=work/(language+'-invalid-json')
   fake.write_text('#!/bin/sh\nprintf %s '+shlex.quote('{"ready":true}\nnot-json\n')+'\n');fake.chmod(0o700)
   command(exe,'typed',fake,work/'unused','owner','approve','r',1,'k',fail='unconfirmed')
  metrics={'portal':source_metrics(DOMAIN/'client.portal','fn typed_offer','fn string_json','fn main'),
           'blood':source_metrics(ROOT/'sdk/blood/warehouse/src/main.blood','priv fn typed_offer','priv fn raw_offer','pub fn main')}
  print(json.dumps({'nativeRuns':results,'callerSource':metrics,'thirdPartyDependencies':{'portal':0,'blood':0}}))
if __name__=='__main__':main()
