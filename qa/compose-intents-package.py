"""Build offline source packages and run actual package-to-package Compose intent handoff."""
import os,pathlib,subprocess,sys,tempfile,zipfile,shutil,tarfile
R=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env=None):
    p=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,timeout=120,
       env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1','npm_config_offline':'true',**(env or {})})
    assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout
with tempfile.TemporaryDirectory() as td:
    d=pathlib.Path(td);pack=d/'pack';pack.mkdir()
    env={'npm_config_cache':str(d/'cache')}
    run(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack],R,env)
    npm,=pack.glob('*.tgz')
    with tarfile.open(npm) as t:
        for n in ('janus_intents.mjs','janus_intents.d.mts','compose_async.mjs','janus_compose.d.mts'):
            assert t.extractfile('package/sdk/'+n).read()==(R/'sdk'/n).read_bytes()
    (d/'package.json').write_text('{"name":"compose-intents-consumer","private":true,"type":"module"}')
    run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',npm],d,env)
    src=d/'source';src.mkdir();(src/'sdk').mkdir()
    for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(R/n,src/n)
    for p in (R/'sdk').iterdir():
        if p.is_file() and p.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(p,src/'sdk'/p.name)
    run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
    wheel,=pack.glob('*.whl')
    with zipfile.ZipFile(wheel)as z:
        for n in ('janus_intents.py','janus_intents.mjs','compose_async.mjs'):
            assert z.read('swirlcreative_janus_source/'+n)==(R/'sdk'/n).read_bytes()
    types=d/'types.mts';shutil.copyfile(R/'qa/compose-intents-types.mts',types)
    tsc=os.environ.get('TSC')
    assert tsc,'supply installed TSC compiler path'
    run(['node',tsc,'--strict','--noEmit','--module','NodeNext','--moduleResolution','NodeNext','--target','ES2022',types],d,env)
    print('Strict TypeScript Compose/registered intent and negative controls PASS')
    venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
    py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
    fixture=d/'compose-intents.mjs'
    fixture.write_text((R/'qa'/fixture.name).read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'").replace("'../sdk/janus_intents.mjs'","'@swirlcreative/janus/intents'"))
    consumer=d/'compose-intents.py';shutil.copyfile(R/'qa'/consumer.name,consumer)
    print(run([py,'-IB',consumer],d,{'JANUS_INSTALLED_COMPOSE_INTENTS':'1','JANUS_COMPOSE_INTENTS_NODE_FIXTURE':str(fixture)}).strip())
    print('Exact offline npm/wheel source bytes, isolated installed Node/Python Compose intent consumer PASS')
    registered=d/'registered-worker.mjs'
    registered.write_text((R/'qa'/'decision-intents-node.mjs').read_text().replace("'../sdk/janus_intents.mjs'","'@swirlcreative/janus/intents'"))
    legacy_env={'JANUS_PYTHON_PACKAGE':'swirlcreative_janus_source','JANUS_INTENTS_NODE_WORKER':str(registered)}
    print(run([py,'-IB',R/'qa'/'decision-intents-cross.py'],d,legacy_env).strip())
    print(run([py,'-IB',R/'qa'/'decision-intents.py'],d,legacy_env).strip())
    print('Final exact installed registered Python + Node receipt/reversal controls PASS')
