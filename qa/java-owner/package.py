"""Build actual Java source and both installed existing language consumers offline."""
import pathlib,subprocess,sys,tempfile,shutil,os,tarfile,zipfile
R=pathlib.Path(__file__).resolve().parents[2]
def run(a,cwd,env=None):
 p=subprocess.run([str(x) for x in a],cwd=cwd,capture_output=True,text=True,timeout=180,env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1',**(env or {})})
 assert p.returncode==0,(a,p.returncode,p.stdout,p.stderr);return p.stdout
with tempfile.TemporaryDirectory() as tmp:
 d=pathlib.Path(tmp);classes=d/'classes';classes.mkdir();pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
 java=[R/'qa/java-owner/Compile.java','-d',classes,*sorted((R/'sdk/java/src/janus/storage').glob('*.java')),R/'examples/java-workorders/WorkOrders.java',R/'qa/java-owner/FrameControls.java']
 run(['java',*java],R);print(run(['java','-cp',classes,'FrameControls'],d).strip())
 src=d/'source';src.mkdir();(src/'sdk').mkdir()
 for n in ('README.md','LICENSE','NOTICE','RESIDENT-STDIO.md','pyproject.toml','package.json','CLIENTS.md','COMPOSE.md','COMPOSE-INLINE.md','COMPOSE-STDIN.md','ASYNC-DOCUMENT.md','CROSS-JSON-DECISIONS.md','KEYS.md','NATIVE-TYPED.md','BRIDGE.md'):
  shutil.copyfile(R/n,src/n)
 for f in (R/'sdk').iterdir():
  if f.is_file():shutil.copyfile(f,src/'sdk'/f.name)
 for n in ('keys','native'):
  shutil.copytree(R/n,src/n)
 ne={'npm_config_cache':str(d/'cache'),'npm_config_offline':'true'}
 run(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack],src,ne)
 tgz,=pack.glob('*.tgz')
 with tarfile.open(tgz) as tar:
  for n in ('janus_executable_store.mjs','compose_async.mjs'):
   assert tar.extractfile('package/sdk/'+n).read()==(R/'sdk'/n).read_bytes()
 (consumer/'package.json').write_text('{"private":true,"type":"module"}')
 run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',tgz],consumer,ne)
 run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
 wheel,=pack.glob('*.whl')
 with zipfile.ZipFile(wheel) as archive:
  for n in ('janus_executable_store.py','compose_async_document_client.py'):
   assert archive.read('swirlcreative_janus_source/'+n)==(R/'sdk'/n).read_bytes()
 venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
 py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
 for n in ('client.mjs','lifecycle.py'):shutil.copyfile(R/'qa/java-owner'/n,consumer/n)
 print(run([py,'-IB',consumer/'lifecycle.py',classes,d/'workorders.json'],consumer).strip())
