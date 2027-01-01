"""Offline installed npm and wheel, actual joined-context decision lifecycle."""
import os,pathlib,subprocess,sys,tempfile,zipfile,tarfile,shutil
R=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env=None):
 p=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,timeout=120,
 env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1',**(env or {})})
 assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr);return p.stdout
with tempfile.TemporaryDirectory() as td:
 d=pathlib.Path(td);pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
 ne={'npm_config_cache':str(d/'cache'),'npm_config_offline':'true'}
 run(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack],R,ne)
 tgz,=pack.glob('*.tgz')
 with tarfile.open(tgz)as t:
  for n in ('janus_sqlite_table_projection.mjs','janus_compose.d.mts'):
   assert t.extractfile('package/sdk/'+n).read()==(R/'sdk'/n).read_bytes()
 (consumer/'package.json').write_text('{"private":true,"type":"module"}')
 run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',tgz],consumer,ne)
 shutil.copytree(R/'qa/view-projection-fixtures',consumer/'view-projection-fixtures')
 controls=consumer/'sqlite-view-projection-controls.mjs'
 controls.write_text((R/'qa'/controls.name).read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'"))
 print('Installed npm:',run(['node',controls],consumer).strip())
 types=['sqlite-view-projection-types.mts','sqlite-table-projection-types.mts','client-types.mts']
 for name in types:
  # The older source-only client fixture uses a relative import; exercise
  # the identical types and assertions through the installed root export.
  (consumer/name).write_text((R/'qa'/name).read_text().replace("'../sdk/janus.mjs'","'@swirlcreative/janus'"))
 tsc=os.environ.get('TSC')
 if tsc:
  print(run(['node',tsc,'--version'],consumer).strip())
  run(['node',tsc,'--strict','--noEmit','--module','NodeNext','--moduleResolution','NodeNext','--target','ES2022',*types],consumer)
  print('Strict installed TypeScript view/table/client inference and expected-error controls PASS')
 else: print('Strict TypeScript control retained; not run (no local compiler supplied)')
 src=d/'source';src.mkdir();(src/'sdk').mkdir()
 for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(R/n,src/n)
 for f in (R/'sdk').iterdir():
  if f.is_file() and f.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(f,src/'sdk'/f.name)
 run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
 wheel,=pack.glob('*.whl')
 with zipfile.ZipFile(wheel) as z:
  for n in ('janus_sqlite_table_projection.py','janus_sqlite_table_projection.mjs'):
   assert z.read('swirlcreative_janus_source/'+n)==(R/'sdk'/n).read_bytes()
 venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
 py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
 uri=run([py,'-IB','-c','from swirlcreative_janus_source import janus;import pathlib;print(pathlib.Path(janus.__file__).with_name("janus_compose.mjs").as_uri())'],d).strip()
 fixture=consumer/'sqlite-view-projection.mjs';fixture.write_text((R/'qa'/fixture.name).read_text().replace("'../sdk/janus_compose.mjs'",repr(uri)))
 test=consumer/'sqlite-view-projection.py';shutil.copyfile(R/'qa'/test.name,test)
 print('Installed wheel:',run([py,'-IB',test],consumer,{'JANUS_INSTALLED_VIEW':'1','JANUS_VIEW_NODE_FIXTURE':str(fixture)}).strip())
