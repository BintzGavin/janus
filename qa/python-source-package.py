"""Build and install a namespaced wheel with no index access, then use it from outside the checkout."""
import argparse,json,os,pathlib,shutil,subprocess,sys,tempfile,zipfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env=None):
 r=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,
                  env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1',**(env or {})},timeout=120)
 assert r.returncode==0,(args,r.returncode,r.stderr,r.stdout)
 return r.stdout
CONSUMER=r'''
import json,pathlib,sqlite3,subprocess,sys,types
from types import SimpleNamespace
from swirlcreative_janus_source import janus
from swirlcreative_janus_source.janus_compose import Session
def main():
 work=pathlib.Path(sys.argv[1]);source=pathlib.Path(sys.argv[2])
 # Another package named janus can already exist; never install/shadow its name.
 other=types.ModuleType('janus');sys.modules['janus']=other
 assert janus.VERSION=='0.2.0-rc.16'
 assert 'janus_owner' not in sys.modules
 js=pathlib.Path(janus.__file__).with_name('janus.mjs')
 def node(target,method,*args):
  script="""const {client}=await import(process.argv[1]);
const c=await client(process.argv[2]);try{
console.log(JSON.stringify(await c[process.argv[3]](...JSON.parse(process.argv[4]))))
}finally{await c.close()}"""
  return json.loads(subprocess.check_output(['node','--input-type=module','-e',script,js.as_uri(),str(target),method,json.dumps(args)],timeout=25))
 for domain,metric,clock in [('paint','grams','edition'),('depot','cost','revision')]:
  data=source/domain;seed=data/'seed.json'
  if domain=='depot':
   seed=work/'depot-seed.db'
   subprocess.run([sys.executable,'-IB',data/'depot.py','seed',seed],check=True,timeout=15)
  project=work/domain
  registered=janus.register(project,data/'spec.json',seed)
  target=work/(domain+'.json')
  target.write_text(json.dumps(dict(schema='janus.target/1',owner=registered['owner'],project=str(project))))
  with janus.client(target)as c:
   before=c.state();review=c.review(json.loads((data/'choices.json').read_text()),metric,'min')
   i=review['winner'];assert i is not None
  node(target,'approveKeyed',review['id'],i,'wheel-adopt')
  with janus.client(target)as c:
   receipt=c.recover(review['id'],'adopt','wheel-adopt')
   c.undo_keyed(review['id'],'wheel-undo','wheel-adopt')
   assert c.state()=={**before,clock:before[clock]+2}
  undo=node(target,'recover',review['id'],'undo','wheel-undo')
  assert undo['parent']==receipt['id']
 app=SimpleNamespace(view=lambda s:dict(revision=s['revision'],stock=s['stock']),
   quote=lambda s,x:dict(ok=0<x['units']<=s['stock'],ship=x['units']),
   apply=lambda s,x:s.update(previous=s['stock'],stock=s['stock']-x['units'],revision=s['revision']+1),
   undo=lambda s:s.update(stock=s.pop('previous'),revision=s['revision']+1))
 state=dict(revision=0,stock=10)
 file=work/'document.json';file.write_text(json.dumps(state))
 def exercise(c):
  h=c.review([dict(units=4),dict(units=7)],'ship')
  c.approve_keyed(h['id'],h['winner'],'wheel-approve')
  a=c.recover(h['id'],'adopt','wheel-approve')
  assert a['state']['stock']==3
  c.undo_keyed(h['id'],'wheel-reverse','wheel-approve')
  u=c.recover(h['id'],'undo','wheel-reverse')
  assert u['parent']==a['id'] and u['state']==dict(revision=2,stock=10)
 with janus.bind_json(file,app,contract='inventory/1',create=True)as c:exercise(c)
 with sqlite3.connect(work/'app.db')as db:
  db.execute('CREATE TABLE documents(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
  db.execute('INSERT INTO documents VALUES(?,?)',('stock',json.dumps(state)));db.commit()
  with janus.bind_sqlite_document(db,app,table='documents',id='stock',contract='inventory/1',create=True)as c:exercise(c)
 # Installed Compose CLI and direct namespaced process-pool code, actual saved receipts.
 for kind in ('json','sqlite'):
  p=work/('compose-'+kind)
  def call(*args):
   return json.loads(subprocess.check_output([sys.executable,'-IB','-m','swirlcreative_janus_source.janus_compose_cli',*map(str,args)],timeout=35))
  h=call('start',kind,p);cfg=json.loads((p/'project.json').read_text())
  if kind=='json':
   a=call('approve',p/'project.json',h['id'],h['winner'],'compose-approve')
   assert a==call('recover',p/'project.json',h['id'],'adopt','compose-approve')
   assert call('undo',p/'project.json',h['id'],'compose-undo','compose-approve')['parent']==a['id']
  else:
   plan=json.loads((p/'plan.json').read_text())
   with sqlite3.connect(cfg['file'])as db:
    c=Session(db,p/plan['app'],owner=cfg['owner'])
    prior=c.evidence(h['id'])
    next=c.compare([p/x for x in plan['policies']],workers=2)
    assert next['pin']==h['pin'] and next['execution']['workersRequested']==2 and 1<=next['execution']['workersUsed']<=2, (h['pin'],next['pin'],next['execution'])
    a=c.approve(next['id'],next['winner'],'compose-approve')
    assert c.recover(next['id'],'adopt','compose-approve')==a
    assert c.undo(next['id'],'compose-undo','compose-approve')['parent']==a['id']
    c.close()
 assert sys.modules['janus'] is other and 'janus_owner' not in sys.modules
 print('Installed Python SDK: two registered cross-language owners, direct file/row providers, JSON Compose CLI and SQLite parallel Compose, no top-level module collision PASS')
if __name__=='__main__':main()
'''
def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--python',type=pathlib.Path,default=pathlib.Path(sys.executable),help='existing target interpreter; build the wheel using the invoking interpreter')
 a=ap.parse_args()
 target=a.python.resolve(strict=True)
 with tempfile.TemporaryDirectory()as tmp:
  d=pathlib.Path(tmp);src=d/'source';src.mkdir();out=d/'dist';out.mkdir();work=d/'consumer';work.mkdir()
  for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(ROOT/n,src/n)
  (src/'sdk').mkdir()
  for p in (ROOT/'sdk').iterdir():
   if p.is_file()and p.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):
    shutil.copyfile(p,src/'sdk'/p.name)
  run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',out,src],d)
  wheel,=out.glob('*.whl')
  assert wheel.name.startswith('swirlcreative_janus_source-0.2.0rc16-')
  with zipfile.ZipFile(wheel)as z:
   names=z.namelist();assert z.testzip() is None
   assert not any(n.startswith('janus.py')or n.endswith(('.so','.pyc','.whl','.pyz'))or 'januspipe'in n for n in names)
   assert {'swirlcreative_janus_source/janus.py','swirlcreative_janus_source/janus.mjs','swirlcreative_janus_source/compose_examples.json','swirlcreative_janus_source/janus_async_document.py','swirlcreative_janus_source/janus_intents.py','swirlcreative_janus_source/janus_intents.mjs','swirlcreative_janus_source/janus_intents.d.mts','swirlcreative_janus_source/compose_scenarios.py','swirlcreative_janus_source/janus_resident_typed.portal'}<=set(names)
   assert all(any(n.endswith('/licenses/'+file)for n in names)for file in ('LICENSE','NOTICE','sdk/NOTICE.md'))
   assert {'swirlcreative_janus_source/janus_resident.portal','swirlcreative_janus_source/janus_resident_run.py'}<=set(names)
   assert any(n.endswith('/share/doc/swirlcreative-janus-source/RESIDENT-STDIO.md') for n in names)
  venv=d/'venv';run([target,'-m','venv','--without-pip',venv],d)
  python=venv/'bin/python';run([sys.executable,'-m','pip','--python',python,'install','--no-index','--no-deps',wheel],d)
  script=work/'consumer.py';script.write_text(CONSUMER)
  print('Consumer Python',run([python,'-c','import platform;print(platform.python_version())'],work).strip())
  print(run([python,'-IB',script,work,ROOT/'examples'],work,{'PATH':str(venv/'bin')+os.pathsep+os.environ['PATH']}).strip())
  print(wheel.name,wheel.stat().st_size,'bytes;',len(names),'files')
if __name__=='__main__':main()
