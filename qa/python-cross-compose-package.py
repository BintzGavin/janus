"""Build/install the actual source wheel offline, run the native cross-language qualification."""
import os,pathlib,shutil,subprocess,sys,tempfile,zipfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd):
 p=subprocess.run(list(map(str,args)),cwd=cwd,env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1'},capture_output=True,text=True,timeout=120)
 assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
 return p.stdout
def main():
 with tempfile.TemporaryDirectory()as tmp:
  d=pathlib.Path(tmp);src=d/'source';src.mkdir();(src/'sdk').mkdir()
  out=d/'dist';out.mkdir();consumer=d/'consumer';consumer.mkdir()
  for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(ROOT/n,src/n)
  for p in (ROOT/'sdk').iterdir():
   if p.is_file()and p.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(p,src/'sdk'/p.name)
  run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',out,src],d)
  wheel,=out.glob('*.whl')
  with zipfile.ZipFile(wheel)as z:
   assert z.testzip()is None
   assert {'swirlcreative_janus_source/compose_document_client.py','swirlcreative_janus_source/compose_async_document_client.py','swirlcreative_janus_source/janus_document.py','swirlcreative_janus_source/janus_compose.mjs','swirlcreative_janus_source/compose_async.mjs'}<=set(z.namelist())
   assert z.read('swirlcreative_janus_source/janus_storage_handler.py')==(ROOT/'sdk'/'janus_storage_handler.py').read_bytes()
   assert z.read('swirlcreative_janus_source/compose_async_document_client.py')==(ROOT/'sdk'/'compose_async_document_client.py').read_bytes()
  venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
  python=venv/'bin/python';run([sys.executable,'-m','pip','--python',python,'install','--no-index','--no-deps',wheel],d)
  sdk=pathlib.Path(run([python,'-IB','-c','import pathlib;from swirlcreative_janus_source import janus;print(pathlib.Path(janus.__file__).parent)'],consumer).strip())
  (consumer/'sdk').symlink_to(sdk,target_is_directory=True)
  (consumer/'qa').mkdir();(consumer/'examples'/'repair-queue').mkdir(parents=True)
  proof=ROOT/'qa'/'compose-cross-python.py'
  # Python imports the namespaced installed package; Node imports the actual
  # installed mjs through this consumer's sdk symlink. No originating source.
  proof_text=proof.read_text().replace("sys.path.insert(0,str(ROOT/'sdk'))\n","").replace("from compose_document_client import ComposeDocumentClient,digest","from swirlcreative_janus_source.compose_document_client import ComposeDocumentClient,digest").replace("from janus_document import DocumentProvider\n","").replace("sys.executable,'-BS',__file__","sys.executable,'-IB',__file__")
  (consumer/'qa'/proof.name).write_text(proof_text)
  shutil.copyfile(ROOT/'qa'/'compose-cross-node.mjs',consumer/'qa'/'compose-cross-node.mjs')
  shutil.copyfile(ROOT/'examples'/'repair-queue'/'compare.mjs',consumer/'examples'/'repair-queue'/'compare.mjs')
  print(run([python,'-IB',consumer/'qa'/proof.name],consumer).strip())
  async_proof=ROOT/'qa'/'compose-cross-async-python.py'
  shutil.copyfile(async_proof,consumer/'qa'/async_proof.name)
  print(run([python,'-IB',consumer/'qa'/async_proof.name,'--installed'],consumer).strip())
  handler_proof=ROOT/'qa'/'storage-handler.py'
  shutil.copyfile(handler_proof,consumer/'qa'/handler_proof.name)
  print(run([python,'-IB',consumer/'qa'/handler_proof.name,'--installed'],consumer).strip())
  print('Offline installed namespaced Python wheel cross Compose PASS:',wheel.name,wheel.stat().st_size,'bytes')
if __name__=='__main__':main()
