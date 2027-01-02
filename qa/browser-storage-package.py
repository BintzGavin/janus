"""Actual offline installed browser module, Node consumer and strict DOM types."""
import os,pathlib,subprocess,sys,tempfile,tarfile,shutil
R=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env):
    p=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,timeout=120,env=env)
    assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout.strip()
if len(sys.argv)!=4:raise SystemExit('usage: browser-storage-package.py PLAYWRIGHT_PATH CHROMIUM_PATH TSC_PATH')
pw,chrome,tsc=map(pathlib.Path,sys.argv[1:])
with tempfile.TemporaryDirectory() as td:
    d=pathlib.Path(td);env={**os.environ,'npm_config_cache':str(d/'cache'),'npm_config_offline':'true'}
    run(['npm','pack','--offline','--ignore-scripts','--pack-destination',d],R,env);archive,=d.glob('*.tgz')
    with tarfile.open(archive) as t:
        for n in ('janus_browser_storage.mjs','janus_browser_storage.d.mts','janus_storage_frame.mjs','janus_storage_handler.mjs','janus_storage_wire.mjs'):
            assert t.extractfile('package/sdk/'+n).read()==(R/'sdk'/n).read_bytes()
    (d/'package.json').write_text('{"name":"browser-owner-consumer","private":true,"type":"module"}')
    run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',archive],d,env)
    sdk=d/'node_modules/@swirlcreative/janus/sdk'
    fixture=d/'browser-storage.mjs';source=(R/'qa'/fixture.name).read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'").replace("'../sdk/janus_storage_wire.mjs'",repr((sdk/'janus_storage_wire.mjs').as_uri()))
    fixture.write_text(source);shutil.copytree(R/'qa/browser-storage-fixture',d/'browser-storage-fixture')
    print(run(['node',fixture,pw,chrome],d,{**env,'JANUS_BROWSER_SDK_DIR':str(sdk)}))
    types=d/'browser-storage-types.mts';shutil.copyfile(R/'qa'/types.name,types)
    run(['node',tsc,'--strict','--noEmit','--module','NodeNext','--moduleResolution','NodeNext','--target','ES2022','--lib','ES2022,DOM',types],d,env)
    print('Strict installed TypeScript DOM and 4 negative controls PASS')
    print('Exact offline installed npm source bytes and actual browser/Node consumer PASS')
