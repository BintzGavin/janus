"""Offline native build from installed npm and wheel source modules."""
import os,pathlib,shutil,subprocess,sys,tempfile,json,zipfile,tarfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
P=pathlib.Path(sys.argv[1]).resolve()
def run(args,cwd,env=None,input=None):
 r=subprocess.run(list(map(str,args)),cwd=cwd,env=env,input=input,capture_output=True,timeout=120)
 assert r.returncode==0,(args,r.returncode,r.stdout,r.stderr)
 return r.stdout
def main():
 with tempfile.TemporaryDirectory(prefix="portal-storage-package-")as temp:
  d=pathlib.Path(temp)
  env=dict(os.environ,npm_config_cache=str(d/'cache'),npm_config_offline='true',PIP_NO_INDEX='1',PIP_DISABLE_PIP_VERSION_CHECK='1',PIP_NO_CACHE_DIR='1')
  meta=json.loads(run(['npm','pack','--offline','--ignore-scripts','--pack-destination',d,'--json'],ROOT,env))[0]
  archive=d/meta['filename']
  with tarfile.open(archive)as t:assert t.extractfile('package/sdk/janus_storage_handler.portal').read()==(ROOT/'sdk/janus_storage_handler.portal').read_bytes()
  app=d/'consumer';app.mkdir();(app/'package.json').write_text('{"name":"portal-consumer","private":true}')
  run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',archive],app,env)
  src=d/'source';src.mkdir();(src/'sdk').mkdir()
  for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(ROOT/n,src/n)
  for p in (ROOT/'sdk').iterdir():
   if p.is_file()and p.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(p,src/'sdk'/p.name)
  run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',d,src],d,env)
  wheel,=d.glob('*.whl')
  with zipfile.ZipFile(wheel)as z:assert z.read('swirlcreative_janus_source/janus_storage_handler.portal')==(ROOT/'sdk/janus_storage_handler.portal').read_bytes()
  run([sys.executable,'-m','pip','install','--no-index','--no-deps','--target',app/'pylibs',wheel],d,env)
  for label,rel in [('npm','node_modules/@swirlcreative/janus/sdk/janus_storage_handler.portal'),('wheel','pylibs/swirlcreative_janus_source/janus_storage_handler.portal')]:
   assert (app/rel).read_bytes()==(ROOT/'sdk/janus_storage_handler.portal').read_bytes()
   fixture=(ROOT/'qa/portal-storage-frame.portal').read_text().replace('../sdk/janus_storage_handler.portal',rel)
   (app/'main.portal').write_text(fixture)
   exe=app/(label+'-consumer')
   run([P,'compiler','--edition','graph-v1','build',app/'main.portal','--source-root',app,'-o',exe],app,env)
   assert run([exe,'normal'],app,env,input=b'{"op":"read","args":[]}\n')==b'{"result":{"state":{}}}\n'
   print(label,'exact installed source native compilation and execution PASS')
  print('Offline npm',meta['entryCount'],'entries',meta['size'],'bytes; wheel',wheel.stat().st_size,'bytes')
if __name__=='__main__':main()
