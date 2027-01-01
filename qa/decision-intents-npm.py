"""Install the actual local npm source package offline and re-run the cross-runtime journal."""
import os,json,pathlib,subprocess,sys,tempfile,tarfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def run(cmd,cwd,env):
    r=subprocess.run(list(map(str,cmd)),cwd=cwd,env=env,capture_output=True,text=True,timeout=180)
    assert r.returncode==0,(cmd,r.returncode,r.stdout,r.stderr)
    return r.stdout
with tempfile.TemporaryDirectory(prefix='janus-intents-npm-') as td:
    d=pathlib.Path(td);pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
    env=dict(os.environ,npm_config_cache=str(d/'cache'),npm_config_offline='true')
    manifest=json.loads(run(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack,'--json'],ROOT,env))[0]
    archive=pack/manifest['filename']
    with tarfile.open(archive)as tf:
        names=set(tf.getnames())
        assert {'package/sdk/janus_intents.mjs','package/sdk/janus_intents.d.mts'}<=names
        exports=json.load(tf.extractfile('package/package.json'))['exports']
        assert exports['./intents']=={'types':'./sdk/janus_intents.d.mts','import':'./sdk/janus_intents.mjs'}
    (consumer/'package.json').write_text('{"name":"intent-consumer","type":"module","private":true}')
    run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',archive],consumer,env)
    worker=consumer/'worker.mjs'
    worker.write_text((ROOT/'qa/decision-intents-node.mjs').read_text().replace("'../sdk/janus_intents.mjs'","'@swirlcreative/janus/intents'"))
    print(run([sys.executable,'-B',ROOT/'qa/decision-intents-cross.py'],ROOT,dict(env,JANUS_INTENTS_NODE_WORKER=str(worker))),end='')
    print('Offline npm package intent export PASS;',manifest['entryCount'],'entries,',manifest['size'],'bytes')
