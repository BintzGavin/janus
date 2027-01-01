"""Actual offline npm package and strict installed Node producer consumer.
Supply an existing TSC; never fetch a compiler."""
import json,os,pathlib,shutil,subprocess,tarfile,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env):
    out=subprocess.run(list(map(str,args)),cwd=cwd,env=env,capture_output=True,text=True,timeout=120)
    if out.returncode:raise AssertionError((args,out.returncode,out.stdout,out.stderr))
    return out.stdout.strip()
def main():
    tsc=os.environ.get('TSC') or shutil.which('tsc')
    if not tsc:raise SystemExit('Strict TypeScript NOT RUN: supply installed TSC')
    tsc=pathlib.Path(tsc).resolve();command=['node',tsc] if tsc.suffix=='.js' else [tsc]
    with tempfile.TemporaryDirectory()as tmp:
        d=pathlib.Path(tmp);consumer=d/'consumer';consumer.mkdir()
        env=dict(os.environ,npm_config_cache=str(d/'cache'),npm_config_offline='true')
        manifest=json.loads(run(['npm','pack','--offline','--ignore-scripts','--pack-destination',d,'--json'],ROOT,env))[0]
        archive=d/manifest['filename']
        with tarfile.open(archive) as t:
            names=set(t.getnames())
            assert {'package/sdk/janus_storage_handler.mjs','package/sdk/janus_compose.d.mts','package/sdk/janus_compose.mjs'}<=names
            assert json.load(t.extractfile('package/package.json'))['exports']['./compose']=={'types':'./sdk/janus_compose.d.mts','import':'./sdk/janus_compose.mjs'}
        (consumer/'package.json').write_text('{"name":"node-producer-consumer","private":true,"type":"module"}')
        run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',archive],consumer,env)
        shutil.copy(ROOT/'qa/node-storage-handler-types.mts',consumer)
        print('Offline pack/install PASS:',manifest['entryCount'],'entries',manifest['size'],'bytes')
        print('Compiler:',run([*command,'--version'],consumer,env))
        run([*command,'--strict','--module','NodeNext','--moduleResolution','NodeNext','--target','ES2022','--noEmitOnError','node-storage-handler-types.mts'],consumer,env)
        print('Strict tsc positive + 4 expected-failure controls PASS')
        print(run(['node','node-storage-handler-types.mjs'],consumer,env))
if __name__=='__main__':main()
