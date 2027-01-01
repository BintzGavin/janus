"""Install the actual source tarball offline and run real worker SQLite QA."""
import json,os,pathlib,shutil,subprocess,tarfile,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def main():
 with tempfile.TemporaryDirectory()as tmp:
  d=pathlib.Path(tmp);pack=d/'pack';pack.mkdir()
  consumer=d/'consumer';consumer.mkdir()
  env=dict(os.environ,npm_config_cache=str(d/'cache'),npm_config_offline='true')
  def call(args,cwd):
   p=subprocess.run(list(map(str,args)),cwd=cwd,env=env,capture_output=True,text=True,timeout=90)
   assert p.returncode==0,(args,p.returncode,p.stderr)
   return p.stdout
  manifest=json.loads(call(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack,'--json'],ROOT))[0]
  tar=pack/manifest['filename']
  with tarfile.open(tar)as t:
   assert {'package/sdk/compose_async.mjs','package/sdk/janus.mjs','package/sdk/janus_compose.mjs'}<=set(t.getnames())
  (consumer/'package.json').write_text('{"name":"async-compose-consumer","private":true,"type":"module"}')
  call(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',tar],consumer)
  # Copy only the independent test and its domain fixture; all SDK imports
  # resolve through the installed package, never the originating source tree.
  (consumer/'qa').mkdir()
  (consumer/'qa'/'compose-async-worker.mjs').write_text((ROOT/'qa'/'compose-async-worker.mjs').read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'"))
  (consumer/'examples'/'repair-queue').mkdir(parents=True)
  src=ROOT/'examples'/'repair-queue'/'compare.mjs'
  (consumer/'examples'/'repair-queue'/'compare.mjs').write_text(src.read_text().replace("'../../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'"))
  print(call(['node',consumer/'qa'/'compose-async-worker.mjs'],consumer).strip())
  print('Offline installed source package async Compose PASS:',manifest['filename'],manifest['entryCount'],'entries')
if __name__=='__main__':main()
