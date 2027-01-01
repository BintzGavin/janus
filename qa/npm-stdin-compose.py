"""Install actual source package offline and run direct CLI stdin qualification."""
import json,os,pathlib,shutil,subprocess,sys,tarfile,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def main():
 with tempfile.TemporaryDirectory()as tmp:
  d=pathlib.Path(tmp);pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
  env=dict(os.environ,npm_config_cache=str(d/'cache'),npm_config_offline='true')
  def call(args,cwd):
   p=subprocess.run(list(map(str,args)),cwd=cwd,env=env,capture_output=True,text=True,timeout=120)
   assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  manifest=json.loads(call(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack,'--json'],ROOT))[0]
  tar=pack/manifest['filename']
  with tarfile.open(tar)as t:
   assert {'package/sdk/janus_compose_cli.py','package/sdk/compose_node.mjs','package/sdk/compose_sources.mjs','package/sdk/compose_engine.mjs'}<=set(t.getnames())
  (consumer/'package.json').write_text('{"name":"stdin-compose-consumer","private":true,"type":"module"}')
  call(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',tar],consumer)
  script=consumer/'proof.py';shutil.copyfile(ROOT/'qa'/'compose-stdin.py',script)
  launcher=consumer/'node_modules/.bin/janus'
  print(call([sys.executable,'-BS',script,'--launcher',launcher],consumer).strip())
  print('Offline installed source package CLI stdin Compose PASS:',manifest['filename'],manifest['entryCount'],'entries')
if __name__=='__main__':main()
