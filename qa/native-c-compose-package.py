"""Offline installed npm native source and existing wheel bridge."""
import os,pathlib,subprocess,sys,tempfile,tarfile,zipfile,shutil
R=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env=None):
 q=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,timeout=180,
 env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1',**(env or {})})
 assert q.returncode==0,(args,q.returncode,q.stdout,q.stderr);return q.stdout
with tempfile.TemporaryDirectory()as td:
 d=pathlib.Path(td);pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
 ne={'npm_config_cache':str(d/'cache'),'npm_config_offline':'true'}
 run(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack],R,ne)
 npm,=pack.glob('*.tgz')
 with tarfile.open(npm) as t:
  for n in ['native/build.sh','native/api.map','native/janus.h','native/janus.hpp','native/client.cpp','native/compose_child.hpp','native/resident_wire.hpp','native/value.hpp','native/wire.c','native/wire.h','examples/c-compose-decision/client.c','examples/c-compose-decision/client.cpp','sdk/janus_compose_decision_cli.py']:
   assert t.extractfile('package/'+n).read()==(R/n).read_bytes()
  assert not any(x.endswith(('.so','.so.1','.o','.whl'))for x in t.getnames())
 (consumer/'package.json').write_text('{"private":true,"type":"module"}')
 run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',npm],consumer,ne)
 source=consumer/'node_modules/@swirlcreative/janus';app=consumer/'backlog.mjs'
 app.write_text((R/'qa/backlog.mjs').read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'"))
 print('npm installed source and SDK:',run([sys.executable,'-BS',R/'qa/native-c-compose-decision.py','--source',source,'--app',app],consumer).strip())
 src=d/'source';src.mkdir();(src/'sdk').mkdir()
 for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(R/n,src/n)
 for f in (R/'sdk').iterdir():
  if f.is_file() and f.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(f,src/'sdk'/f.name)
 run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
 wheel,=pack.glob('*.whl')
 with zipfile.ZipFile(wheel) as z:assert z.read('swirlcreative_janus_source/janus_compose_decision_cli.py')==(R/'sdk/janus_compose_decision_cli.py').read_bytes()
 venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
 py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
 sdk=pathlib.Path(run([py,'-IB','-c','from swirlcreative_janus_source import janus;import pathlib;print(pathlib.Path(janus.__file__).parent)'],d).strip())
 launcher=d/'wheel-launcher';launcher.write_text('#!/bin/sh\n[ "$1" = compose-decision ] || exit 2\nshift\nexec "'+str(py)+'" -IB -m swirlcreative_janus_source.janus_compose_decision_cli "$@"\n');launcher.chmod(0o700)
 app.write_text((R/'qa/backlog.mjs').read_text().replace("'../sdk/janus_compose.mjs'",repr((sdk/'janus_compose.mjs').as_uri())))
 print('npm installed native with installed Python wheel bridge:',run([sys.executable,'-BS',R/'qa/native-c-compose-decision.py','--source',source,'--launcher',launcher,'--app',app],consumer).strip())
