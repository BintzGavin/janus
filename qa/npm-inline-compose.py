"""Install actual source package offline and run direct-input QA."""
import json,os,pathlib,subprocess,tarfile,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def main():
 with tempfile.TemporaryDirectory()as tmp:
  d=pathlib.Path(tmp);pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
  env=dict(os.environ,npm_config_cache=str(d/'cache'),npm_config_offline='true')
  def call(args,cwd):
   p=subprocess.run(list(map(str,args)),cwd=cwd,env=env,capture_output=True,text=True,timeout=90)
   assert p.returncode==0,(args,p.returncode,p.stderr)
   return p.stdout
  manifest=json.loads(call(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack,'--json'],ROOT))[0]
  tar=pack/manifest['filename']
  with tarfile.open(tar)as t:
   assert {'package/sdk/compose_sources.mjs','package/sdk/compose_engine.mjs','package/sdk/janus_compose.mjs','package/sdk/compose_async.mjs'}<=set(t.getnames())
  (consumer/'package.json').write_text('{"name":"inline-compose-consumer","private":true,"type":"module"}')
  call(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',tar],consumer)
  proof=(ROOT/'qa'/'compose-inline.mjs').read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'")
  (consumer/'proof.mjs').write_text(proof)
  print(call(['node',consumer/'proof.mjs'],consumer).strip())
  print('Offline installed source package inline Compose PASS:',manifest['filename'],manifest['entryCount'],'entries')
if __name__=='__main__':main()
